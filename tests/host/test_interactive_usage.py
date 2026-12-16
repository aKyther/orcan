"""Interactive usage projection, attribution and restart/replay invariants."""

from types import SimpleNamespace

from orcan import diagnostics, interactive_usage, usage_launch

SESSION = "00000000-0000-0000-0000-000000000001"
TRACE = "1" * 32


def test_new_launch_keeps_session_link_and_private_cumulative_watermarks(tmp_path):
    directory = tmp_path / "instance"
    first = SimpleNamespace(id="launch-1", agent="claude", started_ns=100)
    resumed = SimpleNamespace(id="launch-2", agent="claude", started_ns=200)

    def store(db, launch, start, end, tokens):
        point = interactive_usage.Counter(
            SESSION, "claude-fixture", "new_input", start, end, tokens
        )
        interactive_usage.store_observations(db, launch, [(SESSION, point)], end)

    with diagnostics.connect(directory) as db:
        db.executemany(
            "INSERT INTO usage_launches (id, captured, agent, workspace, tab_id) VALUES (?, ?, ?, ?, ?)",
            [
                (first.id, 100, "claude", "one", "tab-1"),
                (resumed.id, 200, "claude", "two", "tab-2"),
            ],
        )
        store(db, first, 101, 120, 10)
        store(db, first, 101, 125, 25)
    with diagnostics.connect(directory) as db:
        store(db, first, 101, 125, 25)
        store(db, first, 101, 122, 15)
        store(db, resumed, 101, 205, 25)
        store(db, resumed, 201, 210, 8)
        report = interactive_usage.usage_window(db, 0, 300)
        rows = report["observations"]
        assert sorted((row["tab_id"], row["tokens"]) for row in rows) == [
            ("tab-1", 25),
            ("tab-2", 8),
        ]
        assert rows[0]["session_id"] == rows[1]["session_id"] != SESSION
        assert (
            interactive_usage.usage_window(db, 0, 300, workspace="two")[
                "launches_with_usage"
            ]
            == 1
        )
        assert interactive_usage.usage_window(db, 300, 400)["observations"] == []
    with diagnostics.connect(tmp_path / "another") as db:
        assert interactive_usage.usage_window(db, 0, 300)["observations"] == []
    assert SESSION.encode() not in (directory / "observations.sqlite").read_bytes()


def test_completion_span_replay_deduplicates_by_verified_trace_and_span(tmp_path):
    first = SimpleNamespace(id="launch-1", agent="codex", started_ns=100)
    replay = SimpleNamespace(id="launch-2", agent="codex", started_ns=100)
    completion = interactive_usage.Completion(
        TRACE, "1" * 16, 105, {"input": 130, "cache_read": 95, "output": 12}
    )
    with diagnostics.connect(tmp_path / "instance") as db:
        for launch in (first, replay):
            db.execute(
                "INSERT INTO usage_launches (id, captured, agent, workspace, tab_id) VALUES (?, ?, ?, ?, ?)",
                (launch.id, 100, "codex", "one", "tab"),
            )
            interactive_usage.store_observations(
                db, launch, [(SESSION, completion)], 105
            )
        rows = interactive_usage.usage_window(db, 0, 300)["observations"]
        assert {row["category"]: row["tokens"] for row in rows} == completion.tokens
        assert {row["id"] for row in rows} == {first.id}


def test_claude_existing_exporter_and_missing_receiver_are_passthrough(
    monkeypatch, tmp_path, capsys
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / ".claude"))
    monkeypatch.setattr(
        usage_launch.subprocess,
        "check_output",
        lambda *a, **k: usage_launch.VERSIONS["claude"],
    )
    settings = tmp_path / ".claude"
    settings.mkdir()
    (settings / "settings.json").write_text('{"env":{"OTEL_METRICS_EXPORTER":"otlp"}}')
    registered = []
    monkeypatch.setattr(
        usage_launch, "register", lambda agent, **_: registered.append(agent)
    )
    options = (0, [], tmp_path, [])
    assert usage_launch.launch_telemetry("claude", "fake", [], [], options) == []
    assert registered == []
    (settings / "settings.json").unlink()

    def unavailable(_, **kwargs):
        raise ConnectionRefusedError

    monkeypatch.setattr(usage_launch, "register", unavailable)
    original = ["--resume", SESSION]
    assert (
        usage_launch.launch_telemetry("claude", "fake", original, original, None)
        == original
    )
    assert "client settings preserved" in capsys.readouterr().err


def test_distinct_claude_dimensions_do_not_share_a_watermark(tmp_path):
    launch = SimpleNamespace(id="launch", agent="claude", started_ns=100)
    with diagnostics.connect(tmp_path / "state") as db:
        db.execute(
            "INSERT INTO usage_launches (id, captured, agent, workspace, tab_id) VALUES ('launch', 100, 'claude', 'one', 'tab')"
        )
        for _ in range(2):
            interactive_usage.store_observations(
                db,
                launch,
                [
                    (
                        SESSION,
                        interactive_usage.Counter(
                            SESSION,
                            "claude-fixture",
                            "new_input",
                            101,
                            105,
                            n,
                            (dimension,),
                        ),
                    )
                    for n, dimension in [(10, "interactive"), (25, "agent")]
                ],
                105,
            )
        rows = interactive_usage.usage_window(db, 100, 110)["observations"]
        assert rows[0]["tokens"] == 35


