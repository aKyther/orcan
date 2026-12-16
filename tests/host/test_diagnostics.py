"""Orcan diagnostic observations store only explicit measured metadata."""

import sqlite3

import pytest
from orcan import diagnostics


def test_private_storage_reopen_retention_and_unknown_usage(tmp_path):
    state = tmp_path / "instance-a"
    now = 4_000_000
    with diagnostics.connect(state) as db:
        diagnostics.remember_run(
            db, diagnostics.Runtime("continued", now - 2_000_000, "5.0.122")
        )
        diagnostics.remember_run(db, diagnostics.Runtime("expired", now - 2_000_000))
        sample = diagnostics.Sample(now, None, None, 512, None, None)
        diagnostics.remember_sample(db, "continued", sample)
        diagnostics.remember_sample(
            db,
            "expired",
            diagnostics.Sample(now - 2_000_000, None, None, None, None, None),
        )
        diagnostics.remember_event(
            db,
            "continued",
            diagnostics.ReviewEvent("one", now, "result_saved", "r1", "tracked"),
        )
        diagnostics.remember_event(
            db,
            "continued",
            diagnostics.ReviewEvent("one", now, "result_saved", "r1", "tracked"),
        )
        diagnostics.retain(db, now)
    assert state.stat().st_mode & 0o777 == 0o700
    assert (state / "observations.sqlite").stat().st_mode & 0o777 == 0o600
    with diagnostics.connect(state, readonly=True) as db:
        report = diagnostics.recent(db)
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            db.execute("DELETE FROM runs")
    assert [row["id"] for row in report["runs"]] == ["continued"]
    assert report["samples"][0]["memory_bytes"] == 512
    assert len(report["review_events"]) == 1
    assert report["review_events"][0]["input_tokens"] is None
    assert report["review_events"][0]["cost_usd"] is None
    other = tmp_path / "instance-b"
    with diagnostics.connect(other) as db:
        assert diagnostics.recent(db)["runs"] == []


def test_counter_reset_and_interface_topology_produce_gaps():
    before = diagnostics.Counters(2_000_000, 10, {"eth0": (120, 100)})
    after = diagnostics.Counters(5_000_000, 20, {"eth0": (140, 160)})
    sample = diagnostics.resource_sample(60, 2, before, after)
    assert (sample.cpu_cores, sample.rx_bytes, sample.tx_bytes) == (1.5, 20, 60)
    reset = diagnostics.Counters(1_000_000, 15, {"eth0": (160, 10)})
    sample = diagnostics.resource_sample(70, 10, after, reset)
    assert (
        sample.cpu_cores,
        sample.rx_bytes,
        sample.tx_bytes,
        sample.memory_bytes,
    ) == (None, None, None, 15)
    changed = diagnostics.Counters(2_000_000, 14, {"eth1": (160, 200)})
    assert diagnostics.resource_sample(80, 10, reset, changed).rx_bytes is None
    assert diagnostics.resource_sample(400, 320, after, changed).elapsed_seconds is None


def test_missing_cgroup_does_not_read_host_cpu(tmp_path):
    device = tmp_path / "dev"
    device.write_text(
        "header\nheader\nlo: 400 0 0 0 0 0 0 0 100 0\neth0: 25 0 0 0 0 0 0 0 50 0\n"
    )
    counters = diagnostics.read_counters(None, device)
    assert counters == diagnostics.Counters(None, None, {"eth0": (25, 50)})


def test_refuses_linked_state_and_arbitrary_event_content(tmp_path):
    state = tmp_path / "actual"
    state.mkdir(mode=0o700)
    alias = tmp_path / "alias"
    alias.symlink_to(state)
    with pytest.raises(ValueError, match="private"), diagnostics.connect(alias):
        pytest.fail("A symlinked state directory was accepted")

    with diagnostics.connect(state) as db:
        diagnostics.remember_run(db, diagnostics.Runtime("run", 60))
        with pytest.raises(ValueError, match="metadata identifier"):
            diagnostics.remember_event(
                db,
                "run",
                diagnostics.ReviewEvent(
                    "event",
                    61,
                    "result_saved",
                    "r1",
                    "tracked",
                    workspace="secret fixture /content",
                ),
            )
        assert diagnostics.recent(db)["review_events"] == []


