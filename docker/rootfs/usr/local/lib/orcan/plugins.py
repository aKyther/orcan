"""Built-in capabilities and bounded, read-only runtime verification."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import stat
import subprocess
from pathlib import Path

from .plugin_registry import catalog, catalog_root, configuration_schema

ENTRIES = {entry["id"]: entry for entry in catalog()}
IDS = ENTRIES.keys() | {"executor"}


def listening(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def diagnostics_open(route):
    from urllib.request import ProxyHandler, build_opener

    return build_opener(ProxyHandler({})).open("http://127.0.0.1:8766/" + route, timeout=5)


def check(name: str) -> dict:
    if name == "redis":
        name = "executor"  # Compatibility alias for the original broker-based name.
    if name not in IDS:
        raise ValueError("Unknown plugin")
    if 'host_command' in ENTRIES.get(name, {}):
        return {"plugin": name, "enabled": False, "ready": False,
                "detail": "Host command. Enable and run it from the host."}
    enabled = ready = False
    detail = ""
    lane_states = {}
    if name == "executor":
        enabled = os.environ.get("ORCAN_REDIS_ENABLED") == "1"
        if enabled:
            try:
                process = subprocess.run(
                    ["orcan-executor", "doctor"],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                ready = process.returncode == 0
                try:
                    report = json.loads(process.stdout[:32768])
                    lane_states = {
                        key: {"ready": bool(value.get("ready")), "configured": bool(value.get("configured"))}
                        for key, value in report.get("lanes", {}).items() if key in {"default", "light", "heavy"}
                    }
                except (ValueError, AttributeError, TypeError):
                    pass
                detail = (
                    "broker and worker ready"
                    if ready
                    else "broker or worker unavailable"
                )
            except (OSError, subprocess.TimeoutExpired):
                detail = "executor unavailable"
    elif name == "desktop":
        enabled = os.environ.get("ORCAN_DESKTOP_ENABLED") == "1"
        if enabled:
            try:
                result = subprocess.run(
                    ["/usr/bin/python3", "-IB", "/opt/orcan/plugins/desktop/service.py", "check"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                    check=False,
                )
                ready = result.returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                pass
        detail = "Virtual Desktop disabled"
        if enabled:
            detail = "X11 and protected noVNC ready" if ready else "Virtual Desktop unavailable"
    elif name == "diagnostics":
        enabled = os.environ.get("ORCAN_DIAGNOSTICS_ENABLED") == "1"
        if enabled:
            try:
                with diagnostics_open("health") as response:
                    ready = response.status == 200
            except OSError:
                pass
        detail = "Sampler ready" if ready else "Diagnostics unavailable" if enabled else "Diagnostics disabled"
    elif name == "docker":
        path = Path("/var/run/docker.sock")
        try:
            enabled = stat.S_ISSOCK(path.stat().st_mode)
        except OSError:
            pass
        ready = enabled and os.access(path, os.R_OK | os.W_OK)
        detail = (
            "socket accessible" if ready else "Docker socket absent or inaccessible"
        )
    elif name == "ssh":
        enabled = os.environ.get("ORCAN_SSH_ENABLED") == "1"
        home = Path.home() / ".ssh"
        agent = os.environ.get("SSH_AUTH_SOCK", "")
        ready = enabled and (home.is_dir() or bool(agent and Path(agent).exists()))
        detail = (
            "SSH mount/agent available; remote authentication not attempted"
            if ready
            else "SSH capability not enabled"
        )
    elif name == "ttyd":
        enabled = os.environ.get("ORCAN_SUPERVISOR_MODE") == "ttyd"
        ready = enabled and listening(int(os.environ.get("TTYD_PORT", "7681")))
        detail = (
            "auth enabled" if os.environ.get("TTYD_CREDENTIAL") else "auth disabled"
        )
    elif name == "git":
        enabled = os.environ.get("ORCAN_GIT_ENABLED", "1") == "1"
        ready = enabled and shutil.which("git") is not None
        detail = "Git identity defaults available; per-repository identity still wins"
    elif name in {"github", "gitlab"}:
        enabled = os.environ.get("ORCAN_" + name.upper() + "_ENABLED") == "1"
        if name == "github" and os.environ.get("ORCAN_GITHUB_FILE_PROFILE") == "1":
            from orcan.github_profile import MOUNT, usable

            ready = enabled and usable(Path(MOUNT))
            detail = "private profile accessible; authentication not checked" if ready else "private profile unavailable"
        else:
            ready = enabled and bool(os.environ.get("GH_TOKEN") or os.environ.get("GH_ENTERPRISE_TOKEN")) if name == "github" else enabled and bool(os.environ.get("GITLAB_TOKEN"))
            detail = "credentials available; remote authentication not attempted" if ready else "integration disabled or credentials unavailable"
    elif name == "network":
        enabled = os.environ.get("ORCAN_NETWORK_ENABLED") == "1"
        ready = enabled
        detail = "configured external network; host verifies attachment"
    elif name == "cockpit":
        enabled = Path("/opt/orcan/plugins/cockpit/.venv/bin/orcan-cockpit").is_file()
        ready = enabled and shutil.which("tmux") is not None
        detail = "UI available; direct access: orcan enter --shell or --tmux"
    result = {
        "plugin": "redis" if name == "executor" else name,
        "enabled": enabled,
        "ready": bool(ready),
        "detail": detail,
    }
    if name == "executor":
        result["lanes"] = lane_states
        result["remedy"] = "orcan-executor doctor --lane LANE; inspect Supervisor workers, then recover locally queued jobs" if enabled else "Enable with host orcan up --with-redis"
    if name == "cockpit":
        result["resources"] = resources()
    return result


def resources(cgroup: Path = Path("/sys/fs/cgroup"), disk: Path | None = None) -> dict:
    result = {}
    try:
        current = int((cgroup / "memory.current").read_text()[:40])
        maximum = (cgroup / "memory.max").read_text()[:40].strip()
        result["memory_current_bytes"] = current
        if maximum != "max":
            limit = int(maximum)
            result["memory_limit_bytes"] = limit
            result["memory_percent"] = (
                round(100 * current / limit, 1) if limit else None
            )
        result["memory_events"] = {
            line.split()[0]: int(line.split()[1])
            for line in (cgroup / "memory.events").read_text()[:1000].splitlines()
            if len(line.split()) == 2
        }
    except (OSError, ValueError):
        pass
    try:
        usage = shutil.disk_usage(disk or Path.home())
        result["disk_free_bytes"] = usage.free
        result["disk_total_bytes"] = usage.total
    except OSError:
        pass
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, epilog="Run a host command with: orcan plugins run NAME [ARG ...]",
    )
    parser.add_argument(
        "command", choices=["list", "doctor", "diagnostics", "validate", "help", "schema"], default="list", nargs="?"
    )
    parser.add_argument("--plugin", choices=sorted(IDS), action="append")
    parser.add_argument("--start", help="Diagnostics activity start in Unix seconds")
    parser.add_argument("--end", help="Diagnostics activity end in Unix seconds")
    parser.add_argument("--workspace", help="Filter diagnostics activity by workspace")
    parser.add_argument("--tab-id", help="Filter diagnostics activity by opaque pane ID")
    parser.add_argument("--invocation", help="Filter diagnostics activity by managed invocation ID")
    parser.add_argument("--session-id", help="Filter interactive usage by opaque session ID")
    parser.add_argument("--window-id", help="Filter observations by opaque tmux window ID")
    parser.add_argument("--group-by", choices=("workspace_role", "window", "pane", "session"), help="Group interactive usage")
    args = parser.parse_args(argv)
    filters = {name: getattr(args, name) for name in ("start", "end", "workspace", "tab_id", "invocation", "session_id", "window_id", "group_by")
               if getattr(args, name) is not None}
    if filters and args.command != "diagnostics":
        parser.error("Activity filters require the diagnostics command")
    if args.command == "diagnostics":
        from urllib.parse import urlencode
        if os.environ.get("ORCAN_DIAGNOSTICS_ENABLED") != "1":
            raise ValueError("Diagnostics are disabled")
        route = "snapshot"
        if filters:
            if args.start is None or args.end is None:
                parser.error("Activity requires both --start and --end")
            route = "activity?" + urlencode(filters)
        try:
            with diagnostics_open("v1/" + route) as response:
                print(response.read(4 * 1024 * 1024).decode())
        except OSError:
            raise ValueError("Diagnostics snapshot unavailable") from None
        return 0
    if args.command == "schema":
        if args.plugin:
            parser.error("schema prints the full plugin schema; omit --plugin")
        print(json.dumps(configuration_schema(), indent=2))
        return 0
    if args.command == "help":
        names=args.plugin or [entry['id'] for entry in catalog()]
        if 'executor' in names: names=[('redis' if name=='executor' else name) for name in names]
        for entry in catalog():
            if entry['id'] not in names: continue
            print(entry['title']+' — plugins.'+entry['id'])
            if 'host_command' in entry:
                print('Command: orcan plugins run ' + entry['id'] + ' [ARG ...]')
            for hint in entry['help']: print(hint)
            for key,rule in entry['fields'].items():
                if rule.get('hidden'): continue
                print(key+': '+rule.get('help',rule['label']))
            for example in entry['examples']: print('Example JSON: '+example)
            print()
        return 0
    if args.command == "validate":
        root = Path(os.environ.get("ORCAN_ROOT", "."))
        entries = catalog(root / "plugins")
        for entry in entries:
            package = root / "plugins" / entry["id"]
            if not (package / "README.md").is_file() or (
                'host_command' not in entry and not (package / "runtime.sh").is_file()
            ):
                raise ValueError("Incomplete bundled plugin package: " + entry["id"])
        schema_path = root / "orcan.config.schema.json"
        if schema_path.is_file() and json.loads(schema_path.read_text())["properties"]["plugins"] != configuration_schema():
            raise ValueError("Plugin configuration schema differs from the package catalog")
        print(json.dumps({"valid": True, "plugins": len(entries)}))
        return 0
    if args.command == "list":
        values = catalog(
            Path(os.environ.get("ORCAN_PLUGIN_CATALOG", "/opt/orcan/plugins"))
        )
    else:
        names = args.plugin or [name for name, entry in ENTRIES.items() if 'host_command' not in entry]
        values = [check(name) for name in names]
    print(json.dumps(values))
    return int(
        args.command == "doctor"
        and any(v["enabled"] and not v["ready"] for v in values)
    )
