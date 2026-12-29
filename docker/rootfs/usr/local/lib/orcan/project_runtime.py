"""Resolve and lease container-local tool state for configured projects."""

from __future__ import annotations

import fcntl
import hashlib
import os
import re
import shlex
import shutil
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple

from orcan.workspaces import iter_workspaces

PROJECT_MARKERS = {
    "python": ("pyproject.toml",),
    "gradle": ("settings.gradle", "settings.gradle.kts", "gradlew"),
    "sbt": ("build.sbt", "project/build.properties"),
    "rust": ("Cargo.toml",),
}

RUNTIME_ROOT = Path("/var/lib/orcan/runtime")
IMAGE_PYTHON_CACHE = "/var/lib/orcan/pycache"
SHELL_PYTHON_CACHE = "/var/lib/orcan/user-pycache"
SYSTEM_RUSTUP_HOME = Path("/usr/local/rustup")
WORKSPACE_ID = re.compile(r"[0-9a-f]{64}")


def workspace_id(name: str) -> str:
    return hashlib.sha256(os.fsencode(name)).hexdigest()


class Project(NamedTuple):
    workspace: str
    worktree: Path
    root: Path

    @property
    def runtime_path(self) -> Path:
        identity = hashlib.sha256(
            os.fsencode(self.worktree) + b"\0" + os.fsencode(self.root)
        ).hexdigest()
        return Path(workspace_id(self.workspace)) / identity


def resolve_project(
    config: dict,
    directory: Path,
    workspace: str = "",
    logical_directory: str = "",
    ecosystem: str = "python",
) -> Project | None:
    directory = directory.resolve(strict=True)
    matches = []
    for ws in iter_workspaces(config):
        candidates = [
            Path(item["path"]).resolve()
            for item in ws["projects"]
            if isinstance(item, dict)
            and item.get("path")
            and Path(item["path"]).is_absolute()
        ]
        matches.extend(
            (ws, path) for path in candidates if directory.is_relative_to(path)
        )
    if not matches:
        return None

    # Session context wins over a project registered in several workspaces.
    # A logical workspace symlink also disambiguates shells entered without tmux.
    preferred = [match for match in matches if match[0]["name"] == workspace]
    if not preferred and logical_directory and Path(logical_directory).is_absolute():
        logical = Path(logical_directory)
        if logical.resolve() == directory:
            preferred = [
                match
                for match in matches
                if match[0]["root"] and logical.is_relative_to(match[0]["root"])
            ]
    matches = preferred or matches
    if len({ws["name"] for ws, _ in matches}) != 1:
        raise ValueError(
            "project belongs to several workspaces; enter the intended workspace"
        )

    ws, worktree = max(matches, key=lambda match: len(match[1].parts))
    root = directory
    standalone_gradle = None
    while True:
        if any((root / marker).is_file() for marker in PROJECT_MARKERS[ecosystem]):
            break
        if (
            ecosystem == "gradle"
            and standalone_gradle is None
            and any(
                (root / marker).is_file()
                for marker in ("build.gradle", "build.gradle.kts")
            )
        ):
            standalone_gradle = root
        if root == worktree:
            root = standalone_gradle or worktree
            break
        root = root.parent
    return Project(ws["name"], worktree, root)


def private_directory(path: Path) -> None:
    path.mkdir(mode=0o700, exist_ok=True)
    if path.is_symlink() or not path.is_dir() or path.stat().st_uid != os.getuid():
        raise ValueError(f"unsafe Orcan runtime directory: {path}")


@contextmanager
def workspace_lease(runtime: Path, identity: str, *, exclusive: bool = False):
    private_directory(runtime)
    private_directory(runtime / ".leases")
    # Keep lease inodes outside the directory being reclaimed. Removing a
    # locked file would let a simultaneous opener lock a different inode.
    fd = os.open(
        runtime / ".leases" / identity,
        os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW,
        0o600,
    )
    try:
        mode = fcntl.LOCK_EX | fcntl.LOCK_NB if exclusive else fcntl.LOCK_SH
        fcntl.flock(fd, mode)
        yield fd
    finally:
        os.close(fd)


def project_directory(project: Project, runtime: Path) -> Path:
    path = runtime / project.runtime_path
    private_directory(path.parent)
    private_directory(path)
    return path


def project_environment(project: Project, runtime: Path, environ: dict) -> dict:
    path = project_directory(project, runtime)
    for directory in (path / "python", path / "cache"):
        private_directory(directory)
    cache = path / "cache"
    env = dict(environ)
    flag = env.get("PYTHONDONTWRITEBYTECODE", "")
    bytecode_enabled = not flag or re.fullmatch(r"[ \t\n\r\v\f]*[+-]?0+", flag) is not None
    if bytecode_enabled and env.get("PYTHONPYCACHEPREFIX") in (
        None, "", IMAGE_PYTHON_CACHE, SHELL_PYTHON_CACHE
    ):
        bytecode = cache / "pycache"
        private_directory(bytecode)
        env["PYTHONPYCACHEPREFIX"] = str(bytecode)
    env.update(
        UV_PROJECT_ENVIRONMENT=str(path / "python/venv"),
        UV_LINK_MODE="copy",
        RUFF_CACHE_DIR=str(cache / "ruff"),
        MYPY_CACHE_DIR=str(cache / "mypy"),
    )
    # Pytest allocates numbered temporary dirs under TMPDIR for independent runs.
    private_directory(path / "tmp")
    env["TMPDIR"] = str(path / "tmp")
    addopts = shlex.split(
        env.get("ORCAN_PYTEST_ORIGINAL_ADDOPTS", env.get("PYTEST_ADDOPTS", ""))
    )
    env["ORCAN_PYTEST_ORIGINAL_ADDOPTS"] = shlex.join(addopts)
    env["PYTEST_ADDOPTS"] = shlex.join(
        [*addopts, "-o", f"cache_dir={cache / 'pytest'}"]
    )
    return env


