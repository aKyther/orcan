"""Resolve explicitly configured host tool directories without opening their files."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from agent_mounts import TARGETS

CONFIG_ROOT = Path("/home/developer/.config")
RESERVED = {"orcan"} | {
    Path(target).name
    for mounts in TARGETS.values()
    for _, target in mounts
    if Path(target).parent == Path(".config")
}


def resolve(value: object) -> list[dict[str, str]]:
    if not isinstance(value, list):
        raise ValueError("tool_config_mounts must be an array")
    mounts = []
    tools = set()
    for entry in value:
        if not isinstance(entry, dict) or set(entry) - {"source", "tool", "access"}:
            raise ValueError("Tool config mounts use source, tool, and optional access")
        tool, source = entry.get("tool"), entry.get("source")
        access = entry.get("access", "ro")
        if not isinstance(tool, str) or not re.fullmatch(
            r"[a-z0-9][a-z0-9._-]{0,63}", tool
        ):
            raise ValueError(
                "Tool must be a lowercase directory name below the container's .config"
            )
        if tool in RESERVED or tool in tools:
            raise ValueError(f"Reserved or duplicate tool config destination: {tool}")
        if access not in ("ro", "rw"):
            raise ValueError("Tool config mount access must be ro or rw")
        if (
            not isinstance(source, str)
            or not source.isprintable()
            or not source.startswith(("/", "~/"))
        ):
            raise ValueError(
                "Tool config source must be an absolute Linux path or start with ~/"
            )
        if source.startswith("~/"):
            relative = Path(source[2:])
            if relative.is_absolute():
                raise ValueError("Tool config source starting with ~/ must be relative to home")
            path = Path.home() / relative
        else:
            path = Path(source)
        if ".." in path.parts or (Path.home() / ".config").is_relative_to(path):
            raise ValueError(
                "Choose a specific tool directory without parent traversal or a whole home/.config"
            )
        tools.add(tool)
        mounts.append(
            {
                "tool": tool,
                "source": str(path),
                "target": str(CONFIG_ROOT / tool),
                "access": access,
            }
        )
    return mounts


def describe(entries: list[dict[str, str]]) -> dict:
    return {
        "entries": resolve(entries),
        "activation": {"requires_sync": True, "scope": "container_recreation"},
    }


def blockers(mounts: list[dict[str, str]], protected_targets=()) -> list[str]:
    errors = []
    for mount in mounts:
        source, target = Path(mount["source"]), Path(mount["target"])
        try:
            if source.resolve(strict=True) != source or not source.is_dir():
                errors.append(
                    f"Tool config source must be an existing directory without symlinks: {source}"
                )
        except (OSError, RuntimeError):
            errors.append(f"Tool config directory is missing or inaccessible: {source}")
        if any(
            target.is_relative_to(Path(other)) or Path(other).is_relative_to(target)
            for other in protected_targets
            if other
        ):
            errors.append(
                f"Tool config destination overlaps another Orcan mount: {target}"
            )
    return errors


def compose_lines(mounts: list[dict[str, str]]) -> list[str]:
    lines = []
    for mount in mounts:
        # Compose interpolates dollars in YAML values, including quoted paths.
        source = json.dumps(mount["source"].replace("$", "$$"), ensure_ascii=False)
        target = json.dumps(mount["target"])
        lines.extend(
            [
                "      - type: bind",
                f"        source: {source}",
                f"        target: {target}",
                f"        read_only: {'true' if mount['access'] == 'ro' else 'false'}",
                "        bind:",
                "          create_host_path: false",
            ]
        )
    return lines


if __name__ == "__main__":
    config = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    issues = blockers(config.get("tool_config_mounts", []))
    if issues:
        raise SystemExit("\n".join(issues))
