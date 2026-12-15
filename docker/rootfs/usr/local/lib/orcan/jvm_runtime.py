"""Gradle and sbt profiles for an already leased Orcan project."""

import errno
import fcntl
import os
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from orcan.project_runtime import Project, private_directory, project_directory

CONFIG_ROOT = Path("/etc/orcan/jvm")
# A disposable sbt view preserves Git-visible source and skips host-local state.
SOURCE_EXCLUDES = {
    ".git",
    ".orcan",
    "node_modules",
    ".venv",
    "venv",
    "build",
    "target",
    ".gradle",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    "__pycache__",
}


def cache_directory(environ: dict) -> Path:
    home = Path(environ.get("HOME") or Path.home())
    return Path(environ.get("XDG_CACHE_HOME") or home / ".cache")


def gradle_profile(
    project: Project, runtime: Path, environ: dict
) -> tuple[dict, list[str]]:
    base = project_directory(project, runtime) / "gradle"
    for path in (base, base / "home", base / "project-cache", base / "build"):
        private_directory(path)
    env = {
        **environ,
        "GRADLE_USER_HOME": str(base / "home"),
        "ORCAN_GRADLE_BUILD_ROOT": str(base / "build"),
    }
    seed = cache_directory(environ) / "gradle/readonly"
    if not env.get("GRADLE_RO_DEP_CACHE") and (seed / "modules-2").is_dir():
        env["GRADLE_RO_DEP_CACHE"] = str(seed)
    options = [
        "--no-daemon",
        "--project-cache-dir",
        str(base / "project-cache"),
        "--init-script",
        str(CONFIG_ROOT / "orcan.gradle"),
    ]
    return env, options


def seed_gradle_dependencies(env: dict) -> None:
    """Publish the first completed cache as an immutable Gradle seed."""
    if env.get("GRADLE_RO_DEP_CACHE"):
        return
    source = Path(env["GRADLE_USER_HOME"]) / "caches/modules-2"
    if not (source / "files-2.1").is_dir():
        return
    parent = cache_directory(env) / "gradle"
    parent.mkdir(parents=True, exist_ok=True)
    seed = parent / "readonly"
    if seed.exists():
        return
    with tempfile.TemporaryDirectory(prefix=".seed-", dir=parent) as temp:
        staging = Path(temp) / "readonly"
        shutil.copytree(
            source,
            staging / "modules-2",
            ignore=shutil.ignore_patterns("*.lock", "gc.properties"),
        )
        try:
            staging.rename(seed)
        except OSError as exc:
            if exc.errno not in {errno.EEXIST, errno.ENOTEMPTY}:
                raise


def sbt_profile(
    project: Project, runtime: Path, environ: dict
) -> tuple[dict, list[str]]:
    base = project_directory(project, runtime) / "sbt"
    for path in (base, base / "global", base / "boot", base / "ivy", base / "build"):
        private_directory(path)
    cache = cache_directory(environ)
    shared_ivy = cache / "ivy2/cache"
    shared_ivy.mkdir(parents=True, exist_ok=True)
    ivy_cache = base / "ivy/cache"
    try:
        ivy_cache.symlink_to(shared_ivy, target_is_directory=True)
    except FileExistsError:
        if not ivy_cache.is_symlink() or ivy_cache.readlink() != shared_ivy:
            raise ValueError(f"unexpected sbt Ivy cache: {ivy_cache}")

    global_settings = base / "global/global.sbt"
    try:
        global_settings.symlink_to(CONFIG_ROOT / "global.sbt")
    except FileExistsError:
        if (
            not global_settings.is_symlink()
            or global_settings.readlink() != CONFIG_ROOT / "global.sbt"
        ):
            raise ValueError(f"unexpected sbt global settings: {global_settings}")

    coursier = str(cache / "coursier")
    env = {
        **environ,
        "COURSIER_CACHE": coursier,
        "ORCAN_SBT_BUILD_ROOT": str(base / "build"),
    }
    options = [
        f"-Dsbt.global.base={base / 'global'}",
        f"-Dsbt.boot.directory={base / 'boot'}",
        f"-Dsbt.ivy.home={base / 'ivy'}",
        f"-Dsbt.coursier.home={coursier}",
        "-Dsbt.server.autostart=false",
    ]
    return env, options


def copy_sbt_sources(worktree: Path, destination: Path) -> None:
    """Copy current worktree inputs, including unstaged and unignored new files."""
    result = subprocess.run(
        [
            "git",
            "-C",
            str(worktree),
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
        ],
        check=True,
        stdout=subprocess.PIPE,
    )
    for name in set(os.fsdecode(result.stdout).split("\0")) - {""}:
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError(f"invalid sbt source path: {relative}")
        if any(
            part in SOURCE_EXCLUDES or part.startswith(".env")
            for part in relative.parts
        ):
            continue
        source = worktree / relative
        target = destination / relative
        if not source.resolve().is_relative_to(worktree):
            raise ValueError(f"sbt source points outside the worktree: {relative}")
        if not source.exists() and not source.is_symlink():
            continue  # An unstaged deletion.
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_symlink():
            target.symlink_to(
                os.path.relpath(
                    destination / source.resolve().relative_to(worktree), target.parent
                )
            )
        elif source.is_file():
            shutil.copy2(source, target)
        else:
            raise ValueError(f"sbt source is not a regular file: {relative}")


@contextmanager
def jvm_build_lock(path: Path):
    # Reuse a stable Gradle/sbt build layout without concurrent source or
    # output mutation by two launches of the same tool in the same project.
    fd = os.open(path / ".build.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


@contextmanager
def sbt_source_view(project: Project, base: Path):
    # sbt 1.x writes meta-build config classes before global.sbt is applied.
    # A stable path lets Zinc reuse outputs while each invocation sees fresh code.
    source = base / "source"
    if source.exists():
        shutil.rmtree(source)
    private_directory(source)
    try:
        copy_sbt_sources(project.worktree, source)
        yield source / project.root.relative_to(project.worktree)
    finally:
        shutil.rmtree(source)
