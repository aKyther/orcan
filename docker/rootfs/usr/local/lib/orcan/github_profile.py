"""Private, instance-scoped storage for the opted-in Linux gh profile."""

from __future__ import annotations

import json
import os
import signal
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager, suppress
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


def prepare(home: Path, *, create: bool = True) -> Path:
    fd = open_directory(home)
    try:
        if os.fstat(fd).st_uid != os.getuid():
            raise ValueError("The Orcan instance home must belong to this user")
        for component in ("auth", "github"):
            if create:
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


def profile_environment(path: Path) -> dict[str, str]:
    environment = dict(os.environ)
    for key in (
        "GH_TOKEN",
        "GITHUB_TOKEN",
        "GH_ENTERPRISE_TOKEN",
        "GITHUB_ENTERPRISE_TOKEN",
        "GH_HOST",
        "GH_REPO",
        "GH_DEBUG",
        "DEBUG",
        "GH_REFRESH_LOG_PATH",
        "GH_HTTP_UNIX_SOCKET",
        "ORCAN_GITHUB_FILE_PROFILE",
    ):
        environment.pop(key, None)
    environment["GH_CONFIG_DIR"] = str(path)
    # The pinned Linux gh uses Secret Service on the session bus. Explicitly
    # suppress session discovery and any access to that unrelated keyring.
    environment["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/dev/null"
    return environment


@contextmanager
def foreground_group(group: int):
    """Give an interactive gh its own foreground group without losing its tty."""
    parent = os.getpgrp()
    terminal = None
    for candidate in (0, 1, 2):
        try:
            if os.tcgetpgrp(candidate) == parent:
                terminal = candidate
                break
        except OSError:
            continue
    if terminal is not None:
        try:
            os.tcsetpgrp(terminal, group)
        except OSError:
            terminal = None
        else:
            # A prompt can try to read before the parent hands over the tty.
            with suppress(ProcessLookupError):
                os.killpg(group, signal.SIGCONT)
    try:
        yield terminal
    finally:
        if terminal is not None:
            restore_foreground(terminal, group, parent)


def set_foreground(terminal: int, group: int) -> None:
    # Restoring the terminal from a background wrapper would otherwise stop
    # the wrapper with SIGTTOU before it can return control to the shell.
    mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTTOU})
    try:
        with suppress(OSError):
            os.tcsetpgrp(terminal, group)
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, mask)


def restore_foreground(terminal: int, child: int, parent: int) -> None:
    with suppress(OSError):
        if os.tcgetpgrp(terminal) == child:
            set_foreground(terminal, parent)


def suspend_with_child(terminal: int, child: int) -> None:
    parent = os.getpgrp()
    restore_foreground(terminal, child, parent)
    os.kill(os.getpid(), signal.SIGSTOP)
    # fg transfers the tty to the wrapper. bg leaves it with the shell.
    with suppress(OSError):
        if os.tcgetpgrp(terminal) == parent:
            set_foreground(terminal, child)
    with suppress(ProcessLookupError):
        os.killpg(child, signal.SIGCONT)


def stop_group(process: subprocess.Popen, signum: int) -> None:
    """Signal only the child's group, including Git and SSH subprocesses."""
    with suppress(ProcessLookupError):
        os.killpg(process.pid, signum)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            process.poll()
            os.killpg(process.pid, 0)
            time.sleep(0.05)
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def launch(executable: str, arguments: list[str], path: Path) -> int:
    environment = profile_environment(path)
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="orcan-gh-git-") as directory:
        # gh auth/setup-git can write a global helper pointing to its own
        # executable, which could later run outside this profile environment.
        for key in ("GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT"):
            environment.pop(key, None)
        environment["GIT_CONFIG_NOSYSTEM"] = "1"
        environment["GIT_CONFIG_GLOBAL"] = str(Path(directory) / "config")
        interrupted = 0

        def request_stop(signum, _frame):
            nonlocal interrupted
            interrupted = signum

        handlers = {
            signum: signal.signal(signum, request_stop)
            for signum in (signal.SIGTERM, signal.SIGINT)
        }
        # Older Linux hosts may still use Python 3.10. The CLI launches
        # from a single-threaded interpreter in either version.
        group_options = (
            {"process_group": 0}
            if sys.version_info >= (3, 11)
            else {"preexec_fn": os.setpgrp}
        )
        try:
            with (
                subprocess.Popen(
                    [executable, *arguments],
                    env=environment,
                    **group_options,
                ) as process,
                foreground_group(process.pid) as terminal,
            ):
                while not interrupted:
                    try:
                        status = process.wait(timeout=0.25)
                    except subprocess.TimeoutExpired:
                        if (
                            terminal is not None
                            and not interrupted
                            and os.waitid(
                                os.P_PID, process.pid, os.WSTOPPED | os.WNOHANG
                            )
                        ):
                            suspend_with_child(terminal, process.pid)
                        continue
                    if status < 0:
                        stop_group(process, -status)
                    return status if status >= 0 else 128 - status
                stop_group(process, interrupted)
                return 128 + interrupted
        finally:
            for signum, handler in handlers.items():
                signal.signal(signum, handler)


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
    if sys.argv[1] == "--run":
        path = Path(MOUNT)
        if not usable(path):
            raise SystemExit(
                "The private Orcan GitHub profile is unavailable or has unsafe permissions"
            )
        raise SystemExit(launch("/usr/local/libexec/orcan-gh", sys.argv[2:], path))
    try:
        print(json.dumps(overlay(Path(sys.argv[1]), sys.argv[2], sys.argv[3:])))
    except (OSError, ValueError) as error:
        raise SystemExit(f"GitHub profile unavailable: {error}") from None
