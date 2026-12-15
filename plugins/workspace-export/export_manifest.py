"""Print the generated metadata for one managed workspace."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def run(settings: dict, workspaces: Path, arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="orcan plugins run workspace-export", description=__doc__)
    parser.add_argument("workspace")
    args = parser.parse_args(arguments)

    name = args.workspace
    if name in {"", ".", ".."} or Path(name).name != name:
        parser.error("provide a workspace name")
    path = workspaces / name / ".manifest.json"
    if path.resolve() != workspaces.resolve() / name / ".manifest.json":
        parser.error("the workspace manifest must be inside managed workspace metadata")
    if not path.is_file():
        parser.error(f"no generated manifest for {name!r}. Run orcan sync first.")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if settings["pretty"]:
        print(json.dumps(manifest, indent=2))
    else:
        print(json.dumps(manifest, separators=(",", ":")))
    return 0