def test_required_ids_and_idempotent_payloads(tmp_path):
    with diagnostics.connect(tmp_path / "instance") as db:
        with pytest.raises(ValueError, match="Missing"):
            diagnostics.remember_run(db, diagnostics.Runtime(None, 60))
        original = diagnostics.Runtime("run", 60, "5.0.124")
        diagnostics.remember_run(db, original)
        diagnostics.remember_run(db, original)
        with pytest.raises(ValueError, match="provenance"):
            diagnostics.remember_run(db, diagnostics.Runtime("run", 61, "5.0.125"))
        with pytest.raises(ValueError, match="Missing"):
            diagnostics.remember_event(
                db,
                "run",
                diagnostics.ReviewEvent(None, 61, "result_saved", "r1", "tracked"),
            )
        event = diagnostics.ReviewEvent("one", 61, "result_saved", "r1", "tracked")
        diagnostics.remember_event(db, "run", event)
        diagnostics.remember_event(db, "run", event)
        with pytest.raises(ValueError, match="different metadata"):
            diagnostics.remember_event(
                db,
                "run",
                diagnostics.ReviewEvent("one", 62, "result_saved", "r2", "tracked"),
            )
        assert len(diagnostics.recent(db)["review_events"]) == 1


def test_rejects_hardlinked_database_across_instances(tmp_path):
    original = tmp_path / "first"
    with diagnostics.connect(original) as db:
        diagnostics.remember_run(db, diagnostics.Runtime("run", 60))
    alias = tmp_path / "second"
    alias.mkdir(mode=0o700)
    (alias / "observations.sqlite").hardlink_to(original / "observations.sqlite")
    for readonly in (True, False):
        with (
            pytest.raises(ValueError, match="private"),
            diagnostics.connect(alias, readonly=readonly),
        ):
            pytest.fail("A hardlinked database was accepted")


def test_compare_applies_identical_filters_and_preserves_sparse_coverage(tmp_path):
    with diagnostics.connect(tmp_path / "instance") as db:
        diagnostics.remember_run(db, diagnostics.Runtime("before", 1, "5.0.127"))
        diagnostics.remember_run(db, diagnostics.Runtime("after", 100, "5.0.128"))
        for run, when, tool, latency, fails in (
            ("before", 10, "tracked", 4, True),
            ("after", 110, "tracked", 2, False),
            ("after", 120, "tracked", 9, True),
            ("after", 130, "managed", 1, False),
        ):
            identifier = f"request:{when}"

            def note(key, at, run=run, identifier=identifier, tool=tool, **data):
                diagnostics.remember_event(
                    db,
                    run,
                    diagnostics.ReviewEvent(
                        f"{identifier}:{key}:{at}",
                        at,
                        key,
                        identifier,
                        tool,
                        workspace="fixture",
                        reviewer_count=1,
                        monotonic_seconds=at,
                        **data,
                    ),
                )

            note("review_started", when)
            note("result_saved", when + latency)
            note("delivery_attempted", when + latency + 1, attempt=1)
            if fails:
                note("delivery_pending", when + latency + 1, attempt=1)
                note("delivery_attempted", when + latency + 2, attempt=2)
            else:
                note("delivery_submitted", when + latency + 1, attempt=1)
            if tool == "managed":
                note("model_called", when, calls=1, input_tokens=8, output_tokens=2)

        before = diagnostics.compare_window(
            db, 0, 100, workspace="fixture", mode="tracked"
        )
        after = diagnostics.compare_window(
            db, 100, 200, workspace="fixture", mode="tracked"
        )
        assert before["median_first_result_seconds"] == 4
        assert before["median_delivery_seconds"] is None
        assert before["delivery_attempts"] == 2 and before["delivery_failures"] == 1
        assert after["sample_count"] == 2
        assert after["median_first_result_seconds"] == 5.5
        assert after["slowest_first_result_seconds"] == 9
        assert after["median_delivery_seconds"] == 3 and after["delivery_samples"] == 1
        assert after["observed_calls"] is None and after["calls_with_tokens"] == 0
        assert (
            diagnostics.compare_window(db, 100, 200, mode="managed")[
                "calls_with_tokens"
            ]
            == 1
        )
        assert (
            diagnostics.compare_window(db, 100, 200, min_patch=1)["sample_count"] == 0
        )


