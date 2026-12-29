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
    from orcan import quick_registry

    monkeypatch.setenv("ORCAN_PROJECTS_ROOT", str(proc.parent))
    monkeypatch.setattr(quick_registry, "records", lambda: pytest.fail("unexpected registry scan"))
    monkeypatch.setattr(resources.attention_tmux, "live_panes", lambda *_, **kwargs: [])
    monkeypatch.setattr(resources.attention_tmux, "tmux", lambda *_: "")
    assert resources.attention_tmux.refresh_status() == 0
    monkeypatch.setattr(quick_registry, "records", list)
    for args in ([], ["--history"], ["--agents"]):
        monkeypatch.setattr("sys.argv", ["orcan-attention", *args])
        assert attention.main() == 0


def test_slow_memory_does_not_change_cpu_interval(counters, monkeypatch):
    _, group = counters
    now = [0.0]

    def read(path):
        if path == group / "cpu.stat":
            return f"usage_usec {int(now[0] * 1000000)}".encode()
        if path != group / "memory.current":
            raise FileNotFoundError
        now[0] += 0.1
        return b"123"

    monkeypatch.setattr(resources, "read", read)
    monkeypatch.setattr(resources.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(resources.time, "sleep", lambda delay: now.__setitem__(0, now[0] + delay))
    data = resources.sample()
    assert data["elapsed_seconds"] == pytest.approx(0.2)
    assert data["cgroup"]["cpu_cores"] == pytest.approx(1.0)
    assert now[0] == pytest.approx(0.3)


def test_same_workspace_name_changed_root_is_unassigned(counters, monkeypatch):
    proc, _ = counters
    process(proc, 1, 0, 1)
    process(proc, 2, 1, 2)
    config = proc.parent / "config.json"

    def change_root(_):
        config.write_text(config.read_text().replace("/one", "/private"))

    lines = iter(["10\t%1\t1\t0\tone\t/one", "10\t%1\t1\t0\tone\t/private"])
    monkeypatch.setattr(resources.time, "sleep", change_root)
    monkeypatch.setattr(resources.attention_tmux, "tmux", lambda *a, **kw: next(lines))
    data = resources.sample()
    (row,) = data["estimates"]
    assert row["workspace"] is None and row["processes"] == 2
    assert "/private" not in json.dumps(data) and "/one" not in json.dumps(data)


def test_cpu_quota_throttling_pressure_and_disk(counters, monkeypatch):
    _, group = counters
    (group / "cpu.max").write_text("350000 100000")
    (group / "memory.max").write_text("6442450944")
    (group / "cpu.stat").write_text("usage_usec 0\nnr_periods 50\nnr_throttled 20")
    (group / "cpu.pressure").write_text("some avg10=24.50 avg60=2\nfull avg10=1.5")
    (group / "io.pressure").write_text("some avg10=0.00")
    (group / "memory.pressure").write_text("some avg10=nan")
    monkeypatch.setattr(
        resources.time, "sleep",
        lambda _: (group / "cpu.stat").write_text("usage_usec 5\nnr_periods 52\nnr_throttled 21"),
    )
    from types import SimpleNamespace
    monkeypatch.setattr(resources.shutil, "disk_usage", lambda _: SimpleNamespace(free=5, total=9))
    data = resources.sample()
    limits = data["constraints"]
    assert limits["cpu_quota_cores"] == 3.5
    assert limits["memory_limit_bytes"] == 6 * 2**30
    assert limits["root_filesystem"] == {"free_bytes": 5, "total_bytes": 9}
    assert limits["pressure_some_avg10_pct"] == {"cpu": 24.5, "memory": None, "io": 0.0}
    assert "Throttled periods: 1/2" in str(resources.lines(data))


def test_unlimited_reset_and_missing_metrics(counters, monkeypatch):
    _, group = counters
    (group / "cpu.max").write_text("max 100000")
    (group / "memory.max").write_text("max")
    (group / "cpu.stat").write_text("nr_periods 99\nnr_throttled 77")
    monkeypatch.setattr(
        resources.time, "sleep",
        lambda _: (group / "cpu.stat").write_text("nr_periods 1\nnr_throttled 0"),
    )
    data = resources.sample()
    limits = data["constraints"]
    assert limits["cpu_quota_cores"] == limits["memory_limit_bytes"] == "max"
    assert limits["periods"] is None and limits["throttled_periods"] is None
    assert "Throttled periods: n/a" in str(resources.lines(data))
