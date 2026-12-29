"""Read-only, bounded workspace snapshots for the CLI and tmux picker."""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from itertools import islice
from pathlib import Path

from orcan import agent_inbox, agent_signals, workspaces

MAX_WORKSPACES = 64
MAX_RECORDS = 512
MAX_BYTES = 65536
MAX_ENTRIES = 512
PER_STATE = 24
REVIEW_ALERTS = {"awaiting_answer", "changes_requested", "failed", "exhausted"}
TASK_ALERTS = {"proposals", "review", "failed"}


def clean(value: object, limit: int = 180) -> str:
    if not isinstance(value, str):
        return ""
    text = " ".join("".join(c if c.isprintable() else " " for c in value).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def brief_fields(text: str) -> dict[str, str]:
    fields = {}
    for line in text.splitlines():
        if not line.strip() and not fields:
            continue
        key, sep, value = line.partition(":")
        if not sep or key not in ("Project", "Next") or key in fields:
            break
        fields[key] = clean(value)
    return fields


def timestamp(value: object) -> str:
    if type(value) not in (int, float) or not 0 < value <= time.time() + 300:
        return ""
    return datetime.fromtimestamp(value, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class Scope:
    workspace: str
    project: str = ""


@dataclass(frozen=True)
class Item:
    workspace: str
    source: str
    state: str
    title: str
    at: str = ""
    reference: str = ""
    target: str = ""
    visit_rank: int | None = None
    agent: str = ""
    agent_state: str = ""
    signal_at: str = ""
    launch: str = field(default="", repr=False)
    project: str = ""
    related: tuple[Scope, ...] = ()
    git: dict | None = None

    def git_lines(self, *, compact: bool = False) -> list[str]:
        if not self.git:
            return []
        rows = [f"worktree {self.git['worktree']}"]
        for event, value in self.git.items():
            if isinstance(value, dict):
                revision = value["revision"][:12] if compact else value["revision"]
                rows.append(f"{event} HEAD {revision} {value['branch'] or 'detached'}")
        if commit := self.git.get("result_commit"):
            rows.append(f"result commit {commit}")
        return rows

    @property
    def workspaces(self) -> set[str]:
        return {self.workspace, *(scope.workspace for scope in self.related)}

    def matches(self, query: str) -> bool:
        text = self.line().casefold()
        return all(word in text for word in query.casefold().split())

    def public(self) -> dict:
        result = asdict(self)
        del result["launch"]
        if not self.git:
            del result["git"]
        if not self.related:
            del result["related"]
        if not self.project:
            del result["project"]
        return result

    @property
    def attention(self) -> bool:
        if self.agent:
            return self.agent_state in agent_signals.ALERTS
        if self.source == "quick_review":
            return self.state == "updated"
        return (self.source == "task" and self.state in TASK_ALERTS) or (
            self.source == "review" and self.state in REVIEW_ALERTS
        )

    def line(self) -> str:
        if self.agent:
            return "  ".join(
                filter(
                    None,
                    (
                        self.workspace,
                        self.agent,
                        self.agent_state,
                        self.signal_at[11:19],
                        self.title,
                        self.target,
                    ),
                )
            )
        date = self.at[:16].replace("T", " ")
        state = f"review/{self.state}" if self.source == "review" else self.state
        project = self.project if self.source != "brief" else ""
        aliases = "  ".join(f"{scope.workspace} {scope.project}".strip() for scope in self.related)
        return "  ".join(
            filter(
                None,
                (
                    self.workspace,
                    state,
                    date,
                    project,
                    self.title,
                    self.reference,
                    aliases,
                    *self.git_lines(),
                ),
            )
        )


@dataclass
class Snapshot:
    items: list[Item] = field(default_factory=list)
    warnings: set[str] = field(default_factory=set)
    records: int = 0
    include_git: bool = False

    def read(self, path: Path) -> tuple[str, float] | None:
        """Skip special files, links and partial/oversized records."""
        if self.records >= MAX_RECORDS:
            self.warnings.add("Record limit reached")
            return None
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            try:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
                    raise ValueError
                self.records += 1
                data = os.read(fd, MAX_BYTES + 1)
                if len(data) != info.st_size:
                    raise ValueError
                return data.decode("utf-8"), info.st_mtime
            finally:
                os.close(fd)
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            self.warnings.add("Unreadable or oversized records skipped")
            return None

    def manifest(self, path: Path) -> tuple[dict, float] | None:
        record = self.read(path)
        if record:
            try:
                value = json.loads(record[0])
                if isinstance(value, dict):
                    return value, record[1]
            except (ValueError, RecursionError):
                pass
            self.warnings.add("Invalid metadata skipped")
        return None

    def task_files(self, directory: Path) -> list[Path]:
        try:
            if directory.is_symlink():
                raise ValueError
            with os.scandir(directory) as entries:
                candidates = list(islice(entries, MAX_ENTRIES + 1))
            if len(candidates) > MAX_ENTRIES:
                self.warnings.add("Task directory scan limited")
            files = []
            for entry in candidates[:MAX_ENTRIES]:
                if not entry.name.endswith(".json"):
                    continue
                try:
                    info = entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue  # Moved to a new state during the scan.
                if stat.S_ISREG(info.st_mode):
                    files.append((info.st_mtime_ns, entry.path))
            if len(files) > PER_STATE:
                self.warnings.add("Showing recent tasks per state")
            return [Path(path) for _, path in sorted(files, reverse=True)[:PER_STATE]]
        except FileNotFoundError:
            return []
        except (OSError, ValueError):
            self.warnings.add("Task directory unavailable")
            return []

    def tasks(self, name: str, directory: Path) -> None:
        if directory.is_symlink():
            self.warnings.add("Linked tasks skipped")
            return
        seen = set()
        # A transition can briefly leave two copies. Prefer the later state.
        for state in reversed(agent_inbox.STATES):
            if self.records >= MAX_RECORDS:
                self.warnings.add("Record limit reached")
                return
            for path in self.task_files(directory / state):
                if path.stem in seen or not (record := self.manifest(path)):
                    continue
                task, modified = record
                if task.get("id") != path.stem or not path.stem:
                    self.warnings.add("Invalid task identity skipped")
                    continue
                seen.add(path.stem)
                execution = task.get("execution")
                label = state
                if (
                    state == "proposals"
                    and isinstance(execution, dict)
                    and execution.get("policy") == "draft"
                ):
                    label = "draft"
                key = {
                    "processing": "claimed_at",
                    "inbox": "approved_at",
                    "proposals": "created_at",
                }.get(state, "completed_at")
                when = timestamp(task.get(key))
                if not when and state == "inbox":
                    when = timestamp(task.get("created_at"))
                when = when or timestamp(modified)
                git = None
                if self.include_git and "git" in task:
                    from orcan.attention_history import task_git

                    git = task_git(task)
                self.items.append(
                    Item(
                        name,
                        "task",
                        label,
                        clean(task.get("title")) or "Task",
                        when,
                        clean(path.stem),
                        project=git["project"] if git else Path(clean(task.get("project"))).name,
                        git=git,
                    )
                )

    def brief(self, name: str, text: str, at: str, *, archived: bool = False) -> None:
        fields = brief_fields(text)
        project = fields.get("Project", "")
        title = " · ".join(filter(None, (project, fields.get("Next"))))
        if title:
            state = "archived" if archived else "brief"
            self.items.append(Item(name, "brief", state, title, at, project=project))

    def workspace(self, ws: dict, config: Path) -> None:
        from orcan.review import review_state_path

        name = clean(ws["name"])
        root = Path(ws["root"])
        if not root.is_absolute() or "\0" in str(root) or not root.is_dir():
            self.warnings.add(f"{name} workspace unavailable")
        elif root.is_symlink() or (root / ".orcan").is_symlink():
            self.warnings.add(f"{name} linked metadata skipped")
        else:
            directory = root / ".orcan"
            if brief := self.read(directory / "session-brief.md"):
                self.brief(name, brief[0], timestamp(brief[1]))
            self.tasks(name, directory / "tasks")

        if len(ws["projects"]) > 32:
            self.warnings.add("Project limit reached")
        for project in ws["projects"][:32]:
            path = project.get("path") if isinstance(project, dict) else None
            if not isinstance(path, str) or not Path(path).is_absolute():
                continue
            try:
                checkout = Path(path).resolve()
                state = review_state_path(
                    config, checkout, Path.home() / ".cache/orcan/review-runs", runtime=True
                )
            except (OSError, RuntimeError, ValueError):
                self.warnings.add("Review location unavailable")
                continue
            if record := self.manifest(state):
                review, modified = record
                status = clean(review.get("status"))
                if status in REVIEW_ALERTS | {"approved", "running", "closed"}:
                    # last_head belongs to the last verdict, even after a later round fails.
                    verdict = status in {"approved", "exhausted", "changes_requested"}
                    revision = clean(review.get("last_head" if verdict else "pending_head"))
                    if not re.fullmatch(r"[a-f0-9]{40,64}", revision):
                        revision = ""
                    self.items.append(
                        Item(
                            name,
                            "review",
                            status,
                            clean(checkout.name),
                            timestamp(modified),
                            revision[:12],
                        )
                    )

    def rows(self, history: bool) -> list[Item]:
        return [item for item in self.items if history or item.attention]


def snapshot(*, history: bool = False, panes_only: bool = False) -> Snapshot:
    from orcan.attention_tmux import live_panes

    result = Snapshot(include_git=history)
    sessions = {}
    enabled = []
    try:
        config = Path(os.environ.get("ORCAN_CONFIG") or workspaces.DEFAULT_CONFIG).resolve()
        if not config.is_file() or config.stat().st_size > 4 * 1024 * 1024:
            raise ValueError
        data = workspaces.load_config(config)
        if os.environ.get("ORCAN_PROJECTS_ROOT"):
            from orcan import quick_registry

            try:
                reviews = quick_registry.records()
                data = quick_registry.with_reviews(data, entries=reviews)
                if not panes_only:
                    for review in reviews:
                        state = review.status
                        if review.changed == "updated" and state == "active":
                            state = "updated"
                        result.items.append(Item(
                            review.name, "quick_review", state,
                            f"PR {review.host}/{review.repo} #{review.pr}",
                            review.updated, review.head,
                        ))
            except (OSError, ValueError, TypeError, RuntimeError, AttributeError):
                result.warnings.add("Quick Review metadata unavailable")
        if data.get("workspaces") and not isinstance(data["workspaces"], list):
            raise ValueError
        for index, ws in enumerate(workspaces.iter_workspaces(data)):
            if index >= MAX_WORKSPACES:
                result.warnings.add("Workspace limit reached")
                break
            if history:
                enabled.append(ws)
            if ws["root"]:
                sessions[(ws["name"], ws["root"])] = clean(ws["name"])
            if panes_only and not history:
                continue
            try:
                result.workspace(ws, config)
            except (OSError, ValueError):
                result.warnings.add("Workspace metadata unavailable")
    except (OSError, ValueError, TypeError, RuntimeError):
        result.warnings.add("Workspace configuration unavailable")
    if history:
        from orcan.attention_history import extend

        extend(result, enabled)
    result.items.sort(key=lambda item: item.at, reverse=True)
    result.items.extend(live_panes(sessions, result.warnings))
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    views = parser.add_mutually_exclusive_group()
    views.add_argument("--history", action="store_true", help="show recent records and live panes")
    views.add_argument("--agents", action="store_true", help="show tracked interactive launches")
    views.add_argument(
        "--resources", action="store_true", help="sample CPU, memory and visible processes"
    )
    views.add_argument("--usage", action="store_true", help="show retained token observations")
    parser.add_argument("--period", choices=("today", "yesterday", "7d", "30d"))
    parser.add_argument("--group-by", choices=("workspace", "role", "session", "day"))
    parser.add_argument("--timezone", help="IANA timezone for usage periods")
    parser.add_argument(
        "--filter", default="", metavar="TEXT", help="match words in displayed metadata"
    )
    parser.add_argument("--json", action="store_true", help="output a JSON snapshot")
    parser.add_argument("--popup", nargs=2, type=int, help=argparse.SUPPRESS)
    parser.add_argument("--status", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--next-alert", nargs=2, type=int, help=argparse.SUPPRESS)
    parser.add_argument(
        "--state",
        default="",
        choices=("working", "permission_requested", "turn_ended"),
        help=argparse.SUPPRESS,
    )
    args = parser.parse_args()
    if args.usage:
        if args.filter:
            parser.error("--filter is unavailable for usage")
        from orcan import attention_usage

        return attention_usage.report(args)
    if args.period or args.group_by or args.timezone is not None:
        parser.error("--period, --group-by and --timezone require --usage")
    if args.resources:
        if args.filter:
            parser.error("--filter is unavailable for resource samples")
        from orcan.attention_resources import report

        return report(args.json)
    if args.status:
        from orcan.attention_tmux import refresh_status

        return refresh_status()
    if args.next_alert:
        from orcan.attention_tmux import next_alert

        return next_alert(*args.next_alert)
    if args.popup:
        from orcan.attention_tmux import popup

        return popup(*args.popup, args.state)
    data = snapshot(history=args.history, panes_only=args.agents)
    rows = [item for item in data.items if item.agent] if args.agents else data.rows(args.history)
    if args.filter:
        rows = [item for item in rows if item.matches(args.filter)]
    if args.json:
        print(
            json.dumps({"items": [row.public() for row in rows], "warnings": sorted(data.warnings)})
        )
    else:
        if args.agents:
            print("Tracked interactive agents · last signal (UTC)")
        elif args.history:
            print("Recent records and live panes (UTC)")
        else:
            print("Attention · tasks, reviews and recent agent signals (UTC)")
        for row in rows:
            print(row.line())
        if not rows:
            print("No matching records")
        for warning in sorted(data.warnings):
            print(warning, file=sys.stderr)
    return 0
