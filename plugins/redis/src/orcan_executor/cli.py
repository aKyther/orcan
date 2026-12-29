import argparse
import fcntl
import json
import os
import subprocess
import sys
from pathlib import Path

from . import engine, events, profiles, store
from .metrics import model_result, wire
from .settings import artifact_directory, effective, execution_lane, queue_name, state_dir


def emit(value):
    print(wire(model_result(value) if isinstance(value, dict) else value), flush=True)


def queue_timeout_exit_code(value: dict) -> int:
    return int(
        value.get("status") == "timed_out" and (value.get("summary") or {}).get("phase") == "queue"
    )


def enqueue(job_id: str):
    from .tasks import verify

    job = store.get(job_id)
    definition = profiles.for_job(job)
    lane = job.get("lane") or execution_lane(definition.get("lane", "default"))
    from .readiness import lanes

    try:
        lane_ready = lanes()[lane]["ready"]
    except Exception:
        store.publication(job_id, "readiness_unavailable")
        store.communication("enqueue_failures")
        raise RuntimeError("Queue readiness unavailable; inspect diagnostics") from None
    if not lane_ready:
        store.publication(job_id, "lane_unavailable")
        store.communication("enqueue_failures")
        raise ValueError(
            f"Worker for lane {lane} is unavailable; enable the lane and recover this local job"
        )
    queue = queue_name() + (":" + lane if lane != "default" else "")
    try:
        verify.apply_async(args=[job_id], task_id=job_id, queue=queue)
    except Exception:
        store.publication(job_id, "uncertain")
        store.communication("enqueue_failures")
        raise RuntimeError(
            "Queue publication failed; acceptance is uncertain; inspect diagnostics before recovery"
        ) from None
    store.publication(job_id, "published")
    store.communication("enqueue_published")


