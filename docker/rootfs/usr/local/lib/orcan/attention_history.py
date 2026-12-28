"""On-demand metadata from compact archives and explicitly tagged memory."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import stat
import time
from datetime import UTC, datetime
from itertools import islice
from pathlib import Path

from orcan import attention, memory
from orcan.attention import Item, Scope, Snapshot, clean, timestamp

ARCHIVE = re.compile(r"([0-9]{8}T[0-9]{6}\.[0-9]{6}Z)-[a-f0-9]{8}\.md")
MAX_ARCHIVES = 24
MAX_PROJECTS = 64
MAX_DECISIONS = 512


def archives(data: Snapshot, workspace: str, root: Path) -> None:
    folder = root / ".orcan/brief-history"
    try:
        if folder.is_symlink():
            raise ValueError
        with os.scandir(folder) as entries:
            sample = list(islice(entries, attention.MAX_ENTRIES + 1))
        if len(sample) > attention.MAX_ENTRIES:
            data.warnings.add("Archive directory scan limited")
        files = []
        for entry in sample[: attention.MAX_ENTRIES]:
            match = ARCHIVE.fullmatch(entry.name)
            if not match:
                continue
            try:
                stamp = datetime.strptime(match[1], "%Y%m%dT%H%M%S.%fZ").replace(tzinfo=UTC)
                at = timestamp(stamp.timestamp())
                if not at or not entry.is_file(follow_symlinks=False):
                    raise ValueError
                files.append((entry.name, at))
            except (OSError, ValueError, OverflowError):
                data.warnings.add("Invalid archive entries skipped")
        if len(files) > MAX_ARCHIVES:
            data.warnings.add("Showing recent archived briefs per workspace")
        for filename, at in sorted(files, reverse=True)[:MAX_ARCHIVES]:
            if record := data.read(folder / filename):
                data.brief(workspace, record[0], at, archived=True)
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        data.warnings.add("Brief archive unavailable")


def decision(record: sqlite3.Row, scopes: list[Scope]) -> Item | None:
    identifier, title, raw_tags, updated = record
    tags = json.loads(raw_tags)
    if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
        raise ValueError
    if "decision" not in tags:
        return None
    date = datetime.fromisoformat(updated)
    if not date.tzinfo or not (at := timestamp(date.timestamp())):
        raise ValueError
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", identifier) or not clean(title):
        raise ValueError
    scope = scopes[0]
    return Item(
        scope.workspace,
        "memory",
        "decision",
        clean(title),
        at,
        identifier,
        project=scope.project,
        related=tuple(scopes[1:]),
    )


def check_store(root: Path) -> None:
    # SQLite may create sidecars even with mode=ro on a WAL database.
    folder = root / ".orcan/memory"
    if (root / ".orcan").is_symlink() or folder.is_symlink():
        raise ValueError
    path = folder / "notes.sqlite"
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        # Bytes 18 and 19 must indicate the default rollback journal format.
        if not stat.S_ISREG(os.fstat(fd).st_mode) or os.pread(fd, 2, 18) != b"\x01\x01":
            raise ValueError
    finally:
        os.close(fd)
    if any(os.path.lexists(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError


def decisions(data: Snapshot, stores: dict[Path, list[Scope]], deadline: float) -> None:
    remaining = MAX_DECISIONS
    for root, scopes in stores.items():
        if time.monotonic() >= deadline:
            data.warnings.add("Decision lookup time limited")
            return
        try:
            check_store(root)
            with memory.database(root, read_only=True) as db:
                db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 65536)
                db.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
                db.execute("PRAGMA trusted_schema=OFF")
                if not db.execute(
                    "SELECT 1 FROM sqlite_schema WHERE name='notes' AND type='table'"
                ).fetchone():
                    raise ValueError
                rows = db.execute(
                    "SELECT id,title,tags,updated FROM notes LIMIT ?", (memory.MAX_NOTES + 1,)
                )
                for index, row in enumerate(rows):
                    if index == memory.MAX_NOTES:
                        data.warnings.add("Memory note limit reached")
                        break
                    try:
                        item = decision(row, scopes)
                    except (ValueError, TypeError, RecursionError, OverflowError, OSError):
                        data.warnings.add("Invalid memory metadata skipped")
                        continue
                    if item:
                        if not remaining:
                            data.warnings.add("Decision limit reached")
                            return
                        data.items.append(item)
                        remaining -= 1
        except FileNotFoundError:
            continue
        except (OSError, ValueError, sqlite3.Error):
            data.warnings.add("Decision memory unavailable")


def extend(data: Snapshot, workspaces: list[dict]) -> None:
    stores: dict[Path, list[Scope]] = {}
    projects: dict[Path, Path] = {}
    archived = set()
    deadline = time.monotonic() + 3
    for ws in workspaces:
        name = clean(ws["name"])
        root = Path(ws["root"])
        try:
            if root.is_absolute() and root.is_dir():
                if root.resolve() != root or (root / ".orcan").is_symlink():
                    raise ValueError
                if root not in archived:
                    archives(data, name, root)
                    archived.add(root)
                stores.setdefault(root, []).append(Scope(name))
        except (ValueError, OSError, RuntimeError):
            data.warnings.add("Workspace history unavailable")
        for project in ws["projects"][:32]:
            try:
                path = Path(project["path"])
                if not path.is_absolute() or not path.is_dir():
                    continue
                if path.resolve() != path or (path / ".git").is_symlink():
                    raise ValueError
                if path not in projects:
                    if len(projects) >= MAX_PROJECTS or time.monotonic() >= deadline:
                        data.warnings.add("Project memory lookup limited")
                        break
                    projects[path] = memory.project_store(path)
                scope = Scope(name, clean(project.get("name")) or clean(path.name))
                scopes = stores.setdefault(projects[path], [])
                if scope not in scopes:
                    scopes.append(scope)
            except (TypeError, KeyError, OSError, RuntimeError, ValueError):
                data.warnings.add("Project memory unavailable")
    decisions(data, stores, deadline)


def task_git(task: dict) -> dict | None:
    """Whitelist stored observations. History never resolves refs for old tasks."""
    from orcan.task_git import EVENTS, OID

    saved = task.get("git")
    if not isinstance(saved, dict):
        return None
    result = {}
    for key in ("project", "worktree"):
        value = clean(saved.get(key))
        if not value or "/" in value:
            return None
        result[key] = value
    for event in EVENTS:
        value = saved.get(event)
        if not isinstance(value, dict) or not OID.fullmatch(str(value.get("revision"))):
            continue
        branch = value.get("branch")
        if "branch" not in value or (
            branch is not None and (not clean(branch) or clean(branch).startswith("/"))
        ):
            continue
        result[event] = {
            "revision": str(value["revision"]),
            "branch": clean(branch) if branch else None,
            "at": timestamp(task.get(event + "_at")),
        }
    if "created" not in result:
        return None
    commit = saved.get("result_commit")
    if "completed" in result and isinstance(commit, str) and OID.fullmatch(commit):
        result["result_commit"] = commit
    return result
