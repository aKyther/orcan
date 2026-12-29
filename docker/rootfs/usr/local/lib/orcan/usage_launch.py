"""Per-process telemetry settings for supported interactive launches."""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

from orcan.interactive_usage import SESSION, VERSIONS
from orcan.publication import CLAUDE_SETTINGS

ENDPOINT = "http://127.0.0.1:14317"
CLAUDE_MANAGED = Path("/etc/claude-code")


def attribution_only(root):
    """Only exempt the exact bundled fragment from the managed telemetry guard."""
    folder = root / "managed-settings.d"
    fragment = folder / "90-orcan-attribution.json"
    if (
        root.is_symlink()
        or folder.is_symlink()
        or fragment.is_symlink()
        or not fragment.is_file()
        or list(root.iterdir()) != [folder]
        or list(folder.iterdir()) != [fragment]
    ):
        return False
    with fragment.open("rb") as stream:
        return stream.read(128) == (CLAUDE_SETTINGS + "\n").encode()


def existing_claude_settings(cwd):
    if any(
        key.startswith("OTEL_") or key == "CLAUDE_CODE_ENABLE_TELEMETRY"
        for key in os.environ
    ):
        return True
    if "CLAUDE_CODE_CONFIG_DIR" in os.environ:
        return True
    default_dir = Path.home() / ".claude"
    effective_dir = Path(os.environ.get("CLAUDE_CONFIG_DIR", str(default_dir)))
    if effective_dir != default_dir:
        return True
    if CLAUDE_MANAGED.exists() and not attribution_only(CLAUDE_MANAGED):
        return True
    candidates = [effective_dir / "settings.json"]
    for folder in (cwd, *cwd.parents):
        candidates.extend(
            folder / ".claude" / name
            for name in ("settings.json", "settings.local.json")
        )
    for path in candidates:
        try:
            with path.open(encoding="utf-8") as file:
                source = file.read(65537)
        except FileNotFoundError:
            continue
        if len(source) > 65536:
            return True
        config = json.loads(source)
        if not isinstance(config, dict):
            return True
        env = config.get("env", {})
        if (
            not isinstance(env, dict)
            or any(
                key.startswith("OTEL_") or key == "CLAUDE_CODE_ENABLE_TELEMETRY"
                for key in env
            )
            or "otelHeadersHelper" in config
        ):
            return True
    return False


def interactive_options(client, original, options):
    from orcan.role_launch import launch_options

    if options is not None:
        return options
    if client == "codex" and original[:1] == ["resume"]:
        rest = original[1:]
        if rest[:1] == ["--last"]:
            return launch_options(client, rest[1:])
        if rest and SESSION.fullmatch(rest[0]):
            return launch_options(client, rest[1:])
    if client == "claude":
        for index, value in enumerate(original):
            if value in ("--continue", "-c"):
                return launch_options(client, original[:index] + original[index + 1 :])
            if (
                value in ("--resume", "-r")
                and index + 1 < len(original)
                and SESSION.fullmatch(original[index + 1])
            ):
                return launch_options(client, original[:index] + original[index + 2 :])
            if value.startswith("--resume=") and SESSION.fullmatch(
                value.partition("=")[2]
            ):
                return launch_options(client, original[:index] + original[index + 1 :])
    return None


def register(client, *, applied_role=None):
    from orcan.diagnostics import observed_workspace
    from orcan.review_routes import Server

    server = Server()
    if os.ttyname(0) != server.sender["tty"]:
        raise ValueError("Current terminal is not the selected pane")
    workspace = observed_workspace(session=server.sender["session_name"])
    if not workspace:
        raise ValueError("No configured workspace")
    state = Path(os.environ["ORCAN_DIAGNOSTICS_STATE"])
    request = {
        "agent": client,
        "workspace": workspace,
        **server.telemetry_identity(server.sender),
        "role_at_launch": applied_role,
    }
    with socket.socket(socket.AF_UNIX) as transport:
        transport.settimeout(0.5)
        transport.connect(str(state / "usage-launch.sock"))
        transport.sendall(json.dumps(request).encode() + b"\n")
        with transport.makefile("rb") as stream:
            capability = stream.readline(64).decode().strip()
    if not re.fullmatch(r"[a-f0-9]{48}", capability):
        raise ValueError("Receiver refused registration")
    return capability


def launch_telemetry(client, program, original, args, options, *, applied_role=None):
    from orcan.role_launch import codex_config

    options = interactive_options(client, original, options)
    if options is None or client not in VERSIONS:
        if client == "codex" and any(
            arg.split("=")[0] in ("--profile", "-p") for arg in original
        ):
            print(
                "Orcan interactive usage unavailable for an explicit Codex profile; client settings preserved",
                file=sys.stderr,
            )
        return args
    _, config_args, cwd, _ = options
    try:
        version = subprocess.check_output(
            [program, "--version"],
            text=True,
            timeout=1,
            stderr=subprocess.DEVNULL,
        ).strip()
        if version != VERSIONS[client]:
            raise ValueError("Unsupported version")
        if client == "claude":
            if any(
                arg.split("=")[0] in ("--settings", "--setting-sources")
                for arg in original
            ) or existing_claude_settings(cwd):
                raise ValueError("Existing or custom telemetry settings")
        elif (
            any(key.startswith("OTEL_") for key in os.environ)
            or codex_config(program, config_args, cwd, check_requirements=True).get(
                "otel"
            )
            is not None
        ):
            raise ValueError("Existing or managed telemetry settings")
        capability = register(client, applied_role=applied_role)
    except (
        OSError,
        KeyError,
        ValueError,
        TypeError,
        RecursionError,
        subprocess.SubprocessError,
    ):
        print(
            f"Orcan interactive usage unavailable for this {client} launch; client settings preserved",
            file=sys.stderr,
        )
        return args
    if client == "claude":
        os.environ.update(
            {
                "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
                "OTEL_METRICS_EXPORTER": "otlp",
                "OTEL_LOGS_EXPORTER": "none",
                "OTEL_TRACES_EXPORTER": "none",
                "OTEL_EXPORTER_OTLP_METRICS_PROTOCOL": "http/json",
                "OTEL_EXPORTER_OTLP_METRICS_ENDPOINT": ENDPOINT + "/v1/metrics",
                "OTEL_EXPORTER_OTLP_METRICS_TEMPORALITY_PREFERENCE": "cumulative",
                "OTEL_METRICS_INCLUDE_ACCOUNT_UUID": "false",
                "OTEL_METRICS_EXEMPLAR_FILTER": "always_off",
                "OTEL_METRICS_INCLUDE_SESSION_ID": "true",
                "OTEL_RESOURCE_ATTRIBUTES": "orcan.launch=" + capability,
            }
        )
        return args
    return [
        "-c",
        f'otel.environment="{capability}"',
        "-c",
        "otel.log_user_prompt=false",
        "-c",
        'otel.trace_exporter={otlp-http={endpoint="'
        + ENDPOINT
        + '/v1/traces",protocol="json"}}',
        *args,
    ]
