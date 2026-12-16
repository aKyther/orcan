"""Private, instance-scoped metadata for the optional diagnostics dashboard."""

from __future__ import annotations

import contextlib
import math
import os
import re
import sqlite3
import stat
from dataclasses import dataclass
from pathlib import Path

SCHEMA_VERSION = 5
RETENTION_SECONDS = 14 * 86400
MAX_SAMPLES = 43_200
MAX_EVENTS = 25_000
MAX_RUNS = 2_000
EVENTS = {
    "review_started",
    "model_called",
    "request_submitted",
    "request_confirmed",
    "message_submitted",
    "model_usage",
    "request_attempted",
    "request_pending",
    "request_ambiguous",
    "result_saved",
    "delivery_attempted",
    "delivery_submitted",
    "delivery_confirmed",
    "delivery_pending",
    "delivery_ambiguous",
    "review_failed",
}
MODES = {"tracked", "managed", "message"}
ID = re.compile(r"[a-zA-Z0-9._:-]{1,96}")
WINDOW_LABEL = re.compile(r"[a-zA-Z0-9][-a-zA-Z0-9 ._]{0,63}")
WINDOW_FIELDS = (
    ("server_id", "TEXT"),
    ("window_id", "TEXT"),
    ("window_label", "TEXT"),
    ("window_index", "INTEGER"),
)
SHA = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
SCHEMA = """
CREATE TABLE IF NOT EXISTS usage_identity (singleton INTEGER PRIMARY KEY CHECK (singleton = 1), salt BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS usage_launches (
    id TEXT NOT NULL PRIMARY KEY, captured REAL NOT NULL, agent TEXT NOT NULL,
    workspace TEXT NOT NULL, tab_id TEXT NOT NULL,
    server_id TEXT, window_id TEXT, window_label TEXT, window_index INTEGER, role_at_launch TEXT
);
CREATE TABLE IF NOT EXISTS usage_observations (
    id TEXT NOT NULL PRIMARY KEY, launch_id TEXT NOT NULL REFERENCES usage_launches(id) ON DELETE CASCADE,
    captured REAL NOT NULL, session_id TEXT NOT NULL, model TEXT,
    category TEXT NOT NULL, tokens INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS usage_watermarks (
    id TEXT NOT NULL PRIMARY KEY, launch_id TEXT NOT NULL REFERENCES usage_launches(id) ON DELETE CASCADE,
    ended INTEGER NOT NULL, value INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS usage_by_time ON usage_observations(captured);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT NOT NULL PRIMARY KEY, version TEXT, source_revision TEXT, image_id TEXT, started REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS samples (
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    captured REAL NOT NULL, elapsed_seconds REAL, cpu_cores REAL, memory_bytes INTEGER,
    rx_bytes INTEGER, tx_bytes INTEGER, configured_workspaces INTEGER,
    sessions INTEGER, windows INTEGER, panes INTEGER, agent_panes INTEGER,
    PRIMARY KEY (run_id, captured)
);
CREATE TABLE IF NOT EXISTS review_events (
    event_id TEXT NOT NULL PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    captured REAL NOT NULL, kind TEXT NOT NULL, request_id TEXT NOT NULL, group_id TEXT,
    workspace TEXT, mode TEXT NOT NULL, reviewer_count INTEGER, base_sha TEXT, revision TEXT,
    patch_bytes INTEGER, model TEXT, calls INTEGER, input_tokens INTEGER, output_tokens INTEGER,
    cost_usd REAL, monotonic_seconds REAL, attempt INTEGER,
    payload_bytes INTEGER, tab_id TEXT, agent TEXT, cached_input_tokens INTEGER, cache_write_tokens INTEGER,
    server_id TEXT, window_id TEXT, window_label TEXT, window_index INTEGER
);
CREATE INDEX IF NOT EXISTS review_by_run ON review_events(run_id, captured);
CREATE INDEX IF NOT EXISTS samples_by_time ON samples(captured);
"""


