"""Select persistent agent mounts from the installed image manifest."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TARGETS = {
    "cursor": (("cursor", ".cursor"), ("cursor-app", ".config/cursor")),
    "claude": (("claude", ".claude"),),
    "codex": (("codex", ".codex"),),
    "gemini": (("gemini", ".gemini"),),
    "copilot": (("copilot", ".copilot"),),
}


def mounts(data_root: Path, manifest: str = ""):
    try:
        agents = json.loads(manifest)["agents"]
        if not isinstance(agents, dict):
            raise TypeError("agents must be an object")
    except (ValueError, KeyError, TypeError):
        # Older images lack metadata. Keep their original persistent mounts.
        agents = dict.fromkeys(TARGETS, True)
    for agent, targets in TARGETS.items():
        enabled = agents.get(agent)
        if enabled is True or (type(enabled) is int and enabled == 1):
            for source, target in targets:
                yield data_root / source, f"/home/developer/{target}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    args = parser.parse_args()
    volumes = []
    for source, target in mounts(args.data, sys.stdin.read()):
        source.mkdir(parents=True, exist_ok=True)
        volumes.append({
            "type": "bind",
            "source": str(source),
            "target": target,
            "bind": {"create_host_path": False},
        })
    if volumes:
        print(json.dumps({"services": {"orcan": {"volumes": volumes}}}))


if __name__ == "__main__":
    main()
