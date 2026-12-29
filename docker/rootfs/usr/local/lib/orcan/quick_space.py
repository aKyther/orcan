"""Bounded read-only allocation report for this instance's Quick Review registry."""

import os
import re
import stat
import time

from orcan import quick_registry as registry
from orcan.quick_delete import mount, opened
from orcan.quick_git import require

LIMIT = 100000
SECONDS = 3
OWNED = re.compile(r"(tree|project|workspace)-[0-9a-f]{16}")
JOURNALS = ("refresh", "opening", "adding", "observation")


def space(selected=None):
    root = registry.registry()
    result = {
        "items": [],
        "complete": True,
        "allocated_bytes": 0,
        "advice": "Estimates only. Inspect unreferenced data. Retry the original operation. Delete destroys the entire review.",
    }
    if root is None:
        return result
    deadline = time.monotonic() + SECONDS
    remaining = LIMIT
    seen = set()
    with opened(root) as parent:
        mount_id = mount(parent)

        def scan(fd, row, depth=0):
            nonlocal remaining
            require(depth < 96 and mount(fd) == mount_id)
            with os.scandir(fd) as entries:
                for entry in entries:
                    remaining -= 1
                    require(remaining >= 0 and time.monotonic() < deadline)
                    info = entry.stat(follow_symlinks=False)
                    key = (info.st_dev, info.st_ino)
                    if stat.S_ISDIR(info.st_mode):
                        with opened(entry.name, fd) as child:
                            require(os.path.samestat(info, os.fstat(child)))
                            before = row["allocated_bytes"]
                            single = row["single_link_bytes"]
                            scan(child, row, depth + 1)
                            if depth == 0 and OWNED.fullmatch(entry.name):
                                sizes[entry.name] = row["allocated_bytes"] - before
                                exclusive[entry.name] = row["single_link_bytes"] - single
                            if depth == 0 and entry.name.startswith("tmp"):
                                row["temporary_directories"] += 1
                    elif stat.S_ISREG(info.st_mode) and key not in seen:
                        seen.add(key)
                        size = info.st_blocks * 512
                        row["allocated_bytes"] += size
                        result["allocated_bytes"] += size
                        if info.st_nlink == 1:
                            row["single_link_bytes"] += size

        if selected is not None:
            require(registry.KEY.fullmatch(selected))
        for folder in [root / selected] if selected is not None else registry.catalog(root):
            if remaining <= 0 or time.monotonic() >= deadline:
                result["complete"] = False
                break
            row = {
                "key": folder.name,
                "name": None,
                "allocated_bytes": 0,
                "single_link_bytes": 0,
                "delete_estimate_bytes": None,
                "cleanup_estimate_bytes": None,
                "unreferenced": [],
                "unreferenced_bytes": None,
                "temporary_directories": 0,
                "interrupted": [],
                "state": "unknown",
            }
            result["items"].append(row)
            try:
                with registry._directory_fd(folder.name, parent) as fd:
                    require(mount(fd) == mount_id)
                    sizes = {}
                    exclusive = {}
                    scan(fd, row)
                    row["interrupted"] = [
                        s for s in JOURNALS if os.path.lexists(folder / (s + ".json"))
                    ]
                    r = registry._load(parent, folder.name)
                    known = set()
                    if r:
                        row.update(name=r.name, state=r.status)
                        known.add(r.root.name)
                        if r.status != "cleaned":
                            known.add(r.tree.name)
                        known.update(p.folder.name for p in r.attachments())
                    else:
                        row["state"] = "incomplete"
                        label = registry.read("name", parent=fd)
                        if re.fullmatch(r"[0-9]+-[a-z0-9_-]{1,90}", label):
                            row["name"] = label
                    row["unreferenced"] = sorted(set(sizes) - known)
                    row["unreferenced_bytes"] = sum(sizes[n] for n in row["unreferenced"])
                    if r and not row["interrupted"]:
                        require(known <= sizes.keys())
                        row["delete_estimate_bytes"] = row["single_link_bytes"]
                        if r.status != "cleaned":
                            row["cleanup_estimate_bytes"] = exclusive[r.tree.name]
            except (OSError, ValueError, TypeError, RuntimeError, AttributeError):
                row.update(state="unknown", delete_estimate_bytes=None, cleanup_estimate_bytes=None)
                result["complete"] = False
    return result
