"""Add the current Orcan tab role to a fresh interactive agent session."""
from __future__ import annotations

import contextlib
import json
import os
import selectors
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from orcan.publication import PUBLICATION
from orcan.tab_roles import (
    INSTRUCTION_PREFIX,
    PANE_ID,
    load_profile,
    role_id,
    role_window_name,
    runtime_profiles,
)

CODEX_COMMANDS = {
    "agents", "exec", "e", "review", "login", "logout", "mcp", "plugin", "app-server",
    "remote-control", "completion", "update", "doctor", "sandbox", "debug", "resume", "queue",
    "archive", "delete", "migrate-rollouts", "migrate-nfs-db", "unarchive", "fork", "exec-server",
    "features", "help",
}
CLAUDE_COMMANDS = {
    "accept-program", "agents", "attach", "auth", "auto-mode", "doctor", "gateway", "import",
    "install", "logs", "mcp", "plugin", "plugins", "purge", "respawn", "rm", "setup-token",
    "stop", "kill", "update", "upgrade", "help",
}
CODEX_VALUES = {
    "-c": "--config", "--config": "--config", "--enable": "--enable", "--disable": "--disable",
    "-C": "--cd", "--cd": "--cd", "-m": "--model", "--model": "--model",
    "-s": "--sandbox", "--sandbox": "--sandbox", "-a": "--ask-for-approval",
    "--ask-for-approval": "--ask-for-approval", "--add-dir": "--add-dir",
}
CODEX_SWITCHES = {"--no-alt-screen", "--search", "--strict-config", "--oss", "--full-auto",
                  "--dangerously-bypass-approvals-and-sandbox", "--dangerously-bypass-hook-trust", "--yolo"}
CLAUDE_VALUES = {
    "--model", "--permission-mode", "--settings", "--setting-sources",
    "--system-prompt", "--system-prompt-file", "--append-system-prompt", "--agent",
    "--session-id", "--name", "--max-thinking-tokens", "--effort",
}
CLAUDE_SWITCHES = {
    "--debug", "--verbose", "--bare", "--dangerously-skip-permissions",
    "--allow-dangerously-skip-permissions", "--no-session-persistence",
}


def launch_options(
    client: str, args: list[str]
) -> tuple[int, list[str], Path, list[str]] | None:
    """Recognize local interactive invocations, leaving other CLI modes alone."""
    commands = CODEX_COMMANDS if client == "codex" else CLAUDE_COMMANDS
    values = CODEX_VALUES if client == "codex" else dict.fromkeys(CLAUDE_VALUES)
    switches = CODEX_SWITCHES if client == "codex" else CLAUDE_SWITCHES
    args = args.copy()
    probe_args = []
    cwd = Path.cwd()
    positionals = 0
    index = 0
    while index < len(args):
        arg = args[index]
        index += 1
        if arg == "--":
            return (
                (index - 1, probe_args, cwd, args)
                if positionals + len(args) - index <= 1
                else None
            )
        if not arg.startswith("-"):
            if positionals or arg in commands:
                return None
            positionals += 1
            continue
        if client == "claude" and arg == "--dangerous":
            arg = args[index - 1] = "--dangerously-skip-permissions"
        flag, separator, value = arg.partition("=")
        if arg in switches:
            if arg == "--strict-config":
                probe_args.append(arg)
            continue
        if flag not in values:
            return None
        if not separator:
            if index == len(args) or args[index].startswith("-"):
                return None
            value = args[index]
            index += 1
        if client == "codex":
            option = values[flag]
            if option in ("--config", "--enable", "--disable"):
                probe_args.extend((option, value))
            elif option == "--cd":
                cwd = (cwd / value).resolve()
    return len(args), probe_args, cwd, args


def codex_config(program: str, args: list[str], cwd: Path, *, check_requirements=False):
    """Resolve Codex settings without launching an agent turn."""
    requests = (
        {
            "id": 0,
            "method": "initialize",
            "params": {"clientInfo": {"name": "orcan", "version": "1"}},
        },
        {"method": "initialized"},
        {"id": 1, "method": "config/read", "params": {"includeLayers": False}},
    )
    if check_requirements:
        requests += ({"id": 2, "method": "configRequirements/read"},)
    with subprocess.Popen(
        [program, *args, "app-server", "--listen", "stdio://"],
        cwd=cwd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    ) as process:
        try:
            assert process.stdin is not None and process.stdout is not None
            process.stdin.write(
                b"".join(json.dumps(item).encode() + b"\n" for item in requests)
            )
            process.stdin.flush()
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                deadline = time.monotonic() + 5
                pending = b""
                consumed = 0
                config = None
                unmanaged = not check_requirements
                while (
                    remaining := deadline - time.monotonic()
                ) > 0 and selector.select(remaining):
                    chunk = os.read(process.stdout.fileno(), 65536)
                    consumed += len(chunk)
                    if not chunk or consumed > 4 * 1024 * 1024:
                        break
                    lines = (pending + chunk).split(b"\n")
                    pending = lines.pop()
                    for line in lines:
                        response = json.loads(line)
                        if not isinstance(response, dict):
                            continue
                        result = response.get("result")
                        if not isinstance(result, dict):
                            continue
                        if response.get("id") == 1:
                            config = result.get("config")
                        elif response.get("id") == 2:
                            unmanaged = (
                                "requirements" in result
                                and result["requirements"] is None
                            )
                            if not unmanaged:
                                raise ValueError("Codex has managed requirements")
                        if isinstance(config, dict) and unmanaged:
                            return config
        finally:
            # The npm Codex launcher runs the native app server as a child.
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
    raise ValueError("Could not read effective Codex configuration")


