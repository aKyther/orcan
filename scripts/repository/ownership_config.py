"""Ownership exclusions shared by Settings and sync. Never probe excluded paths."""

import os

MANAGED_PROJECTS = "$ORCAN_PROJECTS_ROOT"


def ownership_lists(config):
    value = config.get("ownership", {})
    if not isinstance(value, dict) or set(value) - {"excluded_paths", "excluded_names"}:
        raise ValueError("ownership supports excluded_paths and excluded_names")
    paths = value.get("excluded_paths", [MANAGED_PROJECTS])
    names = value.get("excluded_names", [])
    if not all(isinstance(items, list) for items in (paths, names)):
        raise ValueError("ownership exclusions must be arrays")
    if any(
        not isinstance(item, str) or not (item == MANAGED_PROJECTS or os.path.isabs(item))
        for item in paths
    ):
        raise ValueError(
            f"ownership.excluded_paths requires absolute directory paths or {MANAGED_PROJECTS}"
        )
    validate_names(names)
    return {"excluded_paths": paths, "excluded_names": names}


def validate_names(names):
    if any(
        not isinstance(item, str) or not item or item.startswith("--") or "/" in item
        for item in names
    ):
        raise ValueError(
            "ownership.excluded_names requires directory names or globs without slashes"
        )
