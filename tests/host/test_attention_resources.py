"""One-shot resource estimates from synthetic stat files, never system processes."""

import json
import os

import pytest
from orcan import attention
from orcan import attention_resources as resources


def process(root, pid, parent, start, ticks=0, rss=3):
    folder = root / str(pid)
    folder.mkdir(exist_ok=True)
    fields = ["0"] * 22
    fields[0] = "S"
    for index, value in ((1, parent), (11, ticks), (19, start), (21, rss)):
        fields[index] = str(value)
    (folder / "stat").write_text(f"{pid} (private ) name) " + " ".join(fields))


@pytest.fixture
def counters(tmp_path, monkeypatch):
    proc = tmp_path / "proc"
    cgroup = tmp_path / "group"
    proc.mkdir()
    cgroup.mkdir()
    monkeypatch.setattr(resources, "PROC", proc)
    monkeypatch.setattr(resources, "CGROUP", cgroup)
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps({"workspaces": [{"name": n, "root": "/" + n} for n in ("one", "two")]})
    )
    monkeypatch.setenv("ORCAN_CONFIG", str(config))
    monkeypatch.setattr(
        resources.attention_tmux,
        "tmux",
        lambda *a, **kw: (
            "10\t%1\t1\t0\tone\t/one\n10\t%2\t3\t0\ttwo\t/two\n10\t%2\t3\t0\tone\t/one\n10\t%3\t7\t0\ttwo\t/two"
        ),
    )
    monkeypatch.setattr(resources.time, "sleep", lambda _: None)
    return proc, cgroup


def test_partition_and_cpu(counters, monkeypatch, capsys):
    proc, group = counters
    (group / "cpu.stat").write_text("usage_usec 100\n")
    (group / "memory.current").write_text("2048")
    for pid, parent in [(1, 0), (2, 1), (3, 0), (4, 3), (5, 88), (6, 2), (7, 0), (8, 7), (9, 1)]:
        process(proc, pid, parent, pid)
    now = [0.0]
    monkeypatch.setattr(resources.time, "monotonic", lambda: now[0])

    def advance(_):
        now[0] += 1
        (group / "cpu.stat").write_text("usage_usec 500100\n")
        process(proc, 2, 1, 2, os.sysconf("SC_CLK_TCK"))
        process(proc, 6, 2, 100)
        (proc / "9/stat").unlink()

    monkeypatch.setattr(resources.time, "sleep", advance)
    monkeypatch.setattr("sys.argv", ["orcan-attention", "--resources", "--json"])
    assert attention.main() == 0
    raw = capsys.readouterr().out
    assert "private" not in raw
    data = json.loads(raw)
    assert data["cgroup"] == {"cpu_cores": 0.5, "memory_bytes": 2048}
    assert data["visible_processes"] == 8
    groups = {row["workspace"]: row for row in data["estimates"]}
    assert groups["one"]["cpu_cores"] == 1
    assert groups["one"]["rss_bytes"] == 6 * os.sysconf("SC_PAGE_SIZE")
    assert {key: row["processes"] for key, row in groups.items()} == {"one": 2, "two": 2, None: 4}
    assert data["warnings"]


def test_missing_or_unreadable_data(counters, monkeypatch):
    proc, group = counters
    proc.rmdir()
    (group / "cpu.stat").write_text("usage_usec invalid")
    monkeypatch.setattr(resources.attention_tmux, "tmux", lambda *a, **kw: "bad")
    data = resources.sample()
    assert data["visible_processes"] is None and not data["estimates"]
    assert data["cgroup"] == {"cpu_cores": None, "memory_bytes": None}
    assert "n/a" in str(resources.lines(data)) and data["warnings"]


def test_bounded_and_no_scan_on_normal_views(counters, monkeypatch):
    proc, _ = counters
    for pid in range(1, 5):
        process(proc, pid, 0, pid)
    monkeypatch.setattr(resources, "MAX_PROCESSES", 2)
    result = resources.sample()
    assert result["visible_processes"] == 2
    assert "Process sample limited" in result["warnings"]


def test_changed_binding_and_idle_paths(counters, monkeypatch):
    proc, _ = counters
    process(proc, 1, 0, 1)
    process(proc, 2, 1, 2)
    snapshots = iter([{1: ("10", "%1", "one")}, {1: ("10", "%2", "two")}])
    monkeypatch.setattr(resources, "assignments", lambda _: next(snapshots))
    (row,) = resources.sample()["estimates"]
    assert row["workspace"] is None and row["processes"] == 2
    monkeypatch.setattr(resources, "sample", lambda: pytest.fail("unexpected sampling"))
    monkeypatch.setattr(resources.attention_tmux, "live_panes", lambda *_: [])
    monkeypatch.setattr(resources.attention_tmux, "tmux", lambda *_: "")
    assert resources.attention_tmux.refresh_status() == 0
    for args in ([], ["--history"], ["--agents"]):
        monkeypatch.setattr("sys.argv", ["orcan-attention", *args])
        assert attention.main() == 0