def test_continued_review_preserves_runtime_provenance_and_timing_gaps(tmp_path):
    with diagnostics.connect(tmp_path / "instance") as db:
        diagnostics.remember_run(db, diagnostics.Runtime("old", 1, "5.0.127"))
        diagnostics.remember_run(db, diagnostics.Runtime("new", 30, "5.0.128"))
        common = {"request_id": "cycle", "mode": "managed", "revision": "a" * 40}

        def note(run, key, kind, captured, **measured):
            diagnostics.remember_event(
                db,
                run,
                diagnostics.ReviewEvent(
                    key,
                    captured,
                    kind,
                    **common,
                    **measured,
                ),
            )

        note("old", "anchor", "review_started", 10, monotonic_seconds=110)
        note("old", "call1", "model_called", 12, calls=1)
        note("new", "call2", "model_called", 31, calls=1)
        note("new", "result", "result_saved", 32, monotonic_seconds=132)
        # One observed attempt, a pending outcome and an unrelated unpaired
        # outcome. Only the exact recorded attempt can enter the denominator.
        note("new", "attempt", "delivery_attempted", 33, attempt=1)
        note("new", "pending", "delivery_pending", 34, attempt=1)
        note("new", "unpaired", "delivery_pending", 35, attempt=3)
        note("new", "second-attempt", "delivery_attempted", 36, attempt=2)
        note("new", "ambiguous-attempt", "delivery_ambiguous", 37, attempt=2)
        note("new", "confirmed", "delivery_confirmed", 38, attempt=2)
        note("new", "third-attempt", "delivery_attempted", 39, attempt=4)
        report = diagnostics.compare_window(db, 0, 40)
        assert report["completed"] == 1 and report["observed_calls"] == 2
        assert report["reviews"][0]["run_id"] == "old"
        assert report["reviews"][0]["runtime_runs"] == ["new", "old"]
        assert report["first_result_samples"] == report["delivery_samples"] == 0
        assert report["delivery_resolved"] == 2 and report["delivery_unknown"] == 1
        assert report["delivery_failure_percent"] == 50


def test_monotonic_timing_ignores_a_backward_wall_clock(tmp_path):
    with diagnostics.connect(tmp_path / "instance") as db:
        diagnostics.remember_run(db, diagnostics.Runtime("runtime", 1))
        diagnostics.remember_event(
            db,
            "runtime",
            diagnostics.ReviewEvent(
                "start",
                10,
                "review_started",
                "request",
                "tracked",
                monotonic_seconds=100,
            ),
        )
        diagnostics.remember_event(
            db,
            "runtime",
            diagnostics.ReviewEvent(
                "result",
                9,
                "result_saved",
                "request",
                "tracked",
                monotonic_seconds=105,
            ),
        )
        assert diagnostics.compare_window(db, 0, 20)["median_first_result_seconds"] == 5


