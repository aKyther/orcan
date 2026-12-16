"""Resolve a tmux window name to a bounded role profile."""
from __future__ import annotations

import fcntl
import json
import os
import re
import stat
import subprocess
from contextlib import contextmanager
from pathlib import Path

BUILTINS = ("coder", "reviewer", "assistant", "documenter")
UNASSIGNED = "scratch"
BUILTIN_ROOT = Path(__file__).resolve().parents[4] / "opt/orcan/roles"
ROLE_ID = re.compile(r"[a-z][a-z0-9-]{0,63}")
WINDOW_ID = re.compile(r"@[0-9]+")
PANE_ID = re.compile(r"%[0-9]+")
MAX_BYTES = 16_384
MAX_CUSTOM_ROLES = 64
INSTRUCTION_PREFIX = (
    "This Orcan role guides the assigned task within the user's authorization "
    "and the repository's instructions.\n\n"
)


def validate_profile(text: str) -> str:
    if (
        not text.strip()
        or len(text.encode("utf-8")) > MAX_BYTES
        or any(ord(char) < 32 and char not in "\n\r\t" for char in text)
    ):
        raise ValueError("empty, oversized or malformed role profile")
    return text


def read_profile(directory: int, name: str) -> str:
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(name, flags, dir_fd=directory), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("role profile must be a regular file")
        return validate_profile(stream.read(MAX_BYTES + 1).decode("utf-8"))


def custom_profiles(root: Path) -> dict[str, str | None]:
    """Capture overrides without following links or retaining invalid content."""
    try:
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return {}
    except OSError as error:
        raise ValueError("roles must be a readable directory, without symlinks") from error
    try:
        names = sorted(
            name for name in os.listdir(directory)
            if name.endswith(".md") and name[:-3] != UNASSIGNED and ROLE_ID.fullmatch(name[:-3])
        )
        if len(names) > MAX_CUSTOM_ROLES:
            raise ValueError(f"roles supports at most {MAX_CUSTOM_ROLES} profiles")
        profiles = {}
        for name in names:
            try:
                profiles[name[:-3]] = read_profile(directory, name)
            except (OSError, ValueError):
                profiles[name[:-3]] = None
        return profiles
    finally:
        os.close(directory)


def profiles_from_runtime(runtime: dict) -> dict[str, str | None]:
    profiles = runtime.get("tab_roles", {}) if isinstance(runtime, dict) else None
    if not isinstance(profiles, dict):
        raise TypeError("invalid runtime role configuration")
    valid = {}
    for key, text in profiles.items():
        if key != UNASSIGNED and ROLE_ID.fullmatch(key):
            try:
                valid[key] = validate_profile(text) if isinstance(text, str) else None
            except ValueError:
                valid[key] = None
    return valid


def runtime_profiles(config_path: str | None = None) -> dict[str, str | None]:
    path = Path(config_path or os.environ.get("ORCAN_CONFIG") or "/etc/orcan/config.json")
    try:
        return profiles_from_runtime(json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return {}


def role_id(name: str, custom: dict[str, str | None]) -> str | None:
    if name == UNASSIGNED:
        return None
    if name in custom or name in BUILTINS:
        return name
    base = re.sub(r"-[0-9]+$", "", name)
    if base != name and base != UNASSIGNED and (base in custom or base in BUILTINS):
        return base
    return None


def load_profile(identifier: str, custom: dict[str, str | None]) -> str:
    if identifier in custom:
        text = custom[identifier]
        if not isinstance(text, str):
            raise ValueError("invalid custom role profile")
        return validate_profile(text)
    if identifier not in BUILTINS:
        raise ValueError("unknown role profile")
    directory = os.open(BUILTIN_ROOT, os.O_RDONLY | os.O_DIRECTORY)
    try:
        return read_profile(directory, identifier + ".md")
    finally:
        os.close(directory)


def tmux(*args: str, socket: str | None = None) -> str:
    command = ["tmux", "-S", socket] if socket else ["tmux"]
    return subprocess.check_output(
        [*command, *args], stderr=subprocess.DEVNULL, text=True, timeout=3,
    ).removesuffix("\n")


def role_window_name(target: str, socket: str | None = None) -> str:
    automatic, _, name = tmux(
        "display-message", "-p", "-t", target,
        "#{automatic-rename}\t#{window_name}", socket=socket,
    ).partition("\t")
    # A running command (including the adapter itself) can change an
    # automatic window name. Only an explicitly named window assigns a role.
    return name if automatic == "0" else ""


def update_window(target: str, custom: dict[str, str | None], socket: str | None = None) -> str | None:
    name = role_window_name(target, socket)
    role = role_id(name, custom)
    known = set(custom) | set(BUILTINS)
    invalid = {name for name, text in custom.items() if text is None}
    if role and role not in invalid:
        # A matched name contains only the ASCII role id and optional digits.
        # Compare inside tmux before writing, so a delayed hook cannot win.
        condition = f"#{{&&:#{{!:#{{automatic-rename}}}},#{{==:#{{window_name}},{name}}}}}"
        command = (
            f"set-option -w -t {target} @orcan_role {role} ; "
            f"set-option -w -t {target} @orcan_role_window {name}"
        )
    else:
        valid = known - invalid

        def match(identifiers: set[str], suffix: str) -> str:
            if not identifiers:
                return "0"
            alternatives = "|".join(sorted(identifiers))
            return f"#{{m/r:^({alternatives}){suffix}$,#{{window_name}}}}"

        exact = match(valid, "")
        blocked = match(invalid, "")
        fallback = match(valid, "-[0-9]+")
        named_role = f"#{{||:{exact},#{{&&:#{{!:{blocked}}},{fallback}}}}}"
        condition = f"#{{||:#{{automatic-rename}},#{{!:{named_role}}}}}"
        command = (
            f"set-option -wqu -t {target} @orcan_role ; "
            f"set-option -wqu -t {target} @orcan_role_window"
        )
    tmux("if-shell", "-F", "-t", target, condition, command, socket=socket)
    return role


@contextmanager
def role_update_lock(socket: str):
    endpoint = Path(socket).resolve()
    lock = endpoint.with_name(endpoint.name + ".orcan-roles.lock")
    fd = os.open(lock, os.O_CREAT | os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("tmux role lock must be a regular file")
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def refresh_window_roles(
    target: str | None = None, socket: str | None = None, config_path: str | None = None,
) -> None:
    try:
        socket = socket or tmux("display-message", "-p", "#{socket_path}")
    except subprocess.CalledProcessError:
        return  # There may be no running server.
    if not socket:
        return
    with role_update_lock(socket):
        # Read after taking the lock. A delayed hook cannot replay a snapshot
        # taken before a later reconciliation already cleared its labels.
        custom = runtime_profiles(config_path)
        try:
            windows = [target] if target else tmux(
                "list-windows", "-a", "-F", "#{window_id}", socket=socket,
            ).splitlines()
        except subprocess.CalledProcessError:
            return
        for window in dict.fromkeys(windows):
            if WINDOW_ID.fullmatch(window):
                try:
                    update_window(window, custom, socket)
                except subprocess.CalledProcessError:
                    continue  # The window may have disappeared during refresh.
