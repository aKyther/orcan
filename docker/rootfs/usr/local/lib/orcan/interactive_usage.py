"""Allowlisted projection of the two verified terminal clients' OTLP JSON."""

from __future__ import annotations

import re
from dataclasses import dataclass

VERSIONS = {"claude": "2.1.347 (Claude Code)", "codex": "codex-cli 0.177.4"}
SESSION = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
MODEL = re.compile(r"[a-zA-Z0-9][-a-zA-Z0-9._:]{0,95}")
TRACE = re.compile(r"[0-9a-f]{32}")
SPAN = re.compile(r"[0-9a-f]{16}")
CLAUDE_TYPES = {
    "input": "new_input",
    "output": "output",
    "cacheRead": "cache_read",
    "cacheCreation": "cache_write",
}
CODEX_KEYS = {
    "input": "gen_ai.usage.input_tokens",
    "output": "gen_ai.usage.output_tokens",
    "cache_read": "gen_ai.usage.cache_read.input_tokens",
    "cache_write": "gen_ai.usage.cache_write.input_tokens",
}


@dataclass(frozen=True)
class Counter:
    session: str
    model: str
    category: str
    started: int
    ended: int
    value: int
    dimensions: tuple[str, ...] = ()


@dataclass(frozen=True)
class Completion:
    trace: str
    span: str
    ended: int
    tokens: dict[str, int]


def children(node, key):
    value = node.get(key) if isinstance(node, dict) else None
    return (
        (row for row in value if isinstance(row, dict))
        if isinstance(value, list)
        else ()
    )


def attributes(node, keys, *, numbers=False):
    result = {}
    for row in children(node, "attributes"):
        key, value = row.get("key"), row.get("value")
        if isinstance(key, str) and key in keys and isinstance(value, dict):
            if numbers and "intValue" in value:
                result[key] = integer(value["intValue"])
            elif numbers and "doubleValue" in value:
                result[key] = value["doubleValue"]
            else:
                result[key] = value.get("stringValue", value.get("intValue"))
    return result


def integer(value, *, maximum=2**63 - 1):
    if (
        isinstance(value, str)
        and value.isascii()
        and value.isdecimal()
        and len(value) <= 19
    ):
        value = int(value)
    if type(value) is float and 0 <= value <= 2**53 and value.is_integer():
        value = int(value)
    return value if type(value) is int and 0 <= value <= maximum else None


def matching(value, pattern):
    return value if isinstance(value, str) and pattern.fullmatch(value) else None


def claude_counters(payload):
    for resource in children(payload, "resourceMetrics"):
        for scope in children(resource, "scopeMetrics"):
            for metric in children(scope, "metrics"):
                if (
                    metric.get("name") != "claude_code.token.usage"
                    or metric.get("unit") != "tokens"
                ):
                    continue
                total = metric.get("sum")
                if (
                    not isinstance(total, dict)
                    or total.get("aggregationTemporality")
                    not in (2, "AGGREGATION_TEMPORALITY_CUMULATIVE")
                    or total.get("isMonotonic") is not True
                ):
                    continue
                for point in children(total, "dataPoints"):
                    tags = attributes(
                        point,
                        {
                            "session.id",
                            "model",
                            "type",
                            "query_source",
                            "service_tier",
                            "speed",
                        },
                    )
                    session = matching(tags.get("session.id"), SESSION)
                    model = matching(tags.get("model"), MODEL)
                    kind = tags.get("type")
                    category = CLAUDE_TYPES.get(kind) if isinstance(kind, str) else None
                    started = integer(point.get("startTimeUnixNano"))
                    ended = integer(point.get("timeUnixNano"))
                    value = integer(
                        point.get("asInt", point.get("asDouble")), maximum=10**12
                    )
                    if (
                        session
                        and model
                        and category
                        and started
                        and ended
                        and 0 < started < ended
                        and value is not None
                    ):
                        dimensions = tuple(
                            matching(tags.get(key), MODEL) or ""
                            for key in ("query_source", "service_tier", "speed")
                        )
                        yield Counter(
                            session, model, category, started, ended, value, dimensions
                        )


def codex_spans(payload):
    """Project completion spans and their session-bearing turn anchors."""
    for resource in children(payload, "resourceSpans"):
        for scope in children(resource, "scopeSpans"):
            for span in children(scope, "spans"):
                trace = matching(span.get("traceId"), TRACE)
                if trace is None:
                    continue
                if span.get("name") == "run_turn":
                    tags = attributes(span, {"conversation.id"})
                    session = matching(tags.get("conversation.id"), SESSION)
                    if session:
                        yield trace, session
                elif span.get("name") == "handle_responses":
                    span_id = matching(span.get("spanId"), SPAN)
                    ended = integer(span.get("endTimeUnixNano"))
                    tags = attributes(span, CODEX_KEYS.values())
                    tokens = {}
                    for category, key in CODEX_KEYS.items():
                        value = integer(tags.get(key), maximum=10**12)
                        if value is not None:
                            tokens[category] = value
                    if span_id and ended and {"input", "output"} <= tokens.keys():
                        yield trace, Completion(trace, span_id, ended, tokens)


