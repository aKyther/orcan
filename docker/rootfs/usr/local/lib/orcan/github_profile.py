"""Private, instance-scoped storage for the opted-in Linux gh profile."""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

MOUNT = "/run/orcan/github-profile"


def host_path(home: Path) -> Path:
    return home.absolute() / "auth" / "github"


def open_directory(path: Path) -> int:
    """Open directories without following links in any path component."""
    if ".." in path.parts:
        raise ValueError("GitHub profile path cannot contain parent traversals")
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for component in path.absolute().parts[1:]:
            next_fd = os.open(
                component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd
            )
            os.close(fd)
            fd = next_fd
        return fd
    except BaseException:
        os.close(fd)
        raise


def check_directory(fd: int) -> None:
    metadata = os.fstat(fd)
    if metadata.st_uid != os.getuid() or stat.S_IMODE(metadata.st_mode) != 0o700:
        raise ValueError(
            "GitHub profile directories must be owned by this user and mode 0700"
        )


def check_files(fd: int) -> None:
    for name in ("config.yml", "hosts.yml"):
        try:
            metadata = os.stat(name, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            continue
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or stat.S_IMODE(metadata.st_mode) != 0o600
            or metadata.st_nlink != 1
        ):
            raise ValueError(
                "GitHub profile files must be private regular files (mode 0600)"
            )


def prepare(home: Path) -> Path:
    fd = open_directory(home)
    try:
        if os.fstat(fd).st_uid != os.getuid():
            raise ValueError("The Orcan instance home must belong to this user")
        for component in ("auth", "github"):
            try:
                os.mkdir(component, 0o700, dir_fd=fd)
            except FileExistsError:
                pass
            next_fd = os.open(
                component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd
            )
            os.close(fd)
            fd = next_fd
            check_directory(fd)
        check_files(fd)
    finally:
        os.close(fd)
    return host_path(home)


def usable(path: Path) -> bool:
    try:
        fd = open_directory(path)
        try:
            check_directory(fd)
            check_files(fd)
            return True
        finally:
            os.close(fd)
    except (OSError, ValueError):
        return False


def overlay(home: Path, runtime: str, mounted_roots: list[str]) -> dict:
    if runtime:
        config = json.loads(Path(runtime).read_text(encoding="utf-8"))
        mounted_roots.extend(
            project["path"]
            for workspace in config.get("workspaces", [])
            for project in workspace.get("projects", [])
        )
    location = host_path(home).resolve()
    if any(
        location.is_relative_to(Path(root).resolve()) for root in mounted_roots if root
    ):
        raise ValueError("The GitHub profile must be outside other Orcan mounts")
    source = prepare(home)
    environment = dict.fromkeys(
        (
            "GH_TOKEN",
            "GITHUB_TOKEN",
            "GH_ENTERPRISE_TOKEN",
            "GITHUB_ENTERPRISE_TOKEN",
            "GH_HOST",
            "GH_REPO",
            "GH_CONFIG_DIR",
        ),
        "",
    )
    environment.update(ORCAN_GITHUB_ENABLED="1", ORCAN_GITHUB_FILE_PROFILE="1")
    return {
        "services": {
            "orcan": {
                "environment": environment,
                "volumes": [
                    {
                        "type": "bind",
                        "source": str(source).replace("$", "$$"),
                        "target": MOUNT,
                        "bind": {"create_host_path": False},
                    }
                ],
            }
        }
    }


if __name__ == "__main__":
    if sys.argv[1] == "--check":
        raise SystemExit(0 if usable(Path(sys.argv[2])) else 1)
    try:
        print(json.dumps(overlay(Path(sys.argv[1]), sys.argv[2], sys.argv[3:])))
    except (OSError, ValueError) as error:
        raise SystemExit(f"GitHub profile unavailable: {error}") from None
