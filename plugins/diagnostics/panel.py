"""Loopback-facing read-only dashboard and independent sampler."""

import contextlib
import fcntl
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

sys.path.append("/usr/local/lib")
import usage_ingest
from orcan import diagnostics, interactive_usage, workspaces

ROOT = Path(__file__).parent
STATE = Path(os.environ.get("ORCAN_DIAGNOSTICS_STATE", "/var/lib/orcan-diagnostics"))
INTERACTIVE_USAGE = os.environ.get("ORCAN_DIAGNOSTICS_INTERACTIVE_USAGE") == "1"
INTERVAL = int(os.environ.get("ORCAN_DIAGNOSTICS_SAMPLE_INTERVAL", "30"))
if not 5 <= INTERVAL <= 3600:
    raise ValueError("Diagnostics sampling interval must be between 5 and 3600 seconds")


def inventory():
    try:
        workspaces_count = sum(
            1 for _ in workspaces.iter_workspaces(workspaces.load_config())
        )
    except (OSError, ValueError):
        workspaces_count = None
    values = {
        "configured_workspaces": workspaces_count,
        **dict.fromkeys(("sessions", "windows", "panes", "agent_panes")),
    }
    try:
        result = subprocess.run(
            [
                "tmux",
                "list-panes",
                "-a",
                "-F",
                "#{session_id}\t#{window_id}\t#{pane_id}\t#{pane_dead}\t#{pane_current_command}",
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=3,
        )
        if result.returncode and not any(
            error in result.stderr
            for error in (
                "no server running",
                "No such file or directory",
                "no sessions",
            )
        ):
            return values
        if len(result.stdout) > 262_144:
            return values
        sessions, windows, panes, agents = set(), set(), set(), set()
        for line in result.stdout.splitlines():
            session, window, pane, dead, command = line.split("\t")
            sessions.add(session)
            windows.add(window)
            panes.add(pane)
            if dead == "0" and command in {
                "claude",
                "codex",
                "cursor-agent",
                "gemini",
                "copilot",
            }:
                agents.add(pane)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return values
    return values | dict(
        zip(
            ("sessions", "windows", "panes", "agent_panes"),
            map(len, (sessions, windows, panes, agents)),
            strict=True,
        )
    )


def read_instance_counters():
    cgroup = None
    if os.environ.get("ORCAN_DIAGNOSTICS_PRIVATE_CGROUP") == "1":
        try:
            if "0::/" in Path("/proc/self/cgroup").read_text().splitlines():
                cgroup = Path("/sys/fs/cgroup")
        except OSError:
            pass
    counters = diagnostics.read_counters(cgroup, Path("/proc/net/dev"))
    if counters.traffic is None:
        return counters
    try:
        traffic = {
            f"{name}:{(Path('/sys/class/net') / name / 'ifindex').read_text().strip()}": count
            for name, count in counters.traffic.items()
        }
    except OSError:
        traffic = None
    return replace(counters, traffic=traffic)


def collect(stop, health):
    before = previous = None
    while not stop.is_set():
        started = time.monotonic()
        try:
            current = read_instance_counters()
            observed = time.time()
            sample = diagnostics.resource_sample(
                observed,
                None if previous is None else started - previous,
                before,
                current,
                max_elapsed=3 * INTERVAL,
            )
            runtime = diagnostics.current_runtime()
            observation = replace(sample, **inventory())
            with diagnostics.connect(STATE) as db:
                diagnostics.remember_run(db, runtime)
                diagnostics.remember_sample(db, runtime.id, observation)
                diagnostics.retain(db, observed)
            health["ready"] = True
            health["sample_at"] = observed
            health["last_success"] = time.monotonic()
            previous, before = started, current
        except (
            OSError,
            sqlite3.Error,
            ValueError,
            StopIteration,
            IndexError,
            RuntimeError,
        ):
            health["ready"] = False
            previous = before = None
        stop.wait(max(0, INTERVAL - (time.monotonic() - started)))


@contextlib.asynccontextmanager
async def lifespan(app):
    with diagnostics.connect(STATE):
        pass
    lease = os.open(
        STATE / "sampler.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600
    )
    with os.fdopen(lease, "r+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        health = {"ready": False, "sample_at": None, "last_success": None}
        app.state.health = health
        finished = threading.Event()
        sampler = threading.Thread(target=collect, args=(finished, health), daemon=True)
        app.state.sampler = sampler
        sampler.start()
        try:
            with contextlib.ExitStack() as stack:
                app.state.usage_sink = None
                if INTERACTIVE_USAGE:
                    try:
                        app.state.usage_sink = stack.enter_context(
                            usage_ingest.serve(STATE)
                        )
                    except OSError:
                        pass
                yield
        finally:
            finished.set()
            sampler.join(timeout=8)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
app.mount(
    "/assets", StaticFiles(directory=ROOT / "assets", check_dir=False), name="assets"
)


@app.get("/")
def index():
    return FileResponse(
        ROOT / "static/index.html",
        headers={
            "Content-Security-Policy": "default-src 'self'; object-src 'none'; frame-ancestors 'none'",
            "Cache-Control": "no-store",
        },
    )


def sampler_status():
    state = app.state.health.copy()
    last_success = state.pop("last_success")
    state["ready"] = bool(
        state["ready"]
        and app.state.sampler.is_alive()
        and last_success is not None
        and time.monotonic() - last_success <= 3 * INTERVAL
    )
    return state | {"interval_seconds": INTERVAL}


@app.get("/health")
def health():
    status = sampler_status()
    if not status["ready"]:
        raise HTTPException(503, "Sampler unavailable")
    return status


@app.get("/v1/snapshot")
def snapshot():
    try:
        with diagnostics.connect(STATE, readonly=True) as db:
            report = diagnostics.recent(db)
    except (OSError, sqlite3.Error, ValueError):
        raise HTTPException(503, "Diagnostics history unavailable") from None
    return report | {"sampler": sampler_status()}


@app.get("/v1/compare")
def compare(
    before_start: float = Query(ge=0),
    before_end: float = Query(ge=0),
    after_start: float = Query(ge=0),
    after_end: float = Query(ge=0),
    workspace: str | None = Query(default=None, max_length=96),
    mode: str | None = Query(default=None, pattern="^(managed|tracked)$"),
    reviewers: int | None = Query(default=None, ge=1, le=8),
    min_patch: int | None = Query(default=None, ge=0),
    max_patch: int | None = Query(default=None, ge=0),
    model: str | None = Query(default=None, max_length=96),
):
    if not before_start < before_end <= after_start < after_end:
        raise HTTPException(400, "Choose two non-overlapping windows in order")
    if min_patch is not None and max_patch is not None and min_patch > max_patch:
        raise HTTPException(400, "Minimum patch size must not exceed the maximum")
    filters = {
        "workspace": workspace,
        "mode": mode,
        "reviewers": reviewers,
        "min_patch": min_patch,
        "max_patch": max_patch,
        "model": model,
    }
    try:
        with diagnostics.connect(STATE, readonly=True) as db:
            return {
                "filters": filters,
                "before": diagnostics.compare_window(
                    db, before_start, before_end, **filters
                ),
                "after": diagnostics.compare_window(
                    db, after_start, after_end, **filters
                ),
            }
    except (OSError, sqlite3.Error, ValueError):
        raise HTTPException(503, "Diagnostics history unavailable") from None


@app.get("/v1/activity")
def activity(
    start: float = Query(ge=0),
    end: float = Query(ge=0),
    workspace: str | None = Query(default=None, max_length=96),
    tab_id: str | None = Query(default=None, max_length=96),
    invocation: str | None = Query(default=None, max_length=96),
    session_id: str | None = Query(default=None, max_length=96),
    window_id: str | None = Query(default=None, max_length=96),
    group_by: Literal["workspace_role", "window", "pane", "session"] = "workspace_role",
):
    if not start < end:
        raise HTTPException(400, "Choose an activity window in order")
    try:
        with diagnostics.connect(STATE, readonly=True) as db:
            report = diagnostics.activity_window(
                db,
                start,
                end,
                workspace=workspace,
                tab_id=tab_id,
                invocation=invocation,
                window_id=window_id,
            )
            report["interactive_usage"] = {
                "enabled": INTERACTIVE_USAGE,
                "ready": getattr(app.state, "usage_sink", None) is not None
                and usage_ingest.collector_ready(),
                **(
                    interactive_usage.usage_window(
                        db,
                        start,
                        end,
                        workspace=workspace,
                        tab_id=tab_id,
                        session_id=session_id,
                        window_id=window_id,
                        group_by=group_by,
                    )
                    if invocation is None
                    else {}
                ),
            }
            return report
    except (OSError, sqlite3.Error, ValueError):
        raise HTTPException(503, "Diagnostics history unavailable") from None


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "snapshot":
        with diagnostics.connect(STATE, readonly=True) as db:
            print(json.dumps(diagnostics.recent(db)))
    else:
        uvicorn.run(app, host="0.0.0.0", port=8766, access_log=False)