def test_review_collector_route_has_one_writer_and_replay_is_idempotent(
    tmp_path, monkeypatch
):
    import time
    from pathlib import Path

    from orcan import usage_export

    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "plugins/diagnostics")
    )
    import usage_ingest

    state = tmp_path / "instance"
    monkeypatch.setenv("ORCAN_DIAGNOSTICS_STATE", str(state))
    monkeypatch.setenv("ORCAN_DIAGNOSTICS_ENABLED", "1")
    monkeypatch.setenv("ORCAN_DIAGNOSTICS_INTERACTIVE_USAGE", "1")
    runtime = diagnostics.Runtime("fixture", 1)
    monkeypatch.setattr(diagnostics, "current_runtime", lambda: runtime)
    sink = usage_ingest.Sink(state)
    now = time.time()
    event = diagnostics.ReviewEvent(
        "event", now, "message_submitted", "request", "message", payload_bytes=19
    )
    exported = []
    monkeypatch.setattr(
        usage_export, "export_review_event", lambda _, row: exported.append(row)
    )

    diagnostics.emit_review_event(event)
    assert exported == [event]
    assert not state.exists()

    values = [
        {"key": "event_id", "value": {"stringValue": "event"}},
        {"key": "request_id", "value": {"stringValue": "request"}},
        {"key": "kind", "value": {"stringValue": "message_submitted"}},
        {"key": "mode", "value": {"stringValue": "message"}},
        {"key": "captured", "value": {"doubleValue": now}},
        {"key": "payload_bytes", "value": {"intValue": "19"}},
        {"key": "prompt", "value": {"stringValue": "fixture-marker-must-not-persist"}},
    ]
    resource = [
        {
            "resource": {
                "attributes": [
                    {"key": "orcan.review", "value": {"stringValue": sink.review_token}}
                ]
            },
            "scopeLogs": [{"logRecords": [{"attributes": values}]}],
        }
    ]
    for _ in range(2):
        sink.ingest("/v1/logs", {"resourceLogs": resource})
    foreign = {**resource[0], "schemaUrl": "https://fixture.invalid/resource"}
    foreign_scope = {
        **resource[0]["scopeLogs"][0],
        "schemaUrl": "https://fixture.invalid/scope",
    }
    foreign_entries = [
        {
            "attributes": [
                {**value, "value": {"stringValue": "second-event"}}
                if value["key"] == "event_id"
                else value
                for value in values
            ]
        }
    ]
    foreign["scopeLogs"] = [{"logRecords": foreign_entries}]
    foreign_scope["logRecords"] = foreign_entries
    sink.ingest(
        "/v1/logs",
        {
            "resourceLogs": [
                foreign,
                {**resource[0], "scopeLogs": [foreign_scope]},
            ]
        },
    )
    with diagnostics.connect(state, readonly=True) as db:
        report = diagnostics.activity_window(db, now - 1, now + 1)
        assert (report["submitted_messages"], report["payload_bytes"]) == (1, 19)
    assert (
        b"fixture-marker-must-not-persist"
        not in (state / "observations.sqlite").read_bytes()
    )


def test_codex_resume_keeps_existing_exporter_or_adds_scoped_trace_args(
    monkeypatch, tmp_path
):
    from orcan import role_launch

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        usage_launch.subprocess,
        "check_output",
        lambda *a, **k: usage_launch.VERSIONS["codex"],
    )
    seen = []
    monkeypatch.setattr(
        usage_launch, "register", lambda client, **_: seen.append(client) or "a" * 48
    )
    argv = ["resume", SESSION, "resume fixture"]
    monkeypatch.setattr(
        role_launch, "codex_config", lambda *a, **k: {"otel": {"exporter": "none"}}
    )
    assert usage_launch.launch_telemetry("codex", "fake", argv, argv, None) == argv
    assert seen == []
    monkeypatch.setattr(role_launch, "codex_config", lambda *a, **k: {"otel": None})
    command = usage_launch.launch_telemetry("codex", "fake", argv, argv, None)
    assert command[-len(argv) :] == argv
    assert any("127.0.0.1:14317/v1/traces" in value for value in command)
    assert seen == ["codex"]


def test_launch_role_snapshot_requires_successful_role_injection(monkeypatch, capsys):
    from orcan import role_launch

    monkeypatch.setenv("TMUX", "/fixture/socket,1,0")
    monkeypatch.setenv("TMUX_PANE", "%1")
    monkeypatch.setenv("ORCAN_DIAGNOSTICS_INTERACTIVE_USAGE", "1")
    monkeypatch.setattr(role_launch.os, "isatty", lambda _: True)
    monkeypatch.setattr(role_launch.shutil, "which", lambda _: "/fixture/claude")
    monkeypatch.setattr(role_launch, "role_window_name", lambda _: "reviewer-2")
    monkeypatch.setattr(role_launch, "runtime_profiles", lambda: {})
    monkeypatch.setattr(role_launch, "load_profile", lambda *_: "fixture role")
    monkeypatch.setattr(
        role_launch,
        "role_arguments",
        lambda *_: ["--append-system-prompt-file", "/fixture/prompt"],
    )
    telemetry = []
    invocations = []
    monkeypatch.setattr(
        usage_launch,
        "launch_telemetry",
        lambda _client, _program, _original, args, _options, **metadata: (
            telemetry.append(metadata) or args
        ),
    )
    monkeypatch.setattr(
        role_launch.os, "execv", lambda _, args: invocations.append(args)
    )

    role_launch.main("claude", [])
    assert telemetry[-1] == {"applied_role": "reviewer"}
    assert invocations[-1][1] == "--append-system-prompt-file"

    def broken(*_):
        raise OSError("fixture")

    monkeypatch.setattr(role_launch, "role_arguments", broken)
    role_launch.main("claude", [])
    assert telemetry[-1] == {"applied_role": None}
    assert invocations[-1] == ["/fixture/claude"]
    assert "starting normally" in capsys.readouterr().err

    role_launch.main("claude", ["--resume", SESSION])
    assert telemetry[-1] == {"applied_role": None}
    assert invocations[-1][1:] == ["--resume", SESSION]
