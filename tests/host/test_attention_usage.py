"""Private Diagnostics fixtures only."""

import json
import os
import sqlite3
import subprocess
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from orcan import attention_usage as usage
from orcan import diagnostics as d
from orcan import interactive_usage as interactive

ROOT = Path(__file__).resolve().parents[2]
BIN = ROOT / "docker/rootfs/usr/local/bin"
SESSION = "00000000-0000-0000-0000-000000000001"
NOW = 10 * 86400 + 400


@pytest.fixture
def state(tmp_path, monkeypatch):
    folder = tmp_path / "instance"
    monkeypatch.setenv("ORCAN_DIAGNOSTICS_STATE", str(folder))
    monkeypatch.setenv("ORCAN_DIAGNOSTICS_ENABLED", "1")
    monkeypatch.setenv("ORCAN_DIAGNOSTICS_INTERACTIVE_USAGE", "1")
    return folder


def launch(db, name, agent, workspace, stamp):
    db.execute(
        """INSERT INTO usage_launches (id,captured,agent,workspace,role_at_launch,tab_id)
        VALUES(?,?,?,?,?,?)""",
        (name, stamp, agent, workspace, "coder", "private-pane"),
    )
    return SimpleNamespace(id=name, agent=agent, started_ns=1)


def seed(folder, stamp):
    with d.connect(folder) as db:
        item = launch(db, "private-launch", "codex", "payments", stamp)
        event = interactive.Completion(
            "a" * 32, "b" * 16, 2, {"input": 100, "cache_read": 60, "output": 0}
        )
        for _ in range(2):
            interactive.store_observations(db, item, [(SESSION, event)], stamp)


def test_private_replay_and_resume(state):
    seed(state, NOW - 20)
    with d.connect(state) as db:
        item = launch(db, "resumed", "codex", "bank", NOW - 5)
        launch(db, "missing", "codex", "bank", NOW - 1)
        event = interactive.Completion("a" * 32, "c" * 16, 3, {"input": 50, "output": 10})
        interactive.store_observations(db, item, [(SESSION, event)], NOW - 4)
        db.commit()
        assert usage.snapshot(now=NOW)["status"] == "unavailable"
    before = {p.name: p.stat().st_mtime_ns for p in state.iterdir()}
    data = usage.snapshot(group="session", now=NOW)
    assert data["registered_launches"] == 3 and data["launches_with_usage"] == 2
    measured, missing = data["items"]
    assert measured["input"] == 150 and measured["cache_read"] == 60
    assert measured["output"] == 10 and measured["cache_hit_ratio"] is None
    assert missing["input"] is None and missing["unobserved_launches"] == 1
    assert "private" not in json.dumps(data) and SESSION not in json.dumps(data)
    one, two = usage.snapshot(group="role", now=NOW)["items"]
    assert one["role"] == "coder" and one["output"] == 0 and two["output"] == 10
    assert before == {p.name: p.stat().st_mtime_ns for p in state.iterdir()}


def test_managed_coverage(state):
    with d.connect(state) as db:
        d.remember_run(db, d.Runtime("run", 1))

        def emit(key, kind, when=NOW - 1, request="request", **kwargs):
            d.remember_event(
                db,
                "run",
                d.ReviewEvent(
                    key, when, kind, request, "managed", workspace="one", agent="claude", **kwargs
                ),
            )

        emit("start", "review_started")
        emit("message", "message_submitted", payload_bytes=900)
        for key in ("first", "answer"):
            emit(key, "model_called")
            emit(
                key + ":usage",
                "model_usage",
                NOW + 4,
                input_tokens=100,
                cached_input_tokens=40,
                output_tokens=10,
                cache_write_tokens=5,
            )
    (item,) = usage.snapshot(now=NOW)["items"]
    assert item["round_starts"] == 1 and item["invocations"] == 2
    assert item["input"] == 200 and item["cache_hit_ratio"] == 0.4
    with d.connect(state) as db:
        emit("partial", "model_called")
        emit("partial:usage", "model_usage", request="different", input_tokens=900)
    data = usage.snapshot(now=NOW)
    (item,) = data["items"]
    assert item["input"] == 200 and item["cache_hit_ratio"] is None
    assert item["measured_counts"]["input"] == 2 and item["invocations"] == 3
    assert "In 200*" in "\n".join(usage.lines(data))


def test_days_and_claude(state):
    zone = usage.timezone("Europe/Warsaw")
    now = datetime(2026, 3, 30, 8, tzinfo=zone).timestamp()
    start = datetime(2026, 3, 29, tzinfo=zone).timestamp()
    with d.connect(state) as db:
        item = launch(db, "first", "claude", "bank", start)
        for i, stamp in enumerate([start - 1, start, start + 23 * 3600 - 1, start + 23 * 3600]):
            for category in ("new_input", "cache_read", "cache_write", "output"):
                point = interactive.Counter(SESSION, "model", category, 1, i + 2, i + 1)
                interactive.store_observations(db, item, [(SESSION, point)], stamp)
    report = usage.snapshot("yesterday", "day", zone, now)
    (row,) = report["items"]
    assert report["end"] - report["start"] == 23 * 3600
    assert row["day"] == "2026-03-29" and row["new_input"] == row["cache_read"] == 2
    assert row["input"] is None and row["cache_hit_ratio"] is None
    assert len(usage.snapshot("7d", "day", zone, now)["items"]) == 3
    assert "14-day" in str(usage.snapshot("30d", "day", zone, now)["warnings"])