def parser():
    root = argparse.ArgumentParser(
        description="Local commit verification with compact, event-driven results"
    )
    commands = root.add_subparsers(dest="command", required=True)
    submit = commands.add_parser("submit", help="Pin a committed revision and enqueue verification")
    submit.add_argument("--repo", type=Path, required=True)
    submit.add_argument("--sha", default="HEAD")
    destination = submit.add_mutually_exclusive_group()
    destination.add_argument(
        "--notify-codex-thread",
        help="Explicit local Codex session UUID to receive the compact result",
    )
    destination.add_argument(
        "--notify-tmux",
        action="store_true",
        help="Experimental: return via this registered tmux agent instance; reject before submission if unavailable",
    )
    submit.add_argument(
        "--directory",
        action="store_true",
        help="Snapshot explicitly included files without modifying project Git metadata",
    )
    submit.add_argument(
        "--include",
        action="append",
        default=[],
        help="Project-relative regular file to include in a directory snapshot",
    )
    selection = submit.add_mutually_exclusive_group()
    selection.add_argument(
        "--reuse",
        action="store_true",
        help="Join identical work; reuse a success only when the reviewed profile permits it",
    )
    selection.add_argument(
        "--force",
        action="store_true",
        help="Run fresh, bypassing both joining and completed verification reuse",
    )
    selection.add_argument(
        "--replace-pending",
        metavar="GROUP",
        help="Replace only matching owned pending checks at ancestor commits; never running work",
    )
    submit.add_argument("--task", default="")
    submit.add_argument("--profile", default="selected")
    submit.add_argument("--test", action="append", default=[])
    submit.add_argument(
        "--timeout", type=int, default=None, help="Whole verification deadline in seconds"
    )
    agent = commands.add_parser(
        "agent", help="Register and exec one agent as the owner of its tmux pane"
    )
    agent.add_argument("arguments", nargs=argparse.REMAINDER)
    origins = commands.add_parser(
        "origins", help="Inspect bounded per-submission provenance, including joined jobs"
    )
    origins.add_argument("job_id")
    init = commands.add_parser(
        "init", help="Create Orcan-managed project procedures outside the source tree"
    )
    init.add_argument("--repo", type=Path, default=Path.cwd())
    init.add_argument("--kind", choices=["python", "java", "scala", "custom"], required=True)
    listing = commands.add_parser(
        "profiles", help="List Orcan-managed procedures or legacy committed project profiles"
    )
    listing.add_argument("--repo", type=Path, default=Path.cwd())
    listing.add_argument("--sha", default="HEAD")
    stats = commands.add_parser(
        "stats",
        help="Bounded measurements, payload bytes and delivery states; token counts are estimates",
    )
    stats.add_argument("--hours", type=int, default=720, help="History window: 1..720 hours")
    history = commands.add_parser(
        "history", help="Compact job history without logs; up to 100 entries"
    )
    history.add_argument("--hours", type=int, default=3)
    storage = commands.add_parser(
        "storage", help="Storage report, read-only runtime plan and guarded TTL cleanup"
    )
    storage.add_argument(
        "action",
        nargs="?",
        choices=["report", "audit", "plan", "clean"],
        default="report",
        help="plan estimates workspace runtime savings without Redis or deletion",
    )
    storage.add_argument("--category", help="Limit audit to one category")
    storage.add_argument(
        "--apply", action="store_true", help="Apply expired-job cleanup; default is preview"
    )
    storage.add_argument(
        "--archived-reports",
        action="store_true",
        help="Remove untracked declared JUnit files only when identical archived evidence exists",
    )
    commands.add_parser("maintenance", help="Local TTL cleanup and outbox recovery service")
    notify = commands.add_parser(
        "notify", help="Attach an explicit agent session to an existing job"
    )
    notify.add_argument("job_id")
    target = notify.add_mutually_exclusive_group(required=True)
    target.add_argument("--codex-thread")
    deliveries = commands.add_parser(
        "deliveries", help="Bounded notification states; queued does not mean consumed"
    )
    deliveries.add_argument("--job")
    commands.add_parser(
        "notification-controller",
        help="Event-driven result delivery service; separate process only",
    )
    cancel = commands.add_parser(
        "cancel", help="Cancel queued obsolete work; running processes are preserved"
    )
    cancel.add_argument("job_id")
    ack = commands.add_parser("ack", help="Record that a completed result was consumed")
    ack.add_argument("job_id")
    receipt = ack.add_mutually_exclusive_group()
    receipt.add_argument(
        "--tmux-instance", help="Confirm consumption by a registered tmux instance"
    )
    receipt.add_argument("--codex-thread", help="Confirm consumption by a registered Codex session")
    logs = commands.add_parser("logs", help="Read a bounded log chunk; never dump build output")
    artifacts = commands.add_parser(
        "artifacts", help="List a bounded page of full report/XML artifact names"
    )
    artifacts.add_argument("job_id")
    artifacts.add_argument("--after", default="")
    logs.add_argument("job_id")
    logs.add_argument(
        "--artifact",
        default="output.log",
        help="Read report.json or junit/XML instead of output.log",
    )
    logs.add_argument("--offset", type=int, default=0)
    logs.add_argument("--limit", type=int, default=4000)
    doctor = commands.add_parser(
        "doctor", help="Bounded readiness check; optionally require a particular lane"
    )
    doctor.add_argument("--lane", choices=["default", "light", "heavy"])
    commands.add_parser("settings", help="Effective executor configuration and its source")
    commands.add_parser(
        "diagnostics", help="Read-only Redis, communication and interrupted-job diagnostics"
    )
    commands.add_parser("pulse", help="Lightweight attention count and disk reserve; no scans")
    commands.add_parser("overview", help="Bounded task summary for the terminal cockpit; no logs")
    status = commands.add_parser("status")
    status.add_argument("--failures", action="store_true")
    result = commands.add_parser("result")
    result.add_argument("job_id")
    result.add_argument(
        "--full", action="store_true", help="Show full artifact paths; use logs for bounded reading"
    )
    listen = commands.add_parser(
        "listen", help="Block on Redis Streams; JSON per completion, no polling"
    )
    listen.add_argument(
        "--after", default="0-0", help="Resume from stream ID; default replays retained history"
    )
    listen.add_argument("--job")
    listen.add_argument("--once", action="store_true")
    listen.add_argument("--timeout", type=float)
    wait = commands.add_parser(
        "wait", help="Return an existing result, or block until this job completes"
    )
    wait.add_argument("job_id")
    wait.add_argument("--timeout", type=float, default=1800)
    web = commands.add_parser("web", help="Serve the local read-only live dashboard")
    web.add_argument("--host", default="127.0.0.1")
    web.add_argument("--port", type=int, default=8765)
    worker = commands.add_parser(
        "worker", help="Run an isolated local Celery worker lane in the foreground"
    )
    worker.add_argument("--lane", choices=["default", "light", "heavy"], default="default")
    worker.add_argument("--slot", type=int, choices=range(1, 11), default=1)
    recover = commands.add_parser(
        "recover", help="Republish pending events and requeue one interrupted/pending job"
    )
    recover.add_argument("--job")
    recover.add_argument(
        "--replay-events",
        action="store_true",
        help="Republish all SQLite events after Redis data loss; deduplicate by event_id",
    )
    return root


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if not argv or argv == ["help"]:
        parser().print_help()
        return 0
    args = parser().parse_args(argv)
    try:
        if args.command == "agent":
            from .tmux_adapter import launch

            launch(args.arguments)
        elif args.command == "origins":
            emit(store.origins(args.job_id))
        elif args.command == "notification-controller":
            from .notifications import controller

            controller()
        elif args.command == "notify":
            from .notifications import register

            emit(register(args.job_id, args.codex_thread))
            events.publish_pending()
        elif args.command == "history":
            board = store.board(args.hours)
            emit(
                {
                    "window_hours": board["window_hours"],
                    "jobs": [
                        {
                            key: job[key]
                            for key in (
                                "id",
                                "repo",
                                "sha",
                                "task",
                                "profile",
                                "status",
                                "created",
                                "started",
                                "finished",
                                "details_expired",
                                "superseded_by",
                            )
                        }
                        | {"seconds": (job["summary"] or {}).get("seconds")}
                        for job in board["jobs"]
                    ],
                }
            )
        elif args.command == "diagnostics":
            from .diagnostics import sample

            emit({"live": sample(), "communication": store.diagnostics_snapshot()})
        elif args.command == "pulse":
            from .storage import capacity

            try:
                disk = capacity()
            except OSError:
                disk = {"ready": None, "filesystems": []}
            emit({"attention_count": store.attention_count(), "storage": disk})
        elif args.command == "overview":
            from .readiness import lanes

            board = store.board(3)
            try:
                lane_states = lanes()
            except Exception:
                lane_states = {}
            emit(
                {
                    "counts": board["counts"],
                    "attention": store.attention_overview(),
                    "settings": effective(),
                    "lanes": lane_states,
                    "communication": {
                        "pending_events": board["communication"]["pending_events"],
                        "health_stale": board["communication"]["health_stale"],
                        "redis_status": (board["communication"]["health"] or {}).get("status"),
                        "interrupted_jobs": (board["communication"]["health"] or {})
                        .get("jobs", {})
                        .get("interrupted", 0),
                    },
                    "jobs": [
                        {
                            key: job[key]
                            for key in (
                                "id",
                                "repo",
                                "sha",
                                "task",
                                "profile",
                                "status",
                                "created",
                                "started",
                                "progress",
                                "details_expired",
                                "publication_state",
                                "acknowledged",
                                "lane",
                                "recovery_count",
                                "superseded_by",
                                "admission_reason",
                            )
                        }
                        | {"seconds": (job["summary"] or {}).get("seconds")}
                        for job in board["jobs"][:20]
                    ],
                }
            )
        elif args.command == "storage":
            from .storage import report

            if (args.apply or args.archived_reports) and args.action != "clean":
                raise ValueError("--apply requires storage clean")
            if args.category is not None and args.action != "audit":
                raise ValueError("--category requires storage audit")
            if args.action == "audit":
                from .storage_audit import audit

                emit(audit(category=args.category))
            elif args.action == "plan":
                from .storage_plan import plan

                emit(plan())
            elif args.action == "clean":
                from .retention import prune
                from .snapshots import prune_snapshots

                candidates = []
                jobs = prune(
                    dry_run=not args.apply,
                    candidates=candidates,
                    clean_reports=args.archived_reports,
                )
                snapshots = prune_snapshots(dry_run=not args.apply, candidates=candidates)
                emit(
                    {
                        "dry_run": not args.apply,
                        "expired_jobs": jobs,
                        "unused_snapshots": snapshots,
                        "candidates": candidates,
                        "candidates_truncated": not args.apply
                        and jobs + snapshots > len(candidates),
                    }
                )
            else:
                emit(report())
        elif args.command == "settings":
            emit(effective())
        elif args.command == "stats":
            board = store.board(args.hours)
            board["stats"]["measured_model_tokens"] = None
            board["stats"]["measured_model_cost"] = None
            emit(
                {
                    key: board[key]
                    for key in (
                        "stats",
                        "counts",
                        "delivery_counts",
                        "notification_stats",
                        "retention_seconds",
                        "history_days",
                        "history_limit",
                        "window_hours",
                        "max_pending",
                    )
                }
            )
        elif args.command == "deliveries":
            from .notifications import listing

            emit(listing(args.job))
        elif args.command == "cancel":
            emit(engine.cancel(args.job_id))
            events.publish_pending()
        elif args.command == "ack":
            if args.codex_thread is not None or args.tmux_instance is not None:
                from .notifications import acknowledge

                acknowledge(
                    args.job_id,
                    args.tmux_instance or args.codex_thread,
                    "tmux" if args.tmux_instance is not None else "codex",
                )
            else:
                store.acknowledge(args.job_id)
            emit({"job_id": args.job_id, "acknowledged": True})
            events.publish_pending()
        elif args.command == "maintenance":
            from .retention import maintain

            maintain()
        elif args.command == "artifacts":
            job = store.get(args.job_id)
            directory = artifact_directory(job)
            names = sorted(
                str(path.relative_to(directory))
                for path in directory.rglob("*")
                if path.is_file()
                and path.resolve().is_relative_to(directory.resolve())
                and str(path.relative_to(directory)) > args.after
            )
            selected = names[:50]
            emit(
                {
                    "artifacts": selected,
                    "more": len(names) > 50,
                    "next_after": selected[-1] if selected else None,
                }
            )
        elif args.command == "logs":
            if not 0 <= args.offset or not 1 <= args.limit <= 16000:
                raise ValueError("Use a nonnegative byte offset and limit 1..16000")
            job = store.get(args.job_id)
            directory = artifact_directory(job)
            path = profiles.inside(directory, args.artifact)
            if not path.resolve().is_relative_to(directory.resolve()):
                raise ValueError("Artifact outside this job's storage")
            with path.open("rb") as source:
                source.seek(args.offset)
                chunk = source.read(args.limit)
                position = source.tell()
                more = bool(source.read(1))
            payload = {
                "job_id": job["id"],
                "text": chunk.decode("utf-8", errors="replace"),
                "next_offset": position,
                "more": more,
            }
            store.detail_read(job["id"], len(chunk), len(wire(payload).encode()) + 1)
            try:
                events.publish_pending()
            except Exception:
                pass  # Reading local diagnostics remains possible during broker outages.
            emit(payload)
        elif args.command == "init":
            destination = profiles.external_path(args.repo)
            destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "w") as output:
                output.write(json.dumps(profiles.template(args.kind, args.repo), indent=2) + "\n")
            emit(
                {
                    "config": str(destination),
                    "next": "Review these Orcan-managed procedures; submission pins the selected definition",
                }
            )
        elif args.command == "profiles":
            external = profiles.external_text(args.repo)
            try:
                sha = engine.git(
                    args.repo, "rev-parse", "--verify", "--end-of-options", args.sha + "^{commit}"
                )
            except subprocess.CalledProcessError:
                if external is None or args.sha != "HEAD":
                    raise
                sha = None
            definitions = (
                profiles.load(external)
                if external is not None
                else profiles.definitions(args.repo, sha)
            )
            emit(
                {
                    "sha": sha,
                    "config": str(profiles.external_path(args.repo))
                    if profiles.external_path(args.repo).is_file()
                    else profiles.CONFIG,
                    "profiles": list(definitions),
                    "procedures": [
                        {
                            "name": name,
                            "procedure_sha256": profiles.procedure_digest(profile),
                            "lane": profile.get("lane", "default"),
                            "timeout_seconds": profile.get(
                                "timeout_seconds", effective()["timeout_seconds"]
                            ),
                            "requires_tests": profile.get("requires_tests", False),
                            "reuse": {
                                "enabled": bool(profile.get("reuse")),
                                "ttl_seconds": profile.get("reuse", {}).get("ttl_seconds"),
                                "inputs": "declared"
                                if "inputs" in profile.get("reuse", {})
                                else "full_tree",
                            },
                        }
                        for name, profile in definitions.items()
                    ],
                }
            )
        elif args.command == "doctor":
            enabled = os.environ.get("ORCAN_REDIS_ENABLED") == "1"
            broker = False
            if enabled:
                try:
                    broker = bool(events.client().ping())
                except Exception:
                    pass
            from .readiness import admission, lanes

            lane_states = {}
            if enabled and broker:
                try:
                    lane_states = lanes()
                except Exception:
                    pass
            worker = (
                lane_states.get(args.lane, {}).get("ready", False)
                if args.lane
                else any(value["ready"] for value in lane_states.values())
            )
            ready = enabled and broker and worker
            start_state = admission(ready)
            emit(
                {
                    "enabled": enabled,
                    "broker": broker,
                    "worker": worker,
                    "ready": ready,
                    "services_ready": ready,
                    "can_start": start_state["ready"],
                    "admission": start_state,
                    "lane": args.lane,
                    "lanes": lane_states,
                    "settings": effective(),
                }
            )
            return 0 if ready else 2
        elif args.command == "submit":
            if os.environ.get("ORCAN_REDIS_ENABLED") != "1":
                raise ValueError(
                    "Executor disabled; start Orcan with --with-redis, or run checks directly"
                )
            from .origin import collect

            observed_origin = collect()
            tmux_target = None
            if args.notify_tmux:
                from .tmux_adapter import prepare_submission

                tmux_target = prepare_submission(observed_origin)
                if args.replace_pending:
                    raise ValueError("--notify-tmux cannot use --replace-pending yet")
            from contextlib import nullcontext

            from .snapshots import snapshot

            if args.include and not args.directory:
                raise ValueError("--include requires --directory")
            if args.directory and args.replace_pending:
                raise ValueError(
                    "--replace-pending requires project Git history; directory snapshots are not supported"
                )
            if args.directory and args.sha != "HEAD":
                raise ValueError("--directory identifies its own snapshot; omit --sha")
            from .notifications import register, thread_id

            target = (
                thread_id(args.notify_codex_thread)
                if args.notify_codex_thread is not None
                else None
            )
            source = snapshot(args.repo, args.include) if args.directory else nullcontext(args.repo)
            with source as repository:
                job = engine.submit(
                    repository,
                    args.sha,
                    args.task,
                    args.profile,
                    args.test,
                    args.timeout,
                    reuse=args.reuse,
                    replace_pending=args.replace_pending,
                    replace_owner=target or "",
                    force=args.force,
                    origin=observed_origin,
                )
                if tmux_target:
                    register(job["id"], tmux_target, "tmux")
                if target:
                    register(job["id"], target)
            try:
                if job.get("submission_mode", "created") == "created":
                    enqueue(job["id"])
            except Exception as error:
                emit(
                    {
                        "job_id": job["id"],
                        "sha": job["sha"],
                        "status": "queued_locally",
                        "submission_id": job["submission_id"],
                        "origin": observed_origin,
                        "publication_state": store.get(job["id"])["publication_state"],
                        "superseded_count": job.get("superseded_count", 0),
                        "error": (str(error) + "; run orcan-executor recover --job " + job["id"])
                        if isinstance(error, ValueError)
                        else "Broker unavailable; start Redis and run orcan-executor recover --job "
                        + job["id"],
                    }
                )
                return 2
            try:
                events.publish_pending()
            except Exception:
                pass  # The durable outbox can be recovered after an event transport outage.
            emit(
                {
                    "job_id": job["id"],
                    "sha": job["sha"],
                    "task_id": job["task"],
                    "procedure_sha256": profiles.procedure_digest(job["profile_definition"]),
                    "submission_id": job["submission_id"],
                    "origin": observed_origin,
                    "status": job["status"],
                    "submission": job.get("submission_mode", "created"),
                    "publication_state": store.get(job["id"])["publication_state"],
                }
                | (
                    {"verification": job["summary"]["verification"]}
                    if job.get("reuse_source")
                    else {}
                )
                | ({"reuse_note": job["reuse_note"]} if job.get("reuse_note") else {})
                | (
                    {
                        "replace_group": args.replace_pending,
                        "superseded_count": job.get("superseded_count", 0),
                    }
                    if args.replace_pending
                    else {}
                )
            )
        elif args.command == "status":
            emit(store.listing(args.failures))
        elif args.command == "result":
            job = store.get(args.job_id)
            if args.full and job["report"]:
                emit(
                    {
                        "report": job["report"],
                        "log": str(Path(job["report"]).with_name("output.log")),
                        "hint": "Use logs JOB --offset N --limit N for bounded output",
                    }
                )
            else:
                emit(
                    {
                        key: job[key]
                        for key in (
                            "id",
                            "task",
                            "sha",
                            "status",
                            "attempts",
                            "summary",
                            "report",
                            "worktree",
                            "superseded_by",
                            "replace_group",
                            "reuse_source",
                            "reuse_note",
                        )
                    }
                )
            return queue_timeout_exit_code(job)
        elif args.command == "listen":
            if args.timeout is not None and args.timeout <= 0:
                raise ValueError("timeout must be positive")
            for payload in events.listen(args.after, args.job, args.timeout):
                emit(payload)
                if args.once:
                    break
        elif args.command == "wait":
            if args.timeout <= 0:
                raise ValueError("timeout must be positive")
            job = store.get(args.job_id)
            if job["status"] not in store.TERMINAL:
                # Capture a cursor then recheck SQLite so an intervening completion is not lost.
                latest = events.client().xrevrange(events.stream_name(), count=1)
                after = latest[0][0] if latest else "0-0"
                job = store.get(args.job_id)
            if job["status"] in store.TERMINAL:
                emit(
                    {
                        "job_id": job["id"],
                        "sha": job["sha"],
                        "status": job["status"],
                        "summary": job["summary"],
                        "report": job["report"],
                    }
                )
                return queue_timeout_exit_code(job)
            else:
                payload = next(events.listen(after, args.job_id, args.timeout), None)
                if payload is None:
                    emit({"job_id": args.job_id, "status": "wait_timeout"})
                    return 2
                emit(payload)
                return queue_timeout_exit_code(payload)
        elif args.command == "recover":
            if args.job:
                with engine.recovery_guard(args.job) as job:
                    enqueue(job["id"])
            emit(
                {
                    "published_events": events.publish_pending(args.replay_events),
                    "requeued_job": args.job,
                }
            )
        elif args.command == "web":
            import uvicorn

            uvicorn.run(
                "orcan_executor.web:app", host=args.host, port=args.port, log_level="warning"
            )
        elif args.command == "worker":
            from .tasks import app

            state_dir().mkdir(parents=True, exist_ok=True, mode=0o700)
            suffix = ":" + args.lane if args.lane != "default" else ""
            worker_queue = queue_name() + suffix
            from .readiness import worker_lock

            if args.lane != "default" and args.slot != 1:
                raise ValueError("Additional worker slots serve only the default queue")
            app.conf.task_default_queue = worker_queue
            app.conf.orcan_worker_slot = args.slot
            lock_name = worker_lock(args.lane, args.slot)
            with (state_dir() / lock_name).open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                app.worker_main(
                    [
                        "worker",
                        "--pool=solo",
                        "--queues=" + worker_queue,
                        "--hostname=orcan-" + args.lane + "-" + str(args.slot) + "@%h",
                        "--concurrency=1",
                        "--loglevel=WARNING",
                        "--without-gossip",
                        "--without-mingle",
                    ]
                )
    except KeyboardInterrupt:
        return 130
    except ValueError as error:
        emit({"error": "ValueError", "message": str(error)[:500]})
        return 1
    except Exception as error:
        # No raw broker exceptions: connection URLs may contain credentials.
        emit(
            {
                "error": type(error).__name__,
                "message": "Operation failed; verify arguments, local state and Redis availability",
            }
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
