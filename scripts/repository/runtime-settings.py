#!/usr/bin/env python3
"""Export validated JSON settings to a host shell; no dotenv or shell input."""
from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
from pathlib import Path

from config_io import load_config
from host_config import host_environment, host_paths

STATE_KEYS = {
    "WITH_DOCKER", "WITH_GIT", "WITH_NETWORK", "WITH_TTYD", "WITH_TTYD_AUTH",
    "NETWORK_NAME", "WITH_GITHUB", "GITHUB_HOSTNAME", "WITH_GITLAB",
    "GITLAB_HOSTNAME", "WITH_REDIS",
}


def shell_exports(values: dict) -> str:
    return "\n".join(f"export {key}={shlex.quote(str(value))}" for key, value in values.items())


def image_agents_from_labels() -> dict[str, bool] | None:
    from orcan.image_profile import AGENTS

    flags = {"0": False, "1": True, "false": False, "true": True}
    try:
        labels = json.load(sys.stdin)
    except ValueError:
        return None
    if not isinstance(labels, dict):
        return None
    declared = {name: labels.get(f"io.orcan.agent.{name}") for name in sorted(AGENTS)}
    if any(not isinstance(value, str) or value not in flags for value in declared.values()):
        return None
    return {name: flags[value] for name, value in declared.items()}


def setup_image_agents(cfg: dict, declared: dict[str, bool] | None) -> dict[str, str]:
    from orcan.image_profile import resolve

    if declared is None:
        return {"image_agents": "unknown (agent labels unavailable)", "missing_agents": ""}
    available = {name for name, enabled in declared.items() if enabled}
    selected = set()
    try:
        selected = {agent["name"] for agent in resolve(cfg)["agents"]}
    except ValueError:
        # An absent or invalid build profile cannot establish a comparison.
        pass
    missing = ", ".join(sorted(selected - available))
    summary = ", ".join(sorted(available)) or "none"
    if missing:
        summary += f" (missing configured: {missing})"
    elif selected:
        summary += " (includes configured agents)"
    return {"image_agents": summary, "missing_agents": missing}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", default=os.environ.get("ORCAN_HOME", "."))
    parser.add_argument("--config", default=os.environ.get("CONFIG") or os.environ.get("ORCAN_CONFIG_FILE", ""))
    parser.add_argument("--setup-report", action="store_true")
    parser.add_argument("--setup-image-agents", action="store_true")
    parser.add_argument("--image-agent-labels", action="store_true")
    parser.add_argument("--state-read", type=Path)
    parser.add_argument("--state-write", type=Path)
    parser.add_argument("values", nargs="*")
    args = parser.parse_args()
    if args.image_agent_labels:
        agents = image_agents_from_labels()
        if agents is None:
            raise SystemExit(1)
        print(json.dumps({"agents": agents}))
        return
    if args.state_read:
        values = json.loads(args.state_read.read_text())
        if isinstance(values, dict):
            values.pop("plugins", None)
        if not isinstance(values, dict) or set(values) - STATE_KEYS or any(
            not isinstance(value, (str, int)) or "\x00" in str(value)
            for value in values.values()
        ):
            raise ValueError("invalid launch state")
        print(shell_exports(values))
        return
    if args.state_write:
        values = dict(item.split("=", 1) for item in args.values)
        if set(values) - STATE_KEYS:
            raise ValueError("unknown launch state field")
        if os.environ.get("ORCAN_PLUGINS_JSON"):
            from orcan.plugin_registry import resolve
            plugins = json.loads(os.environ["ORCAN_PLUGINS_JSON"])
            values["plugins"] = resolve({"plugins": plugins})
        args.state_write.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.state_write.with_suffix(".tmp")
        temporary.write_text(json.dumps(values, indent=2) + "\n")
        temporary.replace(args.state_write)
        return
    home = Path(args.home).resolve()
    config = Path(args.config) if args.config else home / "orcan.config.json"
    if args.setup_report and config.exists() and not config.is_file():
        raise ValueError(f"selected configuration path must be a regular JSON file: {config}")
    cfg = load_config(config) if config.exists() else {}
    if args.setup_image_agents:
        print(shell_exports(setup_image_agents(cfg, image_agents_from_labels())))
        return
    runtime_path = Path(host_paths(cfg, home)["ORCAN_RUNTIME_DIR"]) / "runtime-config.json"
    if args.setup_report:
        valid = True
        if runtime_path.exists():
            try:
                document = json.loads(runtime_path.read_text())
                workspaces = document.get("workspaces", []) if isinstance(document, dict) else None
                valid = isinstance(workspaces, list) and all(isinstance(ws, dict) for ws in workspaces)
            except (OSError, ValueError):
                valid = False
        profile = cfg.get("build", {})
        default_agent = isinstance(profile, dict) and profile.get("agents", []) == []
        print(shell_exports(host_environment(cfg, home) | {
            "ORCAN_SETUP_RUNTIME_VALID": int(valid),
            "ORCAN_SETUP_DEFAULT_AGENT": "codex" if default_agent else "",
        }))
        return
    runtime = json.loads(runtime_path.read_text()) if runtime_path.exists() else {}
    values = host_environment(cfg, home, runtime)
    from orcan.plugin_registry import resolve
    git_enabled = resolve(cfg)["git"]["enabled"]
    values["ORCAN_GIT_ENABLED"] = str(int(git_enabled))
    if git_enabled:
        import runpy

        from orcan.plugin_registry import catalog_root
        values.update(runpy.run_path(str(catalog_root() / "git/identity.py"))["identity"]())
    else:
        values.update(GIT_AUTHOR_NAME="", GIT_AUTHOR_EMAIL="")
    print(shell_exports(values))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError) as error:
        raise SystemExit("orcan: invalid JSON runtime settings: " + str(error)) from None