def test_unavailable(state, monkeypatch):
    assert usage.snapshot()["status"] == "unavailable" and not state.exists()
    monkeypatch.setenv("ORCAN_DIAGNOSTICS_ENABLED", "0")
    assert usage.snapshot()["status"] == "disabled"
    monkeypatch.setenv("ORCAN_DIAGNOSTICS_ENABLED", "1")
    monkeypatch.setenv("ORCAN_DIAGNOSTICS_INTERACTIVE_USAGE", "0")
    with d.connect(state) as db:
        db.execute("PRAGMA user_version=200")
    assert usage.snapshot()["status"] == "unavailable"
    path = state / "observations.sqlite"
    path.rename(state / "original")
    path.symlink_to(state / "original")
    assert usage.snapshot()["status"] == "unavailable"
    with pytest.raises(ValueError):
        usage.timezone("../../escape")


@pytest.mark.integration
def test_host(state):
    seed(state, time.time() - 5)
    script = """
    set -eu
    source cli/commands/attention.sh
    orcan_require_docker() { :; }
    orcan_load_config() { :; }
    orcan_running_container_name() { echo fixture; }
    docker() {
        [[ "$1 $2 $3" == "exec fixture orcan-attention" ]] || return 42
        shift 2
        "$@"
    }
    orcan_cmd_attention --usage --period 7d --group-by=role --timezone UTC --json
    """
    raw = subprocess.check_output(
        ["bash", "-c", script],
        cwd=ROOT,
        text=True,
        env={**os.environ, "PATH": f"{BIN}:{os.environ['PATH']}"},
    )
    assert json.loads(raw)["items"][0]["input"] == 100


def test_limits_and_isolation(state, monkeypatch):
    with d.connect(state):
        pass
    assert usage.snapshot(now=NOW)["items"] == []
    seed(state, NOW - 5)
    with d.connect(state) as db:
        launch(db, "new", "codex", "other", NOW - 1)
    assert usage.snapshot(now=NOW)["registered_launches"] == 2
    monkeypatch.setattr(usage, "LIMIT", 1)
    result = usage.snapshot(now=NOW)
    assert len(result["items"]) == 1 and "1 of 2" in str(result["warnings"])
    monkeypatch.setenv("ORCAN_DIAGNOSTICS_STATE", str(state.parent / "other"))
    assert usage.snapshot(now=NOW)["status"] == "unavailable"
    monkeypatch.setenv("ORCAN_DIAGNOSTICS_STATE", str(state))
    (state / "observations.sqlite-wal").touch(mode=0o600)
    assert usage.snapshot(now=NOW)["status"] == "unavailable"
    assert not (state / "observations.sqlite-shm").exists()


def contents(state):
    return {entry.name: entry.read_bytes() for entry in state.iterdir()}


def test_wal_never_opens_or_updates_sidecars(state, monkeypatch):
    seed(state, NOW - 5)
    with closing(sqlite3.connect(state / "observations.sqlite")) as writer:
        for i in range(2):
            launch(writer, str(i), "codex", "bank", NOW - 1)
            writer.commit()
            before = contents(state)
            assert "observations.sqlite-shm" in before
            assert usage.snapshot(now=NOW)["status"] == "unavailable"
            assert contents(state) == before

        # Closing the writer after detecting WAL must never lead to a
        # normal SQLite open on the now checkpointed main file.
        original = Path.lstat
        checkpoint = {}

        def close_after_stat(path):
            result = original(path)
            if path.name == "observations.sqlite-wal":
                writer.close()
                checkpoint.update(contents(state))
            return result

        with monkeypatch.context() as patch:
            patch.setattr(Path, "lstat", close_after_stat)
            assert usage.snapshot(now=NOW)["status"] == "unavailable"
            assert list(checkpoint) == ["observations.sqlite"]
            assert contents(state) == checkpoint
    assert usage.snapshot(now=NOW)["registered_launches"] == 3
    assert contents(state) == checkpoint


def test_checkpoint_during_open_discards_snapshot(state, monkeypatch):
    seed(state, NOW - 5)
    connect = sqlite3.connect
    checkpoint = {}

    def race(address, **kwargs):
        assert "immutable=1" in address
        with closing(connect(state / "observations.sqlite")) as db:
            launch(db, "new", "codex", "bank", NOW - 1)
            db.commit()
        checkpoint.update(contents(state))
        return connect(address, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", race)
    result = usage.snapshot(now=NOW)
    assert result["status"] == "unavailable" and not result["items"]
    assert list(checkpoint) == ["observations.sqlite"]
    assert contents(state) == checkpoint
