"""On-demand projections of this instance's retained Diagnostics counters."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import stat
import time
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from orcan import diagnostics, interactive_usage

PERIODS = ("today", "yesterday", "7d", "30d")
GROUPS = ("workspace", "role", "session", "day")
FIELDS = ("input", "new_input", "cache_read", "cache_write", "output")
LIMIT = 500
CATEGORIES = {
    "codex": interactive_usage.CODEX_KEYS,
    "claude": frozenset(interactive_usage.CLAUDE_TYPES.values()),
}


def timezone(name=None):
    key = name or os.environ.get("TZ") or "UTC"
    if not re.fullmatch(r"[A-Za-z0-9_+/-]{1,64}", key):
        raise ValueError
    try:
        return ZoneInfo(key)
    except (ZoneInfoNotFoundError, OSError) as exc:
        raise ValueError from exc


class BusyStore(Exception):
    """The database may have uncheckpointed changes."""


def fingerprint(directory, path):
    # A mode=ro WAL reader can update shared memory or recreate sidecars.
    # Only open a quiescent main file, and reject concurrent checkpoints.
    for suffix in ("-wal", "-shm", "-journal"):
        try:
            Path(f"{path}{suffix}").lstat()
        except FileNotFoundError:
            continue
        raise BusyStore
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError
    parent = directory.lstat()
    if not stat.S_ISDIR(parent.st_mode):
        raise ValueError
    if any(entry.st_uid != os.getuid() or entry.st_mode & 0o077 for entry in (info, parent)):
        raise ValueError
    return (
        info.st_dev,
        info.st_ino,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
        parent.st_ctime_ns,
    )


@contextmanager
def reader(directory):
    if not directory.is_absolute() or directory.resolve() != directory:
        raise ValueError
    path = directory / "observations.sqlite"
    before = fingerprint(directory, path)
    uri = path.as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True, timeout=0.1)) as db:
        db.row_factory = sqlite3.Row
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 65536)
        deadline = time.monotonic() + 2
        db.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
        db.executescript(
            "PRAGMA query_only=ON; PRAGMA trusted_schema=OFF; PRAGMA temp_store=MEMORY; BEGIN;"
        )
        if db.execute("PRAGMA user_version").fetchone()[0] != diagnostics.SCHEMA_VERSION:
            raise ValueError
        yield db
        if before != fingerprint(directory, path):
            raise BusyStore


def rows(db, sql, bounds):
    for i, row in enumerate(db.execute(sql + " LIMIT ?", (*bounds, diagnostics.MAX_EVENTS + 1))):
        if i >= diagnostics.MAX_EVENTS:
            raise ValueError
        yield row


def label(value):
    return value if isinstance(value, str) and diagnostics.ID.fullmatch(value) else None


def collect(db, start, end, zone, group):
    buckets = {}
    registered, observed = {}, set()
    bounds = (start, end)

    def bucket(row, source, session=None):
        agent = row["agent"] if row["agent"] in interactive_usage.VERSIONS else None
        workspace = label(row["workspace"]) if group in ("workspace", "role") else None
        role = label(row["role_at_launch"]) if group == "role" and source == "interactive" else None
        day = (
            datetime.fromtimestamp(row["captured"], zone).date().isoformat()
            if group == "day"
            else None
        )
        key = (source, agent, workspace, role, day, session)
        if key not in buckets:
            buckets[key] = {
                "source": source,
                "agent": agent,
                "workspace": workspace,
                "role": role,
                "day": day,
                "session": session,
                "counts": {},
                "totals": {},
                "calls": 0,
                "rounds": set(),
                "missing": 0,
            }
        return buckets[key]

    def count(b, field, value):
        if value is None:
            return
        if type(value) is not int or value < 0:
            raise ValueError
        b["totals"][field] = b["totals"].get(field, 0) + value
        b["counts"][field] = b["counts"].get(field, 0) + 1

    for row in rows(
        db,
        """SELECT id, captured, agent, workspace, role_at_launch FROM usage_launches
            WHERE captured >= ? AND captured < ?""",
        bounds,
    ):
        registered[row["id"]] = row
    for row in rows(
        db,
        """SELECT o.captured, o.launch_id, o.category, o.tokens, o.session_id,
            l.agent, l.workspace, l.role_at_launch FROM usage_observations o
            JOIN usage_launches l ON l.id=o.launch_id WHERE o.captured >= ? AND o.captured < ?""",
        bounds,
    ):
        session = None
        if group == "session" and re.fullmatch("[a-f0-9]{32}", row["session_id"]):
            session = row["session_id"]
        b = bucket(row, "interactive", session)
        if row["category"] not in CATEGORIES.get(b["agent"], ()):
            raise ValueError
        count(b, row["category"], row["tokens"])
        observed.add(row["launch_id"])
    for identifier in registered.keys() - observed:
        bucket(registered[identifier], "interactive")["missing"] += 1

    # As in activity_window, match exact invocation, run and request. The
    # result can arrive after the end of the launch's reporting period.
    for row in rows(
        db,
        """SELECT c.captured,c.workspace,c.agent,c.kind,c.request_id,
         CASE WHEN u.event_id IS NULL THEN c.input_tokens ELSE u.input_tokens END AS input,
         CASE WHEN u.event_id IS NULL THEN c.output_tokens ELSE u.output_tokens END AS output,
         CASE WHEN u.event_id IS NULL THEN c.cached_input_tokens ELSE u.cached_input_tokens END AS cache_read,
         CASE WHEN u.event_id IS NULL THEN c.cache_write_tokens ELSE u.cache_write_tokens END AS cache_write
         FROM review_events c LEFT JOIN review_events u ON u.event_id=c.event_id||':usage'
           AND u.run_id=c.run_id AND u.request_id=c.request_id AND u.kind='model_usage' AND u.mode='managed'
         WHERE c.captured >= ? AND c.captured < ? AND c.mode='managed'
           AND c.kind IN ('model_called','review_started')""",
        bounds,
    ):
        b = bucket(row, "managed")
        if row["kind"] == "review_started":
            b["rounds"].add(row["request_id"])
            continue
        b["calls"] += 1
        for field in ("input", "output", "cache_read", "cache_write"):
            count(b, field, row[field])
        if (
            row["input"] is not None
            and row["cache_read"] is not None
            and row["cache_read"] > row["input"]
        ):
            raise ValueError

    result = []
    for b in buckets.values():
        managed = b["source"] == "managed"
        calls, counts, totals = b.pop("calls"), b.pop("counts"), b.pop("totals")
        ratio = None
        if managed and totals.get("input") and counts["input"] == counts.get("cache_read") == calls:
            ratio = totals["cache_read"] / totals["input"]
        rounds, missing = b.pop("rounds"), b.pop("missing")
        b.update({field: totals.get(field) for field in FIELDS})
        b.update(
            cache_hit_ratio=ratio,
            measured_counts=counts,
            invocations=calls if managed else None,
            round_starts=len(rounds) if managed else None,
            unobserved_launches=missing if not managed else None,
        )
        result.append(b)
    result.sort(
        key=lambda r: (
            r["day"] or "",
            r["source"] != "managed",
            -(r["input"] or r["new_input"] or 0),
            r["agent"] or "",
            r["workspace"] or "",
            r["role"] or "",
            r["session"] or "",
        )
    )
    return result, len(registered), len(observed)


def snapshot(period="today", group="workspace", zone=None, now=None):
    zone = zone or timezone("UTC")
    now = time.time() if now is None else now
    today = datetime.fromtimestamp(now, zone).replace(hour=0, minute=0, second=0, microsecond=0)
    start = today - timedelta(days={"today": 0, "yesterday": 1, "7d": 6, "30d": 29}[period])
    end = today.timestamp() if period == "yesterday" else now
    enabled = os.environ.get("ORCAN_DIAGNOSTICS_ENABLED") == "1"
    interactive = enabled and os.environ.get("ORCAN_DIAGNOSTICS_INTERACTIVE_USAGE") == "1"
    warnings = []
    report = {
        "period": period,
        "timezone": zone.key,
        "start": start.timestamp(),
        "end": end,
        "group_by": group,
        "diagnostics_enabled": enabled,
        "interactive_enabled": interactive,
        "items": [],
        "warnings": warnings,
        "status": "disabled",
        "adapters": interactive_usage.VERSIONS,
    }
    if not enabled:
        warnings.append("Diagnostics disabled")
        return report
    if not interactive:
        warnings.append("Interactive collection off now")
    try:
        with reader(Path(os.environ.get("ORCAN_DIAGNOSTICS_STATE", ""))) as db:
            items, registered, observed = collect(db, start.timestamp(), end, zone, group)
    except BusyStore:
        report["status"] = "unavailable"
        warnings.append("Diagnostics busy or journal present. Retry after writes finish.")
        return report
    except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError, RuntimeError):
        report["status"] = "unavailable"
        warnings.append("Diagnostics missing, busy, unsafe or unsupported")
        return report
    if not items:
        warnings.append("No observations or starts in this period")
    if len(items) > LIMIT:
        warnings.append(f"Showing {LIMIT} of {len(items)} groups")
    if now - start.timestamp() > diagnostics.RETENTION_SECONDS:
        warnings.append("Period exceeds 14-day retention")
    warnings.extend(
        [
            "Retained only. Outages and row limits can leave gaps.",
            "Unsupported clients or unflushed exports can be missing.",
        ]
    )
    report.update(
        items=items[:LIMIT],
        registered_launches=registered,
        launches_with_usage=observed,
        status="ok",
    )
    return report


def lines(data):
    group = data["group_by"]
    yield f"Usage   {data['period']}   {group}   {data['timezone']}"
    yield from data["warnings"]
    if data["status"] != "ok":
        return
    yield "Adapters: " + ", ".join(data["adapters"].values())
    yield f"Interactive: {data['registered_launches']} registered, {data['launches_with_usage']} observed in period"
    yield "? unavailable   * partial calls   cache reads included in In"
    yield "Claude interactive: New excludes cache reads and writes"
    yield "Interactive categories may have different coverage."
    for r in data["items"]:
        name = {
            "workspace": r["workspace"],
            "role": f"{r['workspace'] or '?'}/{r['role'] or '?'}",
            "session": r["session"],
            "day": r["day"],
        }[group] or "?"
        yield f"{r['source']} {r['agent'] or '?'}  {name}"

        def fmt(field, r=r):
            if r[field] is None:
                return "?"
            partial = r["invocations"] and r["measured_counts"][field] < r["invocations"]
            return str(r[field]) + ("*" if partial else "")

        first = (
            "New " + fmt("new_input")
            if r["source"] == "interactive" and r["agent"] == "claude"
            else "In " + fmt("input")
        )
        yield f"  {first}  Read {fmt('cache_read')}  Write {fmt('cache_write')}  Out {fmt('output')}"
        if r["source"] == "managed":
            ratio = r["cache_hit_ratio"]
            hit = "?" if ratio is None else f"{ratio:.1%}"
            yield f"  Calls {r['invocations']}  Round starts {r['round_starts']}  Hit {hit}"
        elif r["unobserved_launches"]:
            yield f"  Launches without observations: {r['unobserved_launches']}"


def report(args):
    try:
        zone = timezone(args.timezone)
    except ValueError:
        raise SystemExit("Use an IANA timezone such as UTC or Europe/Warsaw") from None
    data = snapshot(args.period or "today", args.group_by or "workspace", zone)
    print(json.dumps(data) if args.json else "\n".join(lines(data)))
    return 0
