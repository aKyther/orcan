"""Read-only, event-time Git observations for explicitly scoped inbox tasks."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path

from orcan import workspaces

OID = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})")
EVENTS = ("created", "approved", "claimed", "completed")


def configured(root: Path, selector: str) -> tuple[str, Path]:
    """A task may select a configured project, never provide a command or cwd."""
    config = Path(os.environ.get("ORCAN_CONFIG") or workspaces.DEFAULT_CONFIG)
    if not config.is_file() or config.stat().st_size > 4 * 1024 * 1024:
        raise ValueError
    spaces = [
        ws
        for ws in workspaces.iter_workspaces(workspaces.load_config(config))
        if ws["root"] == str(root)
    ]
    if len(spaces) != 1 or not isinstance(selector, str) or not selector:
        raise ValueError
    matches = []
    for project in spaces[0]["projects"]:
        if not isinstance(project, dict) or not isinstance(project.get("path"), str):
            continue
        path = Path(project["path"])
        name = project.get("name") or path.name
        if selector in (name, path.name, str(path)):
            matches.append((name, path))
    if len(matches) != 1:
        raise ValueError
    name, path = matches[0]
    if not path.is_absolute() or path.resolve(strict=True) != path or (path / ".git").is_symlink():
        raise ValueError
    if not isinstance(name, str) or "/" in name or not name.isprintable():
        raise ValueError
    return name, path


def git(path: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(path), *args],
        env={
            "PATH": os.defpath,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_NO_LAZY_FETCH": "1",
            "GIT_ALLOW_PROTOCOL": "",
            "GIT_TERMINAL_PROMPT": "0",
        },
        stdin=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=0.6,
        text=True,
    ).removesuffix("\n")


def identity(path: Path) -> str:
    # A linked worktree's .git file can be redirected in place.
    local, common = git(
        path, "rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir"
    ).splitlines()
    digest = hashlib.sha256()
    for entry in (path / ".git", Path(local), Path(common)):
        resolved = entry.resolve(strict=True)
        info = resolved.stat()
        digest.update(f"{resolved}:{info.st_dev}:{info.st_ino}\0".encode())
    return digest.hexdigest()


def observe(root: Path, task: dict, event: str, commit: str | None = None) -> None:
    if event == "created":
        task.pop("git", None)
    saved = task.get("git")
    if commit is None and (not task.get("project") or (event != "created" and not saved)):
        return
    try:
        name, path = configured(root, task.get("project"))
        key = identity(path)
        if event != "created" and (
            not isinstance(saved, dict)
            or saved.get("checkout") != key
            or saved.get("project") != name
        ):
            raise ValueError
        top, revision = git(path, "rev-parse", "--show-toplevel", "HEAD").splitlines()
        if top != str(path) or not OID.fullmatch(revision):
            raise ValueError
        ref = git(path, "rev-parse", "--symbolic-full-name", "HEAD")
        if ref != "HEAD" and not ref.startswith("refs/heads/"):
            raise ValueError
        if commit is not None and (
            not OID.fullmatch(commit)
            or len(commit) != len(revision)
            or git(path, "cat-file", "-t", commit) != "commit"
        ):
            raise ValueError
        if git(path, "rev-parse", "--verify", ref) != revision or identity(path) != key:
            raise ValueError
        if event == "created":
            saved = task["git"] = {"project": name, "worktree": path.name, "checkout": key}
        saved[event] = {
            "revision": revision,
            "branch": ref.removeprefix("refs/heads/") if ref != "HEAD" else None,
        }
        if commit is not None:
            saved["result_commit"] = commit
    except (OSError, ValueError, TypeError, RuntimeError, subprocess.SubprocessError):
        if commit is not None:
            raise ValueError(
                "Expected a full commit ID in the original configured checkout"
            ) from None