@dataclass(frozen=True)
class Runtime:
    id: str
    started: float
    version: str | None = None
    source_revision: str | None = None
    image_id: str | None = None


@dataclass(frozen=True)
class Counters:
    cpu_usecs: int | None
    memory_bytes: int | None
    traffic: dict[str, tuple[int, int]] | None


@dataclass(frozen=True)
class Sample:
    captured: float
    elapsed_seconds: float | None
    cpu_cores: float | None
    memory_bytes: int | None
    rx_bytes: int | None
    tx_bytes: int | None
    configured_workspaces: int | None = None
    sessions: int | None = None
    windows: int | None = None
    panes: int | None = None
    agent_panes: int | None = None


@dataclass(frozen=True)
class ReviewEvent:
    event_id: str
    captured: float
    kind: str
    request_id: str
    mode: str
    group_id: str | None = None
    workspace: str | None = None
    reviewer_count: int | None = None
    base_sha: str | None = None
    revision: str | None = None
    patch_bytes: int | None = None
    model: str | None = None
    calls: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
    monotonic_seconds: float | None = None
    attempt: int | None = None
    payload_bytes: int | None = None
    tab_id: str | None = None
    agent: str | None = None
    cached_input_tokens: int | None = None
    cache_write_tokens: int | None = None
    server_id: str | None = None
    window_id: str | None = None
    window_label: str | None = None
    window_index: int | None = None


def identifier(value, pattern=ID):
    if value is not None and (
        not isinstance(value, str) or not pattern.fullmatch(value)
    ):
        raise ValueError("Invalid diagnostics metadata identifier")
    return value


def required_id(value):
    if value is None:
        raise ValueError("Missing diagnostics metadata identifier")
    return identifier(value)


def nonnegative(value):
    if value is not None and (
        type(value) not in (int, float) or not math.isfinite(value) or value < 0
    ):
        raise ValueError("Invalid diagnostics measurement")
    return value


