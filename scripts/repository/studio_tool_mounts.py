"""Plan and save tool configuration mounts through Orcan Settings."""

import argparse
import hashlib
import json
from pathlib import Path

from config_io import ConfigConflictError, snapshot_config
from settings_model import SettingsModel
from studio_terminal_layout import revision
from tool_config_mounts import describe, resolve


def plan_or_apply(args: argparse.Namespace) -> dict:
    path = args.config.resolve()
    source = path.read_bytes()
    current = revision(path, source)
    if args.revision != current:
        raise ConfigConflictError("Configuration changed. Refresh and review your draft again.")
    snapshot = snapshot_config(path, source)
    draft = json.loads(args.mounts_json)
    proposed = resolve(draft)
    existing = snapshot.get("tool_config_mounts", [])
    originals = {
        row["tool"]: (row, authored)
        for row, authored in zip(resolve(existing), existing, strict=True)
    }
    # Preserve authored spelling and implicit defaults for unchanged rows.
    entries = [
        originals[row["tool"]][1]
        if row["tool"] in originals and originals[row["tool"]][0] == row
        else authored
        for row, authored in zip(proposed, draft, strict=True)
    ]
    model = SettingsModel(path, home=args.home, snapshot=snapshot)
    warnings = model.set_tool_config_mounts(entries) if entries or existing else []
    model.validate()
    result = {
        "mounts": describe(entries),
        "actions": model.next_actions(),
        "warnings": warnings,
    }
    reviewed = json.dumps([current, draft, result], sort_keys=True, ensure_ascii=False)
    result["review"] = hashlib.sha256(f"tool-mounts\0{reviewed}".encode()).hexdigest()
    if args.mode == "tool-mounts-plan":
        return {"ok": True, "plan": result}
    if not args.yes or args.review != result["review"]:
        raise ValueError("Saving requires explicit approval of the current review")
    if model.dirty:
        model.save()
    return {"ok": True, "result": result}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("tool-mounts-plan", "tool-mounts-apply"))
    parser.add_argument("--home", required=True, type=Path)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--mounts-json", required=True)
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
