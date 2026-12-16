"""Orcan-owned view and guarded write contract for initial terminal layout."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from config_io import ConfigConflictError, snapshot_config
from settings_model import SettingsModel
from orcan.tmux_layout import (
    NAMES_FIELD,
    ROLE_PRESET,
    resolve,
    validate_names,
    window_names,
)


def revision(path: Path, source: bytes) -> str:
    return hashlib.sha256(
        path.resolve().as_posix().encode() + b"\0" + source
    ).hexdigest()


def describe(config: dict) -> dict:
    layout = resolve(config.get("tmux"))
    return {
        "mode": "named" if NAMES_FIELD in layout else "count",
        "initial_window_names": window_names(layout),
        "activation": {"requires_sync": True, "scope": "new_workspace_sessions"},
    }


def plan_or_apply(args: argparse.Namespace) -> dict:
    path = args.config.resolve()
    source = path.read_bytes()
    current = revision(path, source)
    if current != args.revision:
        raise ConfigConflictError(
            "Configuration changed. Refresh and review your draft again."
        )
    snapshot = snapshot_config(path, source)
    if not isinstance(snapshot.get("tmux", {}), dict):
        raise ValueError("This terminal configuration needs repair in Orcan Settings")
    model = SettingsModel(path, home=args.home, snapshot=snapshot)
    draft = json.loads(args.layout_json)
    if draft == {"mode": "count"}:
        names = None
    elif draft == {"mode": "preset"}:
        names = list(ROLE_PRESET)
    elif (
        isinstance(draft, dict)
        and draft.keys() == {"mode", "names"}
        and draft["mode"] == "named"
    ):
        names = validate_names(draft["names"])
    else:
        raise ValueError(
            "Choose count and prefix, the preset, or an ordered list of names"
        )
    model.set_tmux(NAMES_FIELD, names)
    model.validate()
    normalized = json.dumps(
        draft, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    review = hashlib.sha256(f"{current}\0{normalized}".encode()).hexdigest()
    result = {
        "layout": describe(model.data),
        "actions": model.next_actions(),
        "review": review,
    }
    if args.mode == "terminal-layout-apply":
        if not args.yes or args.review != review:
            raise ValueError("Saving requires explicit approval of the current review")
        if model.dirty:
            model.save()
        return {"ok": True, "result": result}
    return {"ok": True, "plan": result}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode", choices=("terminal-layout-plan", "terminal-layout-apply")
    )
    parser.add_argument("--home", required=True, type=Path)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--layout-json", required=True)
    parser.add_argument("--review")
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args()
    try:
        response = plan_or_apply(args)
    except (ConfigConflictError, FileNotFoundError) as error:
        response = {"ok": False, "code": "conflict", "error": str(error)}
    except (OSError, ValueError, TypeError) as error:
        response = {"ok": False, "code": "invalid", "error": str(error)}
    print(json.dumps(response, separators=(",", ":")))


if __name__ == "__main__":
    main()