@pytest.mark.parametrize("old_version", [1, 2, 3, 4])
def test_schema_migration_keeps_history(tmp_path, old_version):
    root = tmp_path / "instance"
    root.mkdir(mode=0o700)
    path = root / "observations.sqlite"
    sqlite = sqlite3.connect(path)
    try:
        ddl = diagnostics.SCHEMA[
            diagnostics.SCHEMA.index("CREATE TABLE IF NOT EXISTS runs") :
        ]
        if old_version == 1:
            ddl = ddl.split("cost_usd REAL", 1)[0] + "cost_usd REAL\n);"
        elif old_version == 2:
            ddl = ddl.split("attempt INTEGER", 1)[0] + "attempt INTEGER\n);"
        else:
            ddl = (
                ddl.split("cache_write_tokens INTEGER", 1)[0]
                + "cache_write_tokens INTEGER\n);"
            )
            if old_version == 4:
                ddl += "CREATE TABLE usage_launches (id TEXT PRIMARY KEY, captured REAL, agent TEXT, workspace TEXT, tab_id TEXT);"
                ddl += "INSERT INTO usage_launches VALUES ('old-launch', 1, 'claude', 'old', 'legacy-pane');"

        sqlite.executescript(ddl + f"PRAGMA user_version={old_version};")
        sqlite.execute("INSERT INTO runs (id, started) VALUES ('old', 1)")
        sqlite.commit()
    finally:
        sqlite.close()
    path.chmod(0o600)
    with diagnostics.connect(root) as db:
        diagnostics.remember_event(
            db,
            "old",
            diagnostics.ReviewEvent(
                "event", 2, "message_submitted", "request", "message", payload_bytes=13
            ),
        )
        snapshot = diagnostics.recent(db)
        assert snapshot["schema"] == 5
        if old_version == 4:
            old = db.execute(
                "SELECT tab_id, window_id, role_at_launch FROM usage_launches"
            ).fetchone()
            assert tuple(old) == ("legacy-pane", None, None)
        assert snapshot["runs"][0]["id"] == "old"
        assert snapshot["review_events"][0]["payload_bytes"] == 13


def test_runtime_keeps_first_start_time_across_btime_change(tmp_path):
    proc = tmp_path / "proc"
    (proc / "sys/kernel/random").mkdir(parents=True)
    (proc / "sys/kernel/random/boot_id").write_text("fixture-boot")
    (proc / "1/ns").mkdir(parents=True)
    (proc / "1/ns/pid").touch()
    (proc / "1/stat").write_text("1 (fixture) " + " ".join(["S", *(["0"] * 18), "100"]))
    btime = proc / "stat"
    btime.write_text("btime 100\n")
    version = tmp_path / "version"
    version.write_text("5.0.129\n")
    before = diagnostics.current_runtime(proc, version)
    btime.write_text("btime 95\n")
    after = diagnostics.current_runtime(proc, version)
    assert before.id == after.id
    assert before.started - after.started == 5
    with diagnostics.connect(tmp_path / "state") as db:
        diagnostics.remember_run(db, before)
        diagnostics.remember_sample(
            db, before.id, diagnostics.Sample(150, None, None, 10, None, None)
        )
        diagnostics.remember_run(db, after)
        diagnostics.remember_sample(
            db, after.id, diagnostics.Sample(210, 60, 0.1, 10, 4, 5)
        )
        diagnostics.remember_event(
            db,
            after.id,
            diagnostics.ReviewEvent("e", 211, "result_saved", "r", "tracked"),
        )
        history = diagnostics.recent(db)
        assert [row["started"] for row in history["runs"]] == [before.started]
        assert len(history["samples"]) == 2 and len(history["review_events"]) == 1


def test_sample_gaps_follow_configured_interval():
    before = diagnostics.Counters(0, 100, {"eth0": (0, 0)})
    after = diagnostics.Counters(5000000, 100, {"eth0": (12, 24)})
    sample = diagnostics.resource_sample(20, 15, before, after, max_elapsed=15)
    assert sample.elapsed_seconds == 15
    gap = diagnostics.resource_sample(21, 16, before, after, max_elapsed=15)
    assert (
        gap.elapsed_seconds is None and gap.cpu_cores is None and gap.rx_bytes is None
    )


