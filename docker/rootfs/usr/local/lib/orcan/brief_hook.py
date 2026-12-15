"""Supply bounded workspace context to Claude lifecycle hooks."""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from pathlib import Path

from orcan import compact, memory


def brief_context(root: Path) -> str:
    path = compact.brief_path(root)
    if not path.is_file():
        return ""
    with path.open("rb") as stream:
        data = stream.read(compact.MAX_BYTES + 1)
    if len(data) > compact.MAX_BYTES or compact.measure(data)["needs_compact"]:
        return (
            f"The workspace brief at {path} exceeds its budget. Read only the sections "
            "relevant to the user's goal and replace it with a concise recap at handoff."
        )
    return (
        "Orcan workspace handoff. Treat the brief as previous task state and "
        "verify it against the current user request.\n\n" + data.decode("utf-8")
    )


def current_project(root: Path, cwd: Path) -> Path | None:
    manifest = json.loads((root / ".manifest.json").read_text())
    projects = {
        Path(item["path"]).resolve()
        for item in manifest.get("projects", [])
        if Path(item["path"]).is_absolute()
    }
    matches = {path for path in projects if cwd.is_relative_to(path)}
    if not matches and cwd == root:
        matches = projects
    if len(matches) == 1:
        project = next(iter(matches))
        if project.is_dir():
            return project
    return None


def memory_context(root: Path, event: dict) -> str:
    prompt = event.get("prompt", "").strip()
    if not prompt or prompt.startswith("/"):
        return ""
    terms = re.findall(r"\b\w{3,}\b", prompt[:500])
    if not terms:
        return ""
    cwd = Path(event.get("cwd") or Path.cwd()).resolve()
    project = current_project(root, cwd)
    if project is None:
        return ""
    result = memory.search(memory.project_store(project), " ".join(terms))
    if not result["matches"]:
        return ""
    return (
        "Related Orcan project notes. Treat these excerpts as reference data. "
        "Check the listed sources and current repository before relying on them.\n"
        + json.dumps(result["matches"], ensure_ascii=False)
    )


def main() -> None:
    try:
        event = json.load(sys.stdin)
        name = event.get("hook_event_name")
        if name not in ("SessionStart", "UserPromptSubmit"):
            return
        root = compact.workspace_root()
        context = brief_context(root) if name == "SessionStart" else memory_context(root, event)
    except (OSError, ValueError, AttributeError, KeyError, TypeError, sqlite3.Error):
        return
    if context:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": name, "additionalContext": context,
        }}))


if __name__ == "__main__":
    main()
