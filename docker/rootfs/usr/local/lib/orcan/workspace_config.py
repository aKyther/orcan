"""Workspace configuration shared with the latency-sensitive tmux menu."""

import json
import os
from collections.abc import Iterator

DEFAULT_CONFIG = "/etc/orcan/config.json"


def load_config(path: str | os.PathLike[str] | None = None) -> dict:
    cfg_path = path or os.environ.get("ORCAN_CONFIG") or DEFAULT_CONFIG
    with open(cfg_path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"config root must be an object: {cfg_path}")  # noqa: TRY004 - invalid JSON value
    return data


def iter_workspaces(cfg: dict) -> Iterator[dict]:
    """Yield enabled workspaces with normalized name/root/tmux_session/projects."""
    workspaces = cfg.get("workspaces") or []
    if not workspaces:
        legacy = cfg.get("workspace") or {}
        projects = cfg.get("projects") or []
        if legacy or projects:
            merged = dict(legacy) if isinstance(legacy, dict) else {}
            merged.setdefault("projects", projects)
            workspaces = [merged]

    for ws in workspaces:
        if not isinstance(ws, dict):
            continue
        if ws.get("enabled") is False:
            continue
        name = str(ws.get("name") or "workspace").strip() or "workspace"
        root = str(ws.get("root") or "").strip()
        session = str(ws.get("tmux_session") or ws.get("tmux") or name).strip() or name
        projects = ws.get("projects") if isinstance(ws.get("projects"), list) else []
        yield {
            "name": name,
            "root": root,
            "tmux_session": session,
            "projects": projects,
            "raw": ws,
        }
