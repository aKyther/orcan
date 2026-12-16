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
            "INSERT INTO usage_launches VALUES (?, ?, ?, ?, ?)",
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
        assert [(row["tab_id"], row["tokens"]) for row in rows] == [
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
                "INSERT INTO usage_launches VALUES (?, ?, ?, ?, ?)",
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
        usage_launch, "register", lambda agent: registered.append(agent)
    )
    options = (0, [], tmp_path, [])
    assert usage_launch.launch_telemetry("claude", "fake", [], [], options) == []
    assert registered == []
    (settings / "settings.json").unlink()

    def unavailable(_):
        raise ConnectionRefusedError

    monkeypatch.setattr(usage_launch, "register", unavailable)
    original = ["--resume", SESSION]
    assert (
        usage_launch.launch_telemetry("claude", "fake", original, original, None)
        == original
    )
    assert "client settings preserved" in capsys.readouterr().err
