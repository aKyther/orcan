#!/usr/bin/env python3
"""Update data ownership without entering explicitly excluded directories."""

from __future__ import annotations

import argparse
import fnmatch
import os
import sys
from pathlib import Path


def update_ownership(
    root: str,
    uid: int,
    gid: int,
    exclusions: list[str],
    patterns: list[str] | None = None,
) -> bool:
    # Normalize lexically: resolving symlinks could contact an unresponsive mount.
    root = os.path.abspath(root)
    # commonpath produced a single leading slash, so a saved double-slash
    # exclusion did not match. Keep that behavior for existing policies.
    excluded = {os.path.abspath(path) for path in exclusions}
    excluded = {path for path in excluded if not path.startswith("//")}
    prefixes = tuple(path.rstrip("/") + "/" for path in excluded)
    patterns = patterns or []

    def skip(path: str) -> bool:
        if excluded:
            absolute = "/" + path.lstrip("/")
            if absolute in excluded or absolute.startswith(prefixes):
                return True
        if patterns:
            name = os.path.basename(path)
            return any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns)
        return False

    if skip(root):
        return True
    success = True

    def failed(_error: OSError) -> None:
        nonlocal success
        success = False

    def change(path: str) -> None:
        try:
            current = os.lstat(path)
            if current.st_uid == uid and current.st_gid == gid:
                return
            os.chown(path, uid, gid, follow_symlinks=False)
        except OSError as error:
            failed(error)

    change(root)
    pending = [] if os.path.islink(root) else [root]
    while pending:
        directory = pending.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    # Prune before even inspecting the excluded mount's type.
                    if skip(entry.path):
                        continue
                    change(entry.path)
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(entry.path)
        except OSError as error:
            failed(error)
    return success


MANAGED_PROJECTS = "$ORCAN_PROJECTS_ROOT"


def ownership_policy(
    config_path, exclusions, patterns, *, save=False, ensure_default=False,
    root=None, managed_projects_root=None,
):
    """Combine the saved ownership policy and invocation exclusions."""
    from config_io import dump_config, load_config_or_create

    if save and (exclusions or patterns) and not config_path.is_file():
        raise ValueError("Persistent ownership exclusions require orcan.config.json; run orcan init PATH first")
    config = load_config_or_create(config_path)
    value = config.get("ownership", {})
    if not isinstance(value, dict) or set(value) - {"excluded_paths", "excluded_names"}:
        raise ValueError("ownership supports excluded_paths and excluded_names")
    saved_paths = value.get("excluded_paths", [MANAGED_PROJECTS])
    saved_names = value.get("excluded_names", [])
    if not isinstance(saved_paths, list) or not isinstance(saved_names, list):
        raise ValueError("ownership exclusions must be arrays")
    if any(not isinstance(item, str) or not (item == MANAGED_PROJECTS or os.path.isabs(item))
           for item in saved_paths):
        raise ValueError(f"ownership.excluded_paths requires absolute directory paths or {MANAGED_PROJECTS}")
    if any(not isinstance(item, str) or not os.path.isabs(item) for item in exclusions):
        raise ValueError("ownership exclusions require absolute directory paths")
    names = saved_names + patterns
    if any(
        not isinstance(item, str) or not item or item.startswith("--") or "/" in item
        for item in names
    ):
        raise ValueError(
            "ownership.excluded_names requires directory names or globs without slashes"
        )

    if save and (exclusions or patterns):
        policy = {
            "excluded_paths": list(dict.fromkeys(
                item if item == MANAGED_PROJECTS else os.path.abspath(item)
                for item in value.get("excluded_paths", []) + exclusions
            )),
            "excluded_names": list(dict.fromkeys(names)),
        }
        if policy != value:
            config["ownership"] = policy
            dump_config(config_path, config)
    elif ensure_default and "excluded_paths" not in value and config.path.is_file():
        config["ownership"] = {**value, "excluded_paths": [MANAGED_PROJECTS]}
        try:
            dump_config(config_path, config)
        except OSError as error:
            print(
                f"Warning: could not save the default ownership exclusion in {config_path}: {error}. "
                "Using it for this sync.",
                file=sys.stderr,
            )

    paths = [os.path.abspath(item) for item in saved_paths if item != MANAGED_PROJECTS]
    paths.extend(os.path.abspath(item) for item in exclusions)
    if root and managed_projects_root and MANAGED_PROJECTS in saved_paths:
        data = "/" + os.path.abspath(root).lstrip("/")
        managed = "/" + os.path.abspath(managed_projects_root).lstrip("/")
        # The default may skip a child, but never the entire data root.
        if managed != data and managed.startswith(data.rstrip("/") + "/"):
            paths.append(managed)
    return list(dict.fromkeys(paths)), list(dict.fromkeys(names))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root")
    parser.add_argument("--managed-projects-root")
    parser.add_argument("--config", type=Path)
    policy_update = parser.add_mutually_exclusive_group()
    policy_update.add_argument("--save-policy", action="store_true")
    policy_update.add_argument("--ensure-default", action="store_true")
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--uid", type=int)
    parser.add_argument("--gid", type=int)
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--pattern", action="append", default=[])
    args = parser.parse_args()
    if (args.save_policy or args.ensure_default) and not args.config:
        parser.error("updating the ownership policy requires --config")
    if args.config:
        try:
            args.exclude, args.pattern = ownership_policy(
                args.config, args.exclude, args.pattern, save=args.save_policy,
                ensure_default=args.ensure_default,
                root=args.root, managed_projects_root=args.managed_projects_root,
            )
        except (ValueError, OSError) as error:
            parser.error(str(error))
    if args.check_only:
        return 0
    if args.root is None or args.uid is None or args.gid is None:
        parser.error("ownership updates require --root, --uid and --gid")
    return (
        0
        if update_ownership(args.root, args.uid, args.gid, args.exclude, args.pattern)
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
