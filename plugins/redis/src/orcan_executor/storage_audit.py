"""One-shot allocation inventory. No file contents, project sources or deletion."""

import os
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from . import storage

RUNTIME = Path("/var/lib/orcan/runtime")
IDENTITY = re.compile(r"[0-9a-f]{64}")


def roots():
    cache = Path(os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    cargo = Path(os.environ.get("CARGO_HOME", str(cache / "cargo")))
    reviews = {}
    if os.environ.get("ORCAN_PROJECTS_ROOT"):
        try:
            runtime_modules()  # Load the bundled orcan package in the executor venv.
            from orcan.quick_registry import registry

            if root := registry():
                reviews["quick_reviews"] = root
        except (ImportError, ValueError, OSError, RuntimeError):
            pass
    return {
        "project_runtime": RUNTIME,
        **reviews,
        **storage.categories(),
        "cargo_registry": cargo / "registry",
        "cargo_git": cargo / "git",
        "npm_cache": Path(os.environ.get("npm_config_cache", str(Path.home() / ".npm"))),
        "pnpm_home": Path(os.environ.get("PNPM_HOME", str(cache / "pnpm"))),
    }


def safe_root(path):
    if not path.is_absolute() or not path.name or ".." in path.parts:
        return False
    try:
        return not any(parent.is_symlink() for parent in reversed(path.parents))
    except OSError:
        return False


def runtime_modules():
    sys.path.insert(0, "/usr/local/lib")
    try:
        from orcan import project_runtime, workspaces
    finally:
        sys.path.pop(0)
    return project_runtime, workspaces


def runtime_labels():
    # Nested tool roots cannot be inferred from a checkout name alone.
    try:
        project_runtime, workspaces = runtime_modules()
    except ImportError:
        return {}, {}
    spaces = {}
    projects = {}
    try:
        config = Path(os.environ.get("ORCAN_CONFIG") or workspaces.DEFAULT_CONFIG)
        if not config.is_file() or config.stat().st_size > 4 * 1024 * 1024:
            return {}, {}
        data = workspaces.load_config(config)
        if os.environ.get("ORCAN_PROJECTS_ROOT"):
            from orcan.quick_registry import with_reviews

            data = with_reviews(data)
        for ws in workspaces.iter_workspaces(data):
            name = ws["name"]
            spaces[project_runtime.workspace_id(name)] = name
            for entry in ws["projects"]:
                if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
                    continue
                path = Path(entry["path"])
                if path.is_absolute():
                    key = project_runtime.Project(name, path, path).runtime_path
                    label = entry.get("name")
                    projects[key.parts] = label if isinstance(label, str) and label else path.name
    except (ValueError, TypeError, OSError, AttributeError, ImportError, RuntimeError):
        return {}, {}
    return spaces, projects


def audit(*, category=None, limit=150000, seconds=5):
    """Count first-seen blocks once, even across overlapping directories."""
    seen = set()
    scanned = set()
    selected = roots()
    if category is not None:
        if category not in selected:
            raise ValueError("Choose an audit category: " + ", ".join(selected))
        selected = {category: selected[category]}
    projects = Counter()
    tools = defaultdict(Counter)
    rows = []
    deadline = time.monotonic() + seconds
    remaining = limit
    prefix = str(RUNTIME) + "/"
    total = repeated = 0

    def observe(path, metadata):
        nonlocal total, repeated
        identity = (metadata.st_dev, metadata.st_ino)
        blocks = metadata.st_blocks * 512
        if identity in seen:
            repeated += blocks
            return
        seen.add(identity)
        total += blocks
        if path.startswith(prefix):
            relative = path[len(prefix) :].removeprefix("quick-reviews/")
            parts = relative.split("/", 3)
            if len(parts) >= 3 and all(IDENTITY.fullmatch(key) for key in parts[:2]):
                key = tuple(parts[:2])
                projects[key] += blocks
                tool = (
                    parts[2]
                    if parts[2] in {"python", "cache", "rust", "gradle", "sbt"}
                    else "other"
                )
                tools[key][tool] += blocks

    for name, path in selected.items():
        if path in scanned:
            continue
        scanned.add(path)
        start = total
        if not safe_root(path):
            result = {"incomplete": True, "entries": 0}
        else:
            result = storage.size(path, limit=remaining, deadline=deadline, observe=observe)
        remaining -= result["entries"]
        rows.append(
            {
                "name": name,
                "unique_bytes": total - start,
                "entries": result["entries"],
                "incomplete": result["incomplete"],
            }
        )

    spaces, names = runtime_labels() if projects else ({}, {})
    return {
        "unique_bytes": total,
        "repeated_reference_bytes": repeated,
        "incomplete": any(row["incomplete"] for row in rows),
        "categories": rows,
        "largest_runtimes": [
            {
                "workspace_id": ws,
                "project_id": project,
                "unique_bytes": size,
                "workspace": spaces.get(ws),
                "project": names.get((ws, project)),
                "by_tool_bytes": dict(tools[(ws, project)]),
            }
            for (ws, project), size in projects.most_common(20)
        ],
        "note": "First occurrence owns shared blocks. Repeated references are not reclaimable space.",
    }