def test_activity_counts_submissions_without_assuming_causality(tmp_path):
    with diagnostics.connect(tmp_path / "activity") as db:
        diagnostics.remember_run(db, diagnostics.Runtime("run", 1))

        def record(key, time, kind, request, tab="a", **kwargs):
            diagnostics.remember_event(
                db,
                "run",
                diagnostics.ReviewEvent(
                    key,
                    time,
                    kind,
                    request,
                    "tracked"
                    if kind.startswith(("request_", "delivery_"))
                    else "managed",
                    workspace="docs",
                    tab_id=tab,
                    **kwargs,
                ),
            )

        record("attempt-1", 10, "request_attempted", "r", attempt=1)
        record("ambiguous", 11, "request_ambiguous", "r", attempt=1)
        record("attempt-2", 12, "request_attempted", "r", attempt=2)
        record(
            "submitted",
            13,
            "request_submitted",
            "r",
            payload_bytes=len("ż".encode()),
            attempt=2,
        )
        record("manual", 14, "delivery_confirmed", "r", attempt=1)
        record("r:confirmed-submitted", 15, "request_submitted", "r", attempt=1)
        record("first-call", 100, "model_called", "r")
        record(
            "first-call:usage",
            103,
            "model_usage",
            "r",
            input_tokens=100,
            output_tokens=5,
            cached_input_tokens=80,
        )
        record("later-call", 1000, "model_called", "r")
        record(
            "later-call:usage",
            1003,
            "model_usage",
            "r",
            input_tokens=250,
            output_tokens=10,
            cached_input_tokens=200,
        )
        record("other-call", 1100, "model_called", "other", tab="b")
        record(
            "other-send", 1101, "message_submitted", "other", tab="b", payload_bytes=7
        )
        activity = diagnostics.activity_window(
            db, 0, 1200, workspace="docs", tab_id="a"
        )
        assert activity["submitted_messages"] == 1
        assert activity["payload_bytes"] == 2
        assert activity["attempts"] == 2 and activity["observed_retries"] == 1
        assert (
            activity["managed_invocations"] == activity["invocations_with_usage"] == 2
        )
        assert (
            activity["input_tokens"] == 350 and activity["cached_input_tokens"] == 280
        )
        assert activity["new_input_tokens"] == 70
        assert [
            p["input_tokens"]
            for p in activity["points"]
            if p["kind"] == "managed_invocation"
        ] == [100, 250]
        assert (
            diagnostics.activity_window(db, 0, 1200, tab_id="b")["input_tokens"] is None
        )
        assert (
            diagnostics.activity_window(db, 0, 1200, invocation="later-call")[
                "input_tokens"
            ]
            == 250
        )


def test_usage_ignores_failed_or_multiple_terminal_events():
    from orcan import review_usage

    good = b'{"type":"turn.completed","usage":{"input_tokens":10,"output_tokens":2}}'
    failed = b'{"type":"turn.failed","error":{}}'
    assert review_usage.read_usage("codex", good + b"\n" + good) == (None, {})
    assert review_usage.read_usage("codex", good + b"\n" + failed) == (None, {})
    assert review_usage.read_usage("codex", good.replace(b"10", b"true")) == (None, {})
    incomplete = b'{"type":"result","subtype":"success","is_error":false,"result":"APPROVE","usage":{"input_tokens":2,"output_tokens":1}}'
    assert review_usage.read_usage("claude", incomplete) == (b"APPROVE", {})


def test_usage_never_uses_an_error_envelope_as_a_verdict():
    from orcan import review_usage

    error = b'{"type":"result","subtype":"error","is_error":true,"result":"APPROVE"}'
    assert review_usage.read_usage("claude", error) == (None, {})


def test_concurrent_usage_records_stay_bound_to_their_launch(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    root = tmp_path / "concurrent"
    with diagnostics.connect(root) as db:
        diagnostics.remember_run(db, diagnostics.Runtime("runtime", 1))
    ready = Barrier(2)

    def producer(name, tokens):
        ready.wait(timeout=5)
        with diagnostics.connect(root) as db:
            diagnostics.remember_event(
                db,
                "runtime",
                diagnostics.ReviewEvent(
                    name,
                    5,
                    "model_called",
                    name,
                    "managed",
                    tab_id=name,
                    calls=1,
                ),
            )
            diagnostics.remember_event(
                db,
                "runtime",
                diagnostics.ReviewEvent(
                    name + ":usage",
                    6,
                    "model_usage",
                    name,
                    "managed",
                    tab_id=name,
                    input_tokens=tokens,
                    output_tokens=1,
                ),
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(producer, "a", 19)
        second = pool.submit(producer, "b", 150)
        first.result(timeout=5)
        second.result(timeout=5)
    with diagnostics.connect(root, readonly=True) as db:
        assert diagnostics.activity_window(db, 0, 10, tab_id="a")["input_tokens"] == 19
        assert (
            diagnostics.activity_window(db, 0, 10, invocation="b")["input_tokens"]
            == 150
        )
        assert diagnostics.activity_window(db, 0, 10)["invocations_with_usage"] == 2
