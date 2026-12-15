#!/usr/bin/env python3
"""Print workspaces from orcan.config.json or generated runtime manifest."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(
    os.environ.get("ORCAN_HOME") or Path(__file__).resolve().parents[2]
)
sys.path.insert(0, str(Path(__file__).resolve().parent))
from config_io import die, discover_config, load_config  # noqa: E402
from host_config import host_paths  # noqa: E402


def load_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        die(f"invalid JSON in {path}: {exc}")
    if not isinstance(data, dict):
        die(f"expected object in {path}")
    return data


def print_workspaces(title: str, workspaces: list) -> None:
    print(title)
    if not workspaces:
        print("  (none)")
        return
    for i, ws in enumerate(workspaces, 1):
        if not isinstance(ws, dict):
            continue
        name = ws.get("name", "?")
        root = ws.get("root", "")
        projects = ws.get("projects") or []
        root_suffix = f" @ {root}" if root else ""
        print(f"  {i}. {name}{root_suffix}")
        print(f"     projects={len(projects)}")
        for p in projects:
            if not isinstance(p, dict):
                continue
            symlink = p.get("workspace_path") or ""
            suffix = f" → {symlink}" if symlink else ""
            print(f"       - {p.get('name')}: {p.get('path')}{suffix}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        default="",
        help="Source config (default: discover orcan.config.json)",
    )
    parser.add_argument(
        "--runtime",
        default="",
        help="Generated manifest from orcan sync",
    )
    args = parser.parse_args()

    if args.config:
        config_path: Path | None = Path(args.config)
    else:
        config_path = discover_config(ROOT)

    cfg = {}
    if config_path and config_path.is_file():
        cfg = load_config(config_path)
        print_workspaces(f"Config: {config_path}", cfg.get("workspaces") or [])
        print()
    else:
        print("Config: (missing — run orcan init)\n")

    runtime_path = Path(args.runtime or os.environ.get("ORCAN_WORKSPACE_MANIFEST")
                        or Path(host_paths(cfg, ROOT)["ORCAN_WORKSPACES_DIR"]) / "index.json")
    if runtime_path.is_file():
        manifest = load_json(runtime_path)
        print_workspaces(f"Runtime: {runtime_path}", manifest.get("workspaces") or [])
    else:
        print(f"Runtime: {runtime_path} (missing — run orcan sync)")


if __name__ == "__main__":
    main()
