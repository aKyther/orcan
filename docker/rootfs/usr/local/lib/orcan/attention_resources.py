"""One local resource sample. No process arguments, environment or telemetry."""

from __future__ import annotations

import json
import os
import stat
import time
from dataclasses import dataclass
from pathlib import Path

from orcan import attention_tmux, diagnostics, workspaces
from orcan.attention import MAX_WORKSPACES, clean

PROC = Path("/proc")
CGROUP = Path("/sys/fs/cgroup")
MAX_PROCESSES = 4096
PANES = "#{pid}\t#{pane_id}\t#{pane_pid}\t#{pane_dead}\t#{s/[\r\n\t]/?/:ORCAN_WORKSPACE_NAME}\t#{s/[\r\n\t]/?/:ORCAN_WORKSPACE_ROOT}"


@dataclass(frozen=True)
class Process:
    parent: int
    start: int
    ticks: int
    rss: int
    sampled: float


def read(path: Path) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError
        return os.read(fd, 4096)
    finally:
        os.close(fd)


def processes(warnings: set[str]) -> dict[int, Process]:
    result = {}
    deadline = time.monotonic() + 0.35
    page = os.sysconf("SC_PAGE_SIZE")
    try:
        with os.scandir(PROC) as entries:
            for index, entry in enumerate(entries):
                if (
                    index >= MAX_PROCESSES + 256
                    or len(result) >= MAX_PROCESSES
                    or time.monotonic() > deadline
                ):
                    warnings.add("Process sample limited")
                    break
                if not entry.name.isdecimal() or not entry.is_dir(follow_symlinks=False):
                    continue
                try:
                    # As in agent_signals.process, fields after the last ')' start at 3.
                    fields = read(Path(entry.path) / "stat").rsplit(b")", 1)[1].split()
                    if fields[0] in (b"X", b"Z"):
                        continue
                    parent, user, system, start, rss = (int(fields[i]) for i in (1, 11, 12, 19, 21))
                    if min(parent, user, system, start, rss) < 0:
                        raise ValueError
                    result[int(entry.name)] = Process(
                        parent, start, user + system, rss * page, time.monotonic()
                    )
                except (ValueError, OSError, IndexError):
                    warnings.add("Some processes disappeared or were unreadable")
    except OSError:
        warnings.add("Process data unavailable")
    return result


def assignments(warnings: set[str]) -> dict[int, tuple[str, str, str] | None]:
    try:
        config = Path(os.environ.get("ORCAN_CONFIG") or workspaces.DEFAULT_CONFIG)
        if not config.is_file() or config.stat().st_size > 4 * 1024 * 1024:
            raise ValueError
        spaces = {}
        for index, ws in enumerate(workspaces.iter_workspaces(workspaces.load_config(config))):
            if index >= MAX_WORKSPACES:
                warnings.add("Workspace list limited")
                break
            if ws["root"]:
                spaces[ws["name"], ws["root"]] = clean(ws["name"])
        lines = attention_tmux.tmux("list-panes", "-a", "-F", PANES, timeout=0.4).split("\n")
        if len(lines) > 512:
            raise ValueError
        result = {}
        for line in lines:
            server, pane, pid, dead, name, root = line.split("\t")
            if dead != "0":
                continue
            workspace = spaces.get((name, root))
            key = int(pid)
            value = (server, pane, workspace) if workspace else None
            if result.setdefault(key, value) != value:
                result[key] = None
        return result
    except (ValueError, TypeError, RuntimeError, *attention_tmux.TMUX_ERRORS):
        warnings.add("Workspace attribution unavailable")
        return {}


def owner(pid: int, table: dict[int, Process], panes: dict) -> tuple | None:
    for _ in range(64):
        if pid in panes:
            return panes[pid]
        process = table[pid]
        parent = table.get(process.parent)
        if not parent or parent.start > process.start:
            break
        pid = process.parent
    return None


def counters() -> diagnostics.Counters:
    def counter(name: str, prefix: bytes = b"") -> int | None:
        try:
            number = next(
                int(line.removeprefix(prefix))
                for line in read(CGROUP / name).splitlines()
                if line.startswith(prefix)
            )
            return number if number >= 0 else None
        except (ValueError, OSError, StopIteration):
            return None

    return diagnostics.Counters(
        counter("cpu.stat", b"usage_usec "), counter("memory.current"), None
    )


def sample() -> dict:
    warnings = set()
    roots = assignments(warnings)
    before = processes(warnings)
    initial = counters()
    start = time.monotonic()
    time.sleep(0.2)
    current = counters()
    elapsed = time.monotonic() - start
    after = processes(warnings)
    end_roots = assignments(warnings)
    group = diagnostics.resource_sample(time.time(), elapsed, initial, current)
    if group.cpu_cores is None or group.memory_bytes is None:
        warnings.add("Cgroup v2 data incomplete")
    if not after:
        warnings.add("Process data unavailable")
    stable = {
        pid: roots.get(pid)
        if roots.get(pid) == end_roots.get(pid)
        and pid in before
        and pid in after
        and before[pid].start == after[pid].start
        else None
        for pid in roots.keys() | end_roots.keys()
    }
    buckets = {}
    ticks_per_second = os.sysconf("SC_CLK_TCK")
    for pid, proc in after.items():
        previous = before.get(pid)
        paired = previous and previous.start == proc.start and previous.ticks <= proc.ticks
        target = owner(pid, after, stable)
        workspace = None
        if paired and target and owner(pid, before, stable) == target:
            workspace = target[2]
        row = buckets.setdefault(
            workspace, {"workspace": workspace, "processes": 0, "rss_bytes": 0, "cpu_cores": None}
        )
        row["processes"] += 1
        row["rss_bytes"] += proc.rss
        if paired and proc.sampled > previous.sampled:
            row["cpu_cores"] = (row["cpu_cores"] or 0) + (
                proc.ticks - previous.ticks
            ) / ticks_per_second / (proc.sampled - previous.sampled)
        else:
            warnings.add("Process CPU sample incomplete")
    if before.keys() - after.keys():
        warnings.add("Some processes exited")
    return {
        "elapsed_seconds": elapsed,
        "cgroup": {"cpu_cores": group.cpu_cores, "memory_bytes": group.memory_bytes},
        "visible_processes": len(after) or None,
        "estimates": sorted(buckets.values(), key=lambda row: row["workspace"] or ""),
        "warnings": sorted(warnings),
    }


def lines(data: dict) -> list[str]:
    def metric(number, scale=1):
        return "n/a" if number is None else f"{number / scale:.2f}"

    group = data["cgroup"]
    output = [
        f"Cgroup v2: {metric(group['cpu_cores'])} cores  {metric(group['memory_bytes'], 2**20)} MiB",
        f"Visible processes: {data['visible_processes'] or 'n/a'}   Sample: {data['elapsed_seconds']:.2f}s",
        "Estimates by pane ancestry. Shared RSS may overlap.",
        " CPU cores    RSS MiB    PIDs   Workspace",
    ]
    for row in data["estimates"]:
        label = row["workspace"] or "[unassigned / shared]"
        output.append(
            f"{metric(row['cpu_cores']):>10} {metric(row['rss_bytes'], 2**20):>10} {row['processes']:>7}   {label}"
        )
    return output + data["warnings"]


def report(as_json: bool) -> int:
    data = sample()
    print(json.dumps(data) if as_json else "\n".join(lines(data)))
    return 0