def rust_cache_environment(environ: dict) -> dict:
    home = Path(environ.get("HOME") or Path.home())
    cache = Path(environ.get("XDG_CACHE_HOME") or home / ".cache")
    rustup_home = environ.get("RUSTUP_HOME")
    if not rustup_home or Path(rustup_home) == SYSTEM_RUSTUP_HOME:
        rustup_home = str(
            SYSTEM_RUSTUP_HOME
            if (SYSTEM_RUSTUP_HOME / "toolchains").is_dir()
            else cache / "rustup"
        )
    return {
        **environ,
        "CARGO_HOME": environ.get("CARGO_HOME") or str(cache / "cargo"),
        "RUSTUP_HOME": rustup_home,
    }


def rust_project_environment(project: Project, runtime: Path, environ: dict) -> dict:
    base = project_directory(project, runtime) / "rust"
    private_directory(base)
    target = base / "target"
    private_directory(target)
    return {
        **rust_cache_environment(environ),
        "CARGO_TARGET_DIR": str(target),
        "CARGO_BUILD_BUILD_DIR": str(target),
    }


def cargo_workspace_project(project: Project, command: list[str], env: dict) -> Project:
    """Let Cargo identify workspace membership without running build scripts."""
    manifest = project.root / "Cargo.toml"
    if not manifest.is_file():
        return project
    result = subprocess.run(
        [
            *command,
            "locate-project",
            "--workspace",
            "--message-format",
            "plain",
            "--manifest-path",
            str(manifest),
        ],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
        env=env,
    )
    root = Path(result.stdout.strip()).resolve(strict=True).parent
    if not root.is_relative_to(project.worktree):
        raise ValueError(f"Cargo workspace is outside the configured worktree: {root}")
    return Project(project.workspace, project.worktree, root)


def tmux_workspace_ids(
    *, deadline: float | None = None, unmarked: set[str] | None = None
) -> set[str]:
    """Include detached sessions. An unexpected tmux failure aborts cleanup."""

    def timeout():
        if deadline is None:
            return 5
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        return min(5, remaining)

    env = {**os.environ, "LC_ALL": "C"}
    # The optional planning probe must preserve Unicode even in a C locale.
    tmux = ["tmux", "-u", "-N"] if unmarked is not None else ["tmux"]
    result = subprocess.run(
        [*tmux, "list-sessions", "-F", "#{session_id}|#{session_name}"],
        check=False,
        capture_output=True,
        text=True,
        env=env,
        timeout=timeout(),
    )
    if result.returncode:
        error = result.stderr.strip()
        if error.startswith(("no server running on ", "no sessions")) or (
            error.startswith(("error connecting to ", "failed to connect to server:"))
            and "(No such file or directory)" in error
        ):
            return set()
        result.check_returncode()

    active = set()
    for line in result.stdout.splitlines():
        session, separator, name = line.partition("|")
        if not separator or not session.startswith("$") or not name:
            raise ValueError("invalid tmux session listing")
        active.add(workspace_id(name))
        marker = subprocess.run(
            [*tmux, "show-environment", "-t", session, "ORCAN_WORKSPACE_NAME"],
            check=False,
            capture_output=True,
            text=True,
            env=env,
            timeout=timeout(),
        )
        key, separator, label = marker.stdout.rstrip("\n").partition("=")
        if (
            marker.returncode and "unknown variable: ORCAN_WORKSPACE_NAME" in marker.stderr
        ) or (not marker.returncode and key == "-ORCAN_WORKSPACE_NAME"):
            if unmarked is not None:
                unmarked.add(name)
            continue
        marker.check_returncode()
        if key != "ORCAN_WORKSPACE_NAME" or not separator or not label:
            raise ValueError("invalid tmux workspace marker")
        active.add(workspace_id(label))
    return active


def clean_removed_workspaces(config: dict, runtime: Path = RUNTIME_ROOT) -> list[str]:
    if not runtime.exists():
        return []
    private_directory(runtime)
    configured = {workspace_id(ws["name"]) for ws in iter_workspaces(config)}
    removed = []
    for path in sorted(runtime.iterdir()):
        if (
            not WORKSPACE_ID.fullmatch(path.name)
            or path.name in configured
            or path.is_symlink()
            or not path.is_dir()
        ):
            continue
        try:
            with workspace_lease(runtime, path.name, exclusive=True):
                if path.name in tmux_workspace_ids():
                    continue
                shutil.rmtree(path)
                removed.append(path.name)
        except BlockingIOError:
            continue
    return removed