@contextlib.contextmanager
def connect(directory: Path, *, readonly=False):
    if not readonly:
        directory.mkdir(mode=0o700, exist_ok=True)
    metadata = directory.lstat()
    if (
        not stat.S_ISDIR(metadata.st_mode)
        or metadata.st_uid != os.getuid()
        or metadata.st_mode & 0o077
    ):
        raise ValueError("Diagnostics state directory must be private")
    path = directory / "observations.sqlite"
    if not readonly:
        descriptor = os.open(path, os.O_CREAT | os.O_RDONLY | os.O_NOFOLLOW, 0o600)
        os.close(descriptor)
    metadata = path.lstat()
    if (
        not stat.S_ISREG(metadata.st_mode)
        or metadata.st_nlink != 1
        or metadata.st_uid != os.getuid()
        or metadata.st_mode & 0o077
    ):
        raise ValueError("Diagnostics database must be private")
    uri = path.resolve().as_uri() + ("?mode=ro" if readonly else "?mode=rw")
    with contextlib.closing(sqlite3.connect(uri, uri=True, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        if not readonly:
            db.execute("PRAGMA journal_size_limit=1048576")
        if not readonly:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                db.execute("PRAGMA journal_mode=WAL")
            if version in (0, 1, 2, 3, 4):
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    version = db.execute("PRAGMA user_version").fetchone()[0]
                    if version in (0, 1, 2, 3):
                        for statement in SCHEMA.split(";"):
                            if statement.strip() and (
                                version == 0 or "usage_" in statement
                            ):
                                db.execute(statement)
                    if version == 1:
                        db.execute(
                            "ALTER TABLE review_events ADD COLUMN monotonic_seconds REAL"
                        )
                        db.execute(
                            "ALTER TABLE review_events ADD COLUMN attempt INTEGER"
                        )
                    if version in (1, 2):
                        for column, sql_type in (
                            ("payload_bytes", "INTEGER"),
                            ("tab_id", "TEXT"),
                            ("agent", "TEXT"),
                            ("cached_input_tokens", "INTEGER"),
                            ("cache_write_tokens", "INTEGER"),
                        ):
                            db.execute(
                                f"ALTER TABLE review_events ADD COLUMN {column} {sql_type}"
                            )
                    if version in (1, 2, 3, 4):
                        for column, sql_type in WINDOW_FIELDS:
                            db.execute(
                                f"ALTER TABLE review_events ADD COLUMN {column} {sql_type}"
                            )
                            if version == 4:
                                db.execute(
                                    f"ALTER TABLE usage_launches ADD COLUMN {column} {sql_type}"
                                )
                        if version == 4:
                            db.execute(
                                "ALTER TABLE usage_launches ADD COLUMN role_at_launch TEXT"
                            )
                    if version in (0, 1, 2, 3, 4):
                        db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        with db:
            if readonly:
                db.execute("BEGIN")
            if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                raise ValueError("Unsupported diagnostics database schema")
            yield db


def remember_run(db, runtime: Runtime):
    values = (
        required_id(runtime.id),
        identifier(runtime.version),
        identifier(runtime.source_revision, SHA),
        identifier(runtime.image_id),
        nonnegative(runtime.started),
    )
    inserted = db.execute(
        "INSERT INTO runs (id, version, source_revision, image_id, started) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(id) DO NOTHING",
        values,
    )
    if not inserted.rowcount:
        stored = db.execute("SELECT * FROM runs WHERE id = ?", (values[0],)).fetchone()
        # The wall-clock boot estimate can move without changing the runtime.
        if tuple(stored)[:-1] != values[:-1]:
            raise ValueError(
                "Runtime ID was already recorded with different provenance"
            )


def remember_sample(db, run_id: str, sample: Sample):
    values = tuple(nonnegative(value) for value in vars(sample).values())
    db.execute(
        "INSERT INTO samples VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
        (required_id(run_id), *values),
    )


def window_identity_values(
    server_id=None, window_id=None, window_label=None, window_index=None
):
    if window_index is not None and (
        type(window_index) is not int or not 0 <= window_index <= 2**31 - 1
    ):
        raise ValueError("Invalid diagnostics window index")
    return (
        identifier(server_id),
        identifier(window_id),
        identifier(window_label, WINDOW_LABEL),
        window_index,
    )


def review_values(run_id: str, event: ReviewEvent):
    if event.mode not in MODES or event.kind not in EVENTS:
        raise ValueError("Unknown diagnostics review event")
    return (
        required_id(event.event_id),
        required_id(run_id),
        nonnegative(event.captured),
        event.kind,
        required_id(event.request_id),
        identifier(event.group_id),
        identifier(event.workspace),
        event.mode,
        nonnegative(event.reviewer_count),
        identifier(event.base_sha, SHA),
        identifier(event.revision, SHA),
        nonnegative(event.patch_bytes),
        identifier(event.model),
        nonnegative(event.calls),
        nonnegative(event.input_tokens),
        nonnegative(event.output_tokens),
        nonnegative(event.cost_usd),
        nonnegative(event.monotonic_seconds),
        nonnegative(event.attempt),
        nonnegative(event.payload_bytes),
        identifier(event.tab_id),
        identifier(event.agent),
        nonnegative(event.cached_input_tokens),
        nonnegative(event.cache_write_tokens),
        *window_identity_values(
            event.server_id, event.window_id, event.window_label, event.window_index
        ),
    )


def remember_event(db, run_id: str, event: ReviewEvent):
    values = review_values(run_id, event)
    inserted = db.execute(
        "INSERT INTO review_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(event_id) DO NOTHING",
        values,
    )

    if not inserted.rowcount:
        stored = db.execute(
            "SELECT * FROM review_events WHERE event_id = ?", (values[0],)
        ).fetchone()
        if tuple(stored) != values:
            raise ValueError("Event ID was already recorded with different metadata")


def retain(db, now: float):
    cutoff = now - RETENTION_SECONDS
    for table, limit in (
        ("samples", MAX_SAMPLES),
        ("review_events", MAX_EVENTS),
        ("runs", MAX_RUNS),
        ("usage_launches", MAX_EVENTS),
        ("usage_observations", MAX_EVENTS),
    ):
        column = "started" if table == "runs" else "captured"
        # Retention is decided by immutable timestamps, never by client queries.
        if table == "runs":
            db.execute(
                "DELETE FROM runs WHERE started < ? "
                "AND id NOT IN (SELECT run_id FROM samples UNION SELECT run_id FROM review_events)",
                (cutoff,),
            )
        else:
            db.execute(f"DELETE FROM {table} WHERE {column} < ?", (cutoff,))
        db.execute(
            f"DELETE FROM {table} WHERE rowid IN "
            f"(SELECT rowid FROM {table} ORDER BY {column} DESC, rowid DESC LIMIT -1 OFFSET ?)",
            (limit,),
        )


def resource_sample(
    now, elapsed, before: Counters | None, current: Counters, *, max_elapsed=180
) -> Sample:
    cpu = rx = tx = None
    if before is not None and elapsed is not None and 0 < elapsed <= max_elapsed:
        if (
            before.cpu_usecs is not None
            and current.cpu_usecs is not None
            and current.cpu_usecs >= before.cpu_usecs
        ):
            cpu = (current.cpu_usecs - before.cpu_usecs) / (elapsed * 1_000_000)
        if (
            before.traffic
            and current.traffic
            and before.traffic.keys() == current.traffic.keys()
        ):
            deltas = [
                (rx_now - before.traffic[name][0], tx_now - before.traffic[name][1])
                for name, (rx_now, tx_now) in current.traffic.items()
            ]
            if all(rx_delta >= 0 and tx_delta >= 0 for rx_delta, tx_delta in deltas):
                rx, tx = map(sum, zip(*deltas, strict=True))
    else:
        elapsed = None
    return Sample(now, elapsed, cpu, current.memory_bytes, rx, tx)


def read_counters(cgroup: Path | None, net_dev: Path) -> Counters:
    def counter(path, prefix=""):
        try:
            return next(
                int(line.removeprefix(prefix))
                for line in path.read_text().splitlines()
                if line.startswith(prefix)
            )
        except (OSError, ValueError, StopIteration):
            return None

    traffic = None
    try:
        items = {}
        for line in net_dev.read_text().splitlines()[2:]:
            name, _, columns = line.partition(":")
            if name.strip() != "lo":
                fields = columns.split()
                items[name.strip()] = (int(fields[0]), int(fields[8]))
        traffic = items
    except (OSError, ValueError, IndexError):
        pass
    return Counters(
        counter(cgroup / "cpu.stat", "usage_usec ") if cgroup else None,
        counter(cgroup / "memory.current") if cgroup else None,
        traffic,
    )


def recent(db, limit=120):
    """Read bounded history without collecting samples or altering state."""
    limit = min(500, max(1, limit))
    result = {
        name: [
            dict(row)
            for row in db.execute(
                f"SELECT * FROM {name} ORDER BY {column} DESC LIMIT ?", (limit,)
            )
        ]
        for name, column in (
            ("runs", "started"),
            ("samples", "captured"),
            ("review_events", "captured"),
        )
    }
    # Keep absent usage distinguishable from measured zero in every query path.
    for row in result["review_events"]:
        row["kind"] = observation_kind(row)
        row["pane_id"] = row["tab_id"]
    result["schema"] = SCHEMA_VERSION
    return result


def current_runtime(
    proc: Path = Path("/proc"), version_file: Path = Path("/etc/orcan/version")
) -> Runtime:
    import hashlib

    boot = (proc / "sys/kernel/random/boot_id").read_text().strip()
    start = int((proc / "1/stat").read_text().rsplit(")", 1)[1].split()[19])
    namespace = (proc / "1/ns/pid").stat().st_ino
    boot_time = next(
        int(line.split()[1])
        for line in (proc / "stat").read_text().splitlines()
        if line.startswith("btime ")
    )
    run_id = hashlib.sha256(f"{boot}:{namespace}:{start}".encode()).hexdigest()[:32]
    try:
        version = version_file.read_text().strip()
    except OSError:
        version = None
    return Runtime(run_id, boot_time + start / os.sysconf("SC_CLK_TCK"), version)


def compare_window(
    db,
    start,
    end,
    *,
    workspace=None,
    mode=None,
    reviewers=None,
    min_patch=None,
    max_patch=None,
    model=None,
):
    """Compare request cohorts by start time, never fill missing usage with zeros."""
    from statistics import median

    tasks = {}
    for row in db.execute(
        "SELECT e.*, r.version FROM review_events e JOIN runs r ON r.id=e.run_id "
        "WHERE e.captured < ? ORDER BY e.captured",
        (end,),
    ):
        key = (row["mode"], row["group_id"] or row["request_id"], row["revision"])
        tasks.setdefault(key, []).append(row)
    runs = []
    for (_, task_id, _), events in tasks.items():
        anchor = next((row for row in events if row["kind"] == "review_started"), None)
        if anchor is None or anchor["captured"] < start:
            continue
        if any(
            value is not None and anchor[key] != value
            for key, value in (
                ("workspace", workspace),
                ("mode", mode),
                ("reviewer_count", reviewers),
            )
        ):
            continue
        patch = anchor["patch_bytes"]
        if min_patch is not None and (patch is None or patch < min_patch):
            continue
        if max_patch is not None and (patch is None or patch > max_patch):
            continue
        if model is not None and not any(row["model"] == model for row in events):
            continue
        results = [row for row in events if row["kind"] == "result_saved"]
        submitted = [row for row in events if row["kind"] == "delivery_submitted"]

        def duration(row, anchor=anchor):
            prior, current = anchor["monotonic_seconds"], row["monotonic_seconds"]
            if (
                row["run_id"] == anchor["run_id"]
                and prior is not None
                and current is not None
                and current >= prior
            ):
                return current - prior
            return None

        result_delays = [duration(row) for row in results]
        submission_delays = [duration(row) for row in submitted]
        calls = [row for row in events if row["calls"] is not None]
        by_usage_id = {
            (row["run_id"], row["request_id"], row["event_id"]): row
            for row in events
            if row["kind"] == "model_usage"
        }
        usage = [
            row
            for call in calls
            for row in [
                by_usage_id.get(
                    (call["run_id"], call["request_id"], call["event_id"] + ":usage"),
                    call,
                )
            ]
            if row["input_tokens"] is not None and row["output_tokens"] is not None
        ]
        expected = anchor["reviewer_count"] or 1
        attempts = [row for row in events if row["kind"] == "delivery_attempted"]
        matched = {
            (row["request_id"], row["attempt"]): set()
            for row in attempts
            if row["attempt"] is not None
        }
        for row in events:
            key = row["request_id"], row["attempt"]
            if key in matched and row["kind"] != "delivery_attempted":
                matched[key].add(row["kind"])
        successes = sum(
            bool(outcomes & {"delivery_submitted", "delivery_confirmed"})
            for outcomes in matched.values()
        )
        failures = sum(
            "delivery_pending" in outcomes
            and not outcomes & {"delivery_submitted", "delivery_confirmed"}
            for outcomes in matched.values()
        )
        runs.append(
            {
                "task_id": task_id,
                "run_id": anchor["run_id"],
                "runtime_runs": sorted({row["run_id"] for row in events}),
                "version": anchor["version"],
                "revision": anchor["revision"],
                "workspace": anchor["workspace"],
                "mode": anchor["mode"],
                "started": anchor["captured"],
                "complete": len({row["request_id"] for row in results}) >= expected,
                "first_result_seconds": min(result_delays)
                if result_delays and None not in result_delays
                else None,
                "delivery_seconds": max(submission_delays)
                if len({row["request_id"] for row in submitted}) >= expected
                and None not in submission_delays
                else None,
                "delivery_attempts": len(attempts),
                "delivery_retries": sum(
                    row["attempt"] is not None and row["attempt"] > 1
                    for row in attempts
                ),
                "delivery_failures": failures,
                "delivery_resolved": successes + failures,
                "calls": sum(row["calls"] for row in calls) if calls else None,
                "calls_with_tokens": len(usage),
                "input_tokens": sum(row["input_tokens"] for row in usage)
                if usage
                else None,
                "output_tokens": sum(row["output_tokens"] for row in usage)
                if usage
                else None,
            }
        )
    result_times = [
        run["first_result_seconds"]
        for run in runs
        if run["first_result_seconds"] is not None
    ]
    delivery_times = [
        run["delivery_seconds"] for run in runs if run["delivery_seconds"] is not None
    ]
    called = [run for run in runs if run["complete"] and run["calls"] is not None]
    recorded_calls = [run["calls"] for run in runs if run["calls"] is not None]
    fully_measured = [
        run
        for run in called
        if run["calls"] > 0 and run["calls_with_tokens"] == run["calls"]
    ]
    attempts = sum(run["delivery_attempts"] for run in runs)
    failures = sum(run["delivery_failures"] for run in runs)
    resolved = sum(run["delivery_resolved"] for run in runs)
    return {
        "sample_count": len(runs),
        "completed": sum(run["complete"] for run in runs),
        "first_result_samples": len(result_times),
        "delivery_samples": len(delivery_times),
        "median_first_result_seconds": median(result_times) if result_times else None,
        "median_delivery_seconds": median(delivery_times) if delivery_times else None,
        "slowest_first_result_seconds": max(result_times, default=None),
        "delivery_attempts": attempts,
        "delivery_retries": sum(run["delivery_retries"] for run in runs),
        "delivery_failures": failures,
        "delivery_unknown": attempts - resolved,
        "delivery_resolved": resolved,
        "delivery_failure_percent": 100 * failures / resolved if resolved else None,
        "completed_with_full_usage": len(fully_measured),
        "tokens_per_measured_review": (
            sum(run["input_tokens"] + run["output_tokens"] for run in fully_measured)
            / len(fully_measured)
            if fully_measured
            else None
        ),
        "calls_per_completed_review": sum(run["calls"] for run in called) / len(called)
        if called
        else None,
        "completed_with_calls": len(called),
        "observed_calls": sum(recorded_calls) if recorded_calls else None,
        "calls_with_tokens": sum(run["calls_with_tokens"] for run in runs),
        "reviews": sorted(runs, key=lambda run: run["started"], reverse=True)[:100],
    }


def observed_workspace(*, session=None, name=None):
    if not session and not name:
        return None
    from orcan.workspaces import iter_workspaces, load_config

    try:
        labels = {
            workspace["name"]
            for workspace in iter_workspaces(load_config())
            if (session and workspace["tmux_session"] == session)
            or (name and workspace["name"] == name)
        }
    except (OSError, ValueError, TypeError, RecursionError):
        return None
    if len(labels) == 1 and ID.fullmatch(label := next(iter(labels))):
        return label
    return None


def emit_review_event(event: ReviewEvent) -> None:
    """An unavailable optional observer must never change review execution or delivery."""
    state = os.environ.get("ORCAN_DIAGNOSTICS_STATE")
    if not state or os.environ.get("ORCAN_DIAGNOSTICS_ENABLED") != "1":
        return
    try:
        if os.environ.get("ORCAN_DIAGNOSTICS_INTERACTIVE_USAGE") == "1":
            from orcan.usage_export import export_review_event

            export_review_event(Path(state), event)
            return
        runtime = current_runtime()
        with connect(Path(state)) as db:
            remember_run(db, runtime)
            remember_event(db, runtime.id, event)
            retain(db, event.captured)
    except (
        OSError,
        sqlite3.Error,
        ValueError,
        StopIteration,
        IndexError,
        TypeError,
        RecursionError,
    ):
        # No raw DB error, prompt, or provider result is sent to diagnostics logs.
        return


def observation_kind(row):
    # Older writers called operator confirmation an observed request submit.
    if (
        row["kind"] == "request_submitted"
        and row["event_id"] == row["request_id"] + ":confirmed-submitted"
    ):
        return "request_confirmed"
    return row["kind"]


def activity_window(
    db, start, end, *, workspace=None, tab_id=None, invocation=None, window_id=None
):
    """Summarize observed messages and exact managed launches, independently."""
    rows = db.execute(
        "SELECT * FROM review_events WHERE captured >= ? AND captured < ? ORDER BY captured, event_id",
        (start, end),
    )
    points = []
    attempts = retries = 0
    for row in rows:
        kind = observation_kind(row)
        if workspace is not None and row["workspace"] != workspace:
            continue
        if tab_id is not None and row["tab_id"] != tab_id:
            continue
        if window_id is not None and row["window_id"] != window_id:
            continue
        if invocation is not None and row["event_id"] != invocation:
            continue
        if kind in {"request_attempted", "delivery_attempted"}:
            attempts += 1
            retries += int(row["attempt"] is not None and row["attempt"] > 1)
        elif kind in {"request_submitted", "delivery_submitted", "message_submitted"}:
            points.append(
                {
                    "captured": row["captured"],
                    "kind": "message",
                    "payload_bytes": row["payload_bytes"],
                    "workspace": row["workspace"],
                    "tab_id": row["tab_id"],
                    "pane_id": row["tab_id"],
                    "window_id": row["window_id"],
                    "window_label": row["window_label"],
                    "request_id": row["request_id"],
                }
            )
        elif kind == "model_called":
            usage = db.execute(
                "SELECT input_tokens, output_tokens, cached_input_tokens, cache_write_tokens "
                "FROM review_events WHERE event_id = ? AND run_id = ? AND request_id = ? AND kind = 'model_usage'",
                (row["event_id"] + ":usage", row["run_id"], row["request_id"]),
            ).fetchone()
            observed = usage if usage else row
            input_tokens, cached = (
                observed["input_tokens"],
                observed["cached_input_tokens"],
            )
            points.append(
                {
                    "captured": row["captured"],
                    "kind": "managed_invocation",
                    "workspace": row["workspace"],
                    "tab_id": row["tab_id"],
                    "pane_id": row["tab_id"],
                    "window_id": row["window_id"],
                    "window_label": row["window_label"],
                    "request_id": row["request_id"],
                    "invocation": row["event_id"],
                    "agent": row["agent"],
                    "input_tokens": input_tokens,
                    "output_tokens": observed["output_tokens"],
                    "cached_input_tokens": cached,
                    "cache_write_tokens": observed["cache_write_tokens"],
                    "new_input_tokens": input_tokens - cached
                    if input_tokens is not None
                    and cached is not None
                    and input_tokens >= cached
                    else None,
                }
            )
    messages = [point for point in points if point["kind"] == "message"]
    launches = [point for point in points if point["kind"] == "managed_invocation"]

    def measured_sum(source, key):
        measured = [point[key] for point in source if point[key] is not None]
        return sum(measured) if measured else None

    return {
        "submitted_messages": len(messages),
        "attempts": attempts,
        "observed_retries": retries,
        "payload_bytes": measured_sum(messages, "payload_bytes"),
        "messages_with_bytes": sum(
            point["payload_bytes"] is not None for point in messages
        ),
        "managed_invocations": len(launches),
        "invocations_with_usage": sum(
            point["input_tokens"] is not None and point["output_tokens"] is not None
            for point in launches
        ),
        "input_tokens": measured_sum(launches, "input_tokens"),
        "output_tokens": measured_sum(launches, "output_tokens"),
        "cached_input_tokens": measured_sum(launches, "cached_input_tokens"),
        "new_input_tokens": measured_sum(launches, "new_input_tokens"),
        "points": points[-1000:],
        "point_count": len(points),
    }