def codex_instructions(program: str, args: list[str], cwd: Path) -> str:
    config = codex_config(program, args, cwd)
    if "developer_instructions" not in config:
        raise ValueError("Codex did not expose developer instructions")
    previous = config["developer_instructions"]
    if previous is not None and not isinstance(previous, str):
        raise ValueError("Codex returned invalid developer instructions")
    return previous or ""


def role_arguments(client: str, text: str, previous: str = "") -> list[str]:
    instructions = INSTRUCTION_PREFIX + text
    if PUBLICATION not in text:
        instructions += "\n\n" + PUBLICATION
    if client == "claude":
        fd = os.memfd_create("orcan-role")
        try:
            with os.fdopen(fd, "wb", closefd=False) as profile:
                profile.write(instructions.encode())
            os.lseek(fd, 0, os.SEEK_SET)
            os.set_inheritable(fd, True)
        except OSError:
            os.close(fd)
            raise
        return ["--append-system-prompt-file", f"/proc/self/fd/{fd}"]
    combined = previous + "\n\n" + instructions if previous else instructions
    # Codex's config parser expects a TOML basic string. JSON escapes are a
    # subset here, with DEL also escaped explicitly.
    value = json.dumps(combined, ensure_ascii=False).replace("\x7f", "\\u007f")
    if len(value.encode()) > 64 * 1024:
        raise ValueError("Codex developer instructions exceed the launch limit")
    return ["--config", "developer_instructions=" + value]


def main(client: str, args: list[str]) -> None:
    program = shutil.which(client)
    if not program:
        print(f"Orcan: {client} is not available on PATH", file=sys.stderr)
        raise SystemExit(127)
    pane = os.environ.get("TMUX_PANE", "")
    if (
        os.environ.get("TMUX")
        and PANE_ID.fullmatch(pane)
        and os.isatty(0)
        and os.isatty(1)
    ):
        original_args = args.copy()
        options = None
        applied_role = None
        try:
            options = launch_options(client, args)
            if options is not None:
                position, config_args, cwd, args = options
                name = role_window_name(pane)
                profiles = runtime_profiles()
                identifier = role_id(name, profiles)
                previous = ""
                if identifier and client == "codex":
                    previous = codex_instructions(program, config_args, cwd)
                    # The window may have been renamed while the client resolved
                    # its config. Resolve the current pane and role again.
                    name = role_window_name(pane)
                    profiles = runtime_profiles()
                    identifier = role_id(name, profiles)
                if identifier:
                    text = load_profile(identifier, profiles)
                    extra = role_arguments(client, text, previous)
                    if client == "claude":
                        position = 0
                    args = [*args[:position], *extra, *args[position:]]
                    applied_role = identifier
                    print(f"Orcan role: {identifier}", file=sys.stderr)
        except (OSError, TypeError, ValueError, subprocess.SubprocessError):
            print(
                f"Orcan could not load the tab role for {client}; starting normally",
                file=sys.stderr,
            )
        if os.environ.get("ORCAN_DIAGNOSTICS_INTERACTIVE_USAGE") == "1":
            from orcan.usage_launch import launch_telemetry

            args = launch_telemetry(client, program, original_args, args, options, applied_role=applied_role)
        # Register after probes so subprocesses never inherit this launch's identity.
        os.environ.pop("ORCAN_ATTENTION_RUN", None)
        try:
            from orcan.agent_signals import PLUGIN, register
            from orcan.usage_launch import interactive_options

            # Resume pickers have no known session yet. Track their hooks
            # without opting into fresh role injection or usage telemetry.
            picker = client == "codex" and original_args in (["resume"], ["resume", "--yolo"])
            if client == "claude":
                # Match only the literal client flag. Never expand --dangerous on resume.
                skip = "--dangerously-skip-permissions"
                picker = any(
                    original_args in ([flag], [flag, skip], [skip, flag])
                    for flag in ("--resume", "-r")
                )
            if "--bare" not in original_args and (
                picker or interactive_options(client, original_args, options)
            ):
                register(client, program, applied_role=applied_role)
                if client == "claude" and os.environ.get("ORCAN_ATTENTION_RUN") and PLUGIN.is_dir():
                    args = ["--plugin-dir", str(PLUGIN), *args]
        except (ImportError, OSError, ValueError, TypeError, IndexError, KeyError, subprocess.SubprocessError):
            os.environ.pop("ORCAN_ATTENTION_RUN", None)
    os.execv(program, [program, *args])
