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

SCHEMA_VERSION = 1
RETENTION_SECONDS = 14 * 86400
MAX_SAMPLES = 21_600
MAX_EVENTS = 25_000
MAX_RUNS = 2_000
EVENTS = {
    "review_started",
    "request_submitted",
    "result_saved",
    "delivery_attempted",
    "delivery_submitted",
    "delivery_pending",
    "delivery_ambiguous",
    "review_failed",
}
MODES = {"tracked", "managed"}
ID = re.compile(r"[a-zA-Z0-9._:-]{1,96}")
SHA = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
SCHEMA = """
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
    cost_usd REAL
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
        with db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0 and not readonly:
                db.execute("PRAGMA journal_mode=WAL")
                db.executescript(SCHEMA + f"PRAGMA user_version={SCHEMA_VERSION};")
            elif version != SCHEMA_VERSION:
                raise ValueError("Unsupported diagnostics database schema")
            if readonly:
                db.execute("BEGIN")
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
        if tuple(stored) != values:
            raise ValueError(
                "Runtime ID was already recorded with different provenance"
            )


def remember_sample(db, run_id: str, sample: Sample):
    values = tuple(nonnegative(value) for value in vars(sample).values())
    db.execute(
        "INSERT INTO samples VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
        (required_id(run_id), *values),
    )


def remember_event(db, run_id: str, event: ReviewEvent):
    if event.mode not in MODES or event.kind not in EVENTS:
        raise ValueError("Unknown diagnostics review event")
    values = (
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
    )
    inserted = db.execute(
        "INSERT INTO review_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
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


def resource_sample(now, elapsed, before: Counters | None, current: Counters) -> Sample:
    cpu = rx = tx = None
    if before is not None and elapsed is not None and 0 < elapsed <= 180:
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
    result["schema"] = SCHEMA_VERSION
    return result
