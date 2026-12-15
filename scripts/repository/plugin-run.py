"""Run an enabled host command from the bundled plugin catalog."""

from __future__ import annotations

import argparse
import runpy
from pathlib import Path

from config_io import load_config
from host_config import host_paths
from orcan.plugin_registry import (
    aliases,
    catalog,
    catalog_root,
    resolve,
    validate_selection,
)


def main() -> int:
    parser = argparse.ArgumentParser(prog="orcan plugins run", description=__doc__)
    parser.add_argument("config", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("home", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("plugin")
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args()

    try:
        root = catalog_root()
        entries = catalog(root)
        name = aliases(entries).get(args.plugin)
        command = next((entry.get("host_command") for entry in entries if entry["id"] == name), None)
        if command is None:
            raise ValueError(f"No host command for plugin {args.plugin!r}")
        config = load_config(args.config) if args.config.is_file() else {}
        values = resolve(config)
        settings = values[name]
        if not settings["enabled"]:
            raise ValueError(f"Enable {name!r} in orcan settings before running it")
        validate_selection(values, entries)
        workspaces = Path(host_paths(config, args.home)["ORCAN_WORKSPACES_DIR"])
        handler = runpy.run_path(str(root / name / command))["run"]
        return handler(settings, workspaces, args.arguments)
    except (OSError, ValueError) as error:
        parser.exit(2, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
