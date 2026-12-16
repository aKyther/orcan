"""Orcan diagnostic observations store only explicit measured metadata."""

import sqlite3

import pytest

from orcan import diagnostics as diagnostics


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
    with pytest.raises(ValueError, match="private"):
        with diagnostics.connect(alias):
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
        with pytest.raises(ValueError, match="private"):
            with diagnostics.connect(alias, readonly=readonly):
                pytest.fail("A hardlinked database was accepted")
