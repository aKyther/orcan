#!/usr/bin/env python3
"""Prepare a project-free config or attach a project to orcan.config.json."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("ORCAN_HOME") or Path(__file__).resolve().parents[2])
sys.path.insert(0, str(Path(__file__).resolve().parent))
from config_io import (  # noqa: E402
    default_write_path,
    die,
    discover_config,
    dump_config,
    find_workspace,
    load_config_or_create,
)
from path_guards import PathGuardError, checked_project_dir, checked_workspace_project  # noqa: E402
from project_names import attachment_name  # noqa: E402


def resolve_project(path: str) -> Path:
    try:
        return checked_project_dir(path, must_exist=True, require_readable=False)
    except PathGuardError as exc:
        die(f"PROJECT_DIR {exc}")


def project_entry(name: str, path: str) -> dict:
    return {"name": name, "path": path}


def entry_has_path(entry: object, path: Path) -> bool:
    """Whether a config project already points to this canonical checkout."""
    if not isinstance(entry, dict):
        return False
    raw = str(entry.get("path") or "").strip()
    if not raw:
        return False
    try:
        return Path(raw).resolve() == path
    except OSError:
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        default="",
        help="Path to config (default: discover or create orcan.config.json)",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--project-dir", help="Absolute host path to a repo")
    mode.add_argument("--scratch", action="store_true", help="Prepare a project-free config")
    parser.add_argument(
        "--workspace",
        default="",
        help="Workspace name (default: basename of PROJECT_DIR)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Replace existing workspace or project entry",
    )
    parser.add_argument(
        "--project-name", default="", help="Explicit workspace project label"
    )
    args = parser.parse_args()

    if args.config:
        config_path = Path(args.config)
        if not config_path.is_absolute():
            config_path = (ROOT / config_path).resolve()
    else:
        config_path = discover_config(ROOT) or default_write_path(ROOT)

    if args.scratch:
        cfg = load_config_or_create(config_path)
        if cfg.get("workspaces") not in (None, []) or cfg.get("workspace") or cfg.get("projects"):
            die("configuration already has workspaces or projects; use orcan enter --scratch")
        if not cfg.revision or cfg.get("workspaces") is None:
            cfg["workspaces"] = []
            try:
                dump_config(config_path, cfg)
            except ValueError as exc:
                die(str(exc))
        print(f"Project-free configuration: {config_path}")
        return

    project = resolve_project(args.project_dir)
    ws_name = (args.workspace or project.name).strip()
    if not ws_name:
        die("workspace name is empty")

    try:
        checked_workspace_project(
            project, Path(os.environ.get("ORCAN_HOME") or config_path.parent)
        )
    except PathGuardError as exc:
        die(f"PROJECT_DIR {exc}")

    cfg = load_config_or_create(config_path)
    cfg.setdefault("workspaces", [])
    if not isinstance(cfg["workspaces"], list):
        die("workspaces must be an array")

    ws = find_workspace(cfg, ws_name)
    name = args.project_name or attachment_name(
        project, (ws or {}).get("projects") or [], force=args.force
    )
    proj = project_entry(name, str(project))

    if ws is None:
        ws = {
            "name": ws_name,
            "projects": [proj],
        }
        cfg["workspaces"].append(ws)
        action = "added workspace"
    else:
        projects = ws.setdefault("projects", [])
        if not isinstance(projects, list):
            die(f"workspaces entry {ws_name} has invalid projects[]")
        existing = next(
            (i for i, item in enumerate(projects) if item.get("name") == name),
            None,
        )
        if existing is not None:
            if entry_has_path(projects[existing], project):
                action = "project already connected"
            elif args.force:
                projects[existing] = proj
                action = "updated project"
            else:
                die(
                    f"project {name!r} already in workspace {ws_name!r} "
                    "at a different path; use --force to replace"
                )
        elif any(entry_has_path(item, project) for item in projects):
            action = "project already connected"
        else:
            projects.append(proj)
            action = "added project"

    dump_config(config_path, cfg)
    print(f"{action}: workspace={ws_name} project={name}")
    print(f"config: {config_path}")
    print("Next: orcan sync && orcan context show")


if __name__ == "__main__":
    main()
