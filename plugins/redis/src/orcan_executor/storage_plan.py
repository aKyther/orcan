"""Read-only workspace runtime estimates. Never reserve or remove a runtime."""

import fcntl
import json
import os
import stat
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

from . import storage_audit

DIRECTORY = os.O_DIRECTORY | os.O_NOFOLLOW
READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
CONFIG_LIMIT = 4 * 1024 * 1024
MAX_WORKSPACES = 256


def configured(runtime, workspaces):
    # iter_workspaces normally drops disabled entries. Protect those too.
    path = Path(os.environ.get("ORCAN_CONFIG") or workspaces.DEFAULT_CONFIG)
    if not storage_audit.safe_root(path):
        raise ValueError
    with os.fdopen(os.open(path, READ), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > CONFIG_LIMIT:
            raise ValueError
        data = stream.read(CONFIG_LIMIT + 1)
        if len(data) != info.st_size or info.st_ctime_ns != os.fstat(stream.fileno()).st_ctime_ns:
            raise ValueError
    config = json.loads(data)
    spaces = config.get("workspaces") if isinstance(config, dict) else None
    if not isinstance(spaces, list) or not spaces:
        raise ValueError
    for ws in spaces:
        if (
            not isinstance(ws, dict)
            or not isinstance(ws.get("name"), str)
            or not ws["name"].strip()
            or len(ws["name"]) > 255
            or not ws["name"].isprintable()
            or "/" in ws["name"]
            or not isinstance(ws.get("enabled", True), bool)
            or not isinstance(ws.get("projects", []), list)
        ):
            raise ValueError
        ws["enabled"] = True
    result = {
        runtime.workspace_id(ws["name"]): ws["name"] for ws in workspaces.iter_workspaces(config)
    }
    if len(result) != len(spaces):
        raise ValueError
    return result


@contextmanager
def directory(name, parent=None):
    fd = os.open(name, DIRECTORY, dir_fd=parent)
    try:
        info = os.fstat(fd)
        yield fd, info
        current = os.stat(name, dir_fd=parent, follow_symlinks=False)
        if not os.path.samestat(info, current) or current.st_ctime_ns != info.st_ctime_ns:
            raise OSError("directory changed")
    finally:
        os.close(fd)


def lease_busy(root, identity):
    # workspace_lease creates directories/files. Probe only an existing inode,
    # releasing the nonblocking test lock immediately, even on failure.
    with directory(".leases", root) as (leases, folder):
        if folder.st_uid != os.getuid():
            raise ValueError
        info = os.stat(identity, dir_fd=leases, follow_symlinks=False)
        if info.st_uid != os.getuid() or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError
        fd = os.open(identity, READ, dir_fd=leases)
        try:
            if not os.path.samestat(info, os.fstat(fd)):
                raise ValueError
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            return False
        finally:
            os.close(fd)


def measure(parent, identity, device, budget):
    # Count a multiply linked inode only if every link is inside THIS workspace.
    # This also excludes links in unscanned shared caches or other workspaces.
    links = {}
    exclusive = 0

    def visit(parent, name, depth):
        nonlocal exclusive
        if depth > 64:
            raise ValueError
        with directory(name, parent) as (fd, info):
            if info.st_dev != device or (depth <= 1 and info.st_uid != os.getuid()):
                raise ValueError
            with os.scandir(fd) as entries:
                for entry in entries:
                    budget()
                    meta = entry.stat(follow_symlinks=False)
                    if depth == 0 and not (
                        storage_audit.IDENTITY.fullmatch(entry.name) and stat.S_ISDIR(meta.st_mode)
                    ):
                        raise ValueError
                    if stat.S_ISDIR(meta.st_mode):
                        visit(fd, entry.name, depth + 1)
                    elif stat.S_ISREG(meta.st_mode):
                        if meta.st_dev != device or meta.st_nlink < 1:
                            raise ValueError
                        blocks = meta.st_blocks
                        if not isinstance(blocks, int) or blocks < 0:
                            raise ValueError
                        if meta.st_nlink == 1:
                            exclusive += blocks * 512
                        else:
                            key = (meta.st_dev, meta.st_ino)
                            expected, size, count = links.get(key, (meta.st_nlink, blocks, 0))
                            if (expected, size) != (meta.st_nlink, blocks) or count >= expected:
                                raise ValueError
                            links[key] = (expected, size, count + 1)
                    elif not stat.S_ISLNK(meta.st_mode):
                        raise ValueError

    visit(parent, identity, 0)
    shared = 0
    for expected, blocks, count in links.values():
        if expected == count:
            exclusive += blocks * 512
        else:
            shared += blocks * 512
    return exclusive, shared


def plan(*, limit=150000, seconds=5):
    deadline = time.monotonic() + seconds
    entries = 0
    rows = []
    warnings = []

    def budget():
        nonlocal entries
        if entries >= limit or time.monotonic() >= deadline:
            raise TimeoutError
        entries += 1

    def inventory(root):
        with os.scandir(root) as children:
            for child in children:
                budget()
                # This separate namespace is retained even after review archival.
                if child.name in (".leases", "quick-reviews"):
                    continue
                if len(rows) >= MAX_WORKSPACES:
                    raise TimeoutError
                identity = child.name if storage_audit.IDENTITY.fullmatch(child.name) else None
                row = {
                    "workspace_id": identity,
                    "exclusive_bytes": None,
                    "shared_bytes": None,
                    "reasons": [],
                }
                rows.append(row)
                if identity is None:
                    row["reasons"].append("unrecognized_entry")

    spaces, sessions = {}, set()
    try:
        if not storage_audit.safe_root(storage_audit.RUNTIME):
            raise ValueError
        with directory(storage_audit.RUNTIME) as (root, info):
            if info.st_uid != os.getuid():
                raise ValueError
            inventory(root)
            # Probe activity after the potentially expensive metadata walk.
            for row in rows:
                if identity := row["workspace_id"]:
                    try:
                        row["exclusive_bytes"], row["shared_bytes"] = measure(
                            root, identity, info.st_dev, budget
                        )
                    except TimeoutError:
                        warnings.append("scan_limit")
                        break
                    except (ValueError, OSError, AttributeError):
                        row["reasons"].append("unsafe_or_unreadable_tree")
                        if "runtime_scan_incomplete" not in warnings:
                            warnings.append("runtime_scan_incomplete")

            runtime, workspaces = storage_audit.runtime_modules()
            try:
                spaces = configured(runtime, workspaces)
            except (OSError, ValueError, RecursionError):
                warnings.append("configuration_unavailable")
            try:
                unmarked = set()
                sessions = runtime.tmux_workspace_ids(deadline=deadline, unmarked=unmarked)
                if unmarked:
                    warnings.append("sessions_without_workspace_marker")
            except (OSError, ValueError, subprocess.SubprocessError):
                warnings.append("sessions_unavailable")
            for row in rows:
                if time.monotonic() >= deadline:
                    raise TimeoutError
                if identity := row["workspace_id"]:
                    try:
                        row["busy"] = lease_busy(root, identity)
                    except (OSError, ValueError):
                        row["reasons"].append("lease_unavailable")

            if time.monotonic() >= deadline:
                raise TimeoutError
    except TimeoutError:
        if "scan_limit" not in warnings:
            warnings.append("scan_limit")
    except (OSError, ValueError, ImportError):
        warnings.append("runtime_unavailable_or_changed")

    if any(row["reasons"] for row in rows) and not warnings:
        warnings.append("unverified_runtime")
    for row in rows:
        identity = row["workspace_id"]
        row["workspace"] = spaces.get(identity)
        reasons = row["reasons"]
        busy = row.pop("busy", False)
        if busy:
            reasons.append("lease_held")
        if identity in sessions:
            reasons.append("tmux_session")
        if identity in spaces:
            reasons.append("configured_workspace")
        if busy or identity in sessions:
            state = "active"
        elif identity in spaces:
            state = "protected"
        elif warnings:
            state = "unknown"
            reasons.extend(warnings)
        else:
            state = "candidate"
            reasons.extend(["workspace_absent", "no_session", "lease_free"])
        row["state"] = state
        row["potential_bytes"] = row["exclusive_bytes"] if state == "candidate" else None

    incomplete = bool(warnings)
    return {
        "read_only": True,
        "incomplete": incomplete,
        "entries": entries,
        "warnings": warnings,
        "potential_bytes": None
        if incomplete
        else sum(row["potential_bytes"] for row in rows if row["state"] == "candidate"),
        "workspaces": sorted(rows, key=lambda row: row["workspace_id"] or ""),
        "note": "Snapshot only. Shared links excluded. Candidates require independent verification.",
    }