def store_observations(db, launch, observations, now):
    """Update counters and observations in one SQLite write transaction."""
    import hmac

    db.execute("INSERT OR IGNORE INTO usage_identity VALUES (1, randomblob(32))")
    salt = db.execute("SELECT salt FROM usage_identity WHERE singleton = 1").fetchone()[
        0
    ]

    def opaque(*parts):
        return hmac.digest(salt, repr(parts).encode(), "sha256").hex()[:32]

    for session, value in observations:
        session_id = opaque(launch.agent, session)
        if isinstance(value, Counter):
            series = opaque(
                launch.id,
                session_id,
                value.model,
                value.category,
                value.started,
                value.dimensions,
            )
            previous = db.execute(
                "SELECT ended, value FROM usage_watermarks WHERE id = ?", (series,)
            ).fetchone()
            if previous and value.ended <= previous["ended"]:
                continue
            if previous is None:
                # The launch starts a new process. A series that predates it
                # has no safe baseline for newly observed usage.
                if value.started < launch.started_ns:
                    continue
                count = value.value
            else:
                if value.value < previous["value"]:
                    continue
                count = value.value - previous["value"]
            if (
                previous is None
                and db.execute(
                    "SELECT count(*) FROM usage_watermarks WHERE launch_id = ?",
                    (launch.id,),
                ).fetchone()[0]
                >= 512
            ):
                continue
            if (
                previous is None
                and db.execute("SELECT count(*) FROM usage_watermarks").fetchone()[0]
                >= 50_000
            ):
                continue
            db.execute(
                "INSERT INTO usage_watermarks VALUES (?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET ended=excluded.ended, value=excluded.value",
                (series, launch.id, value.ended, value.value),
            )
            if count or previous is None:
                db.execute(
                    "INSERT OR IGNORE INTO usage_observations VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        opaque(series, value.ended),
                        launch.id,
                        now,
                        session_id,
                        value.model,
                        value.category,
                        count,
                    ),
                )
        elif value.ended >= launch.started_ns:
            db.executemany(
                "INSERT OR IGNORE INTO usage_observations VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    (
                        opaque("codex", value.trace, value.span, category),
                        launch.id,
                        now,
                        session_id,
                        None,
                        category,
                        count,
                    )
                    for category, count in value.tokens.items()
                ),
            )


GROUPINGS = {
    "workspace_role": ("workspace", "role_at_launch"),
    "window": ("window_id",),
    "pane": ("pane_id",),
    "session": ("session_id",),
}


def usage_window(
    db,
    start,
    end,
    *,
    workspace=None,
    tab_id=None,
    session_id=None,
    window_id=None,
    group_by="workspace_role",
):
    if group_by not in GROUPINGS:
        raise ValueError("Unknown interactive usage grouping")
    labels = {
        "workspace": workspace,
        "tab_id": tab_id,
        "session_id": session_id,
        "window_id": window_id,
    }
    filters = {name: value for name, value in labels.items() if value is not None}
    where = "".join(f" AND {name} = :{name}" for name in filters)
    params = {"start": start, "end": end, **filters}
    observed = [
        dict(row)
        for row in db.execute(
            "SELECT launch.id, launch.agent, launch.workspace, launch.tab_id, launch.tab_id AS pane_id, "
            "launch.server_id, launch.window_id, launch.window_label, launch.window_index, launch.role_at_launch, "
            "observation.session_id, observation.model, category, sum(tokens) AS tokens, "
            "max(observation.captured) AS last_observed FROM usage_observations AS observation "
            "JOIN usage_launches AS launch ON launch.id = observation.launch_id "
            "WHERE observation.captured >= :start AND observation.captured < :end"
            + where
            + " GROUP BY launch.id, observation.session_id, observation.model, category "
            "ORDER BY last_observed DESC, launch.id, observation.session_id, observation.model, category",
            params,
        )
    ]
    launch_filters = {
        key: value for key, value in filters.items() if key != "session_id"
    }
    registered = (
        db.execute(
            "SELECT count(*) FROM usage_launches WHERE captured >= :start AND captured < :end"
            + "".join(f" AND {key} = :{key}" for key in launch_filters),
            params,
        ).fetchone()[0]
        if session_id is None
        else None
    )
    keys = (*GROUPINGS[group_by], "agent", "category")
    totals = {}
    for row in observed:
        values = {key: row[key] for key in keys}
        group = totals.setdefault(
            tuple(values.values()),
            {
                **values,
                "tokens": 0,
                **(
                    {
                        "window_label": row["window_label"],
                        "window_index": row["window_index"],
                    }
                    if group_by == "window"
                    else {}
                ),
            },
        )
        group["tokens"] += row["tokens"]
    return {
        "registered_launches_in_window": registered,
        "launches_with_usage": len({row["id"] for row in observed}),
        "observations": observed[:1000],
        "observation_series": len(observed),
        "group_by": group_by,
        "groups": list(totals.values())[:1000],
        "group_count": len(totals),
    }
