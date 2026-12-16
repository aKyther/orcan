#!/usr/bin/env python3
"""Load / dump / discover orcan user config (JSON only — Python stdlib)."""

from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, NoReturn

JSON_NAME = "orcan.config.json"


class ConfigConflictError(ValueError):
    """The authored configuration changed since it was read."""


class ConfigSnapshot(dict):
    """JSON data plus an out-of-band revision; never written into user config."""

    def __init__(self, data: dict, path: Path, revision: bytes):
        super().__init__(data)
        self.path = path.resolve()
        self.revision = revision

    def copy(self):
        return ConfigSnapshot(self, self.path, self.revision)


@contextmanager
def config_write_lock(path: Path):
    """Serialize cooperating host writers, including aliases, without lock debris.

    Host CLI runs on Linux/macOS (including WSL); Studio on Windows delegates
    to one of these hosts. Lock the parent directory, not the replaced inode.
    """
    import fcntl

    descriptor = os.open(path.parent, os.O_RDONLY)
    try:
        deadline = time.monotonic() + 5
        while True:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(
                        "configuration is busy; retry after the current save"
                    )
                time.sleep(0.01)
        yield
    finally:
        os.close(descriptor)


def die(msg: str) -> NoReturn:
    print(f"Error: {msg}", file=sys.stderr)
    raise SystemExit(1)


def is_json_path(path: Path) -> bool:
    return path.suffix.lower() == ".json"


def discover_config(root: Path) -> Path | None:
    """Return orcan.config.json if present."""
    json_path = root / JSON_NAME
    if json_path.is_file():
        return json_path
    # Leftover YAML from older setups — point users at JSON.
    for name in ("orcan.config.yaml", "orcan.config.yml"):
        if (root / name).is_file():
            die(
                f"found {name}; host config is JSON-only. "
                f"Convert to {JSON_NAME} (e.g. yq -o=json {name} > {JSON_NAME}), "
                f"then run orcan sync"
            )
    return None


def snapshot_config(path: Path, revision: bytes) -> ConfigSnapshot:
    try:
        data = json.loads(revision)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid JSON in {path}: {exc}") from exc
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValueError(f"config root must be an object: {path}")
    return ConfigSnapshot(data, path, revision)


def load_config(path: Path) -> dict[str, Any]:
    if path.suffix.lower() in {".yaml", ".yml"}:
        die(f"YAML config is not supported ({path.name}). Use {JSON_NAME}.")
    if not is_json_path(path):
        die(f"unsupported config extension (use .json): {path}")
    try:
        return snapshot_config(path, path.read_bytes())
    except ValueError as exc:
        die(str(exc))


def load_config_or_create(path: Path) -> dict[str, Any]:
    """Snapshot an existing configuration or its absence for safe first save."""
    return (
        load_config(path)
        if path.is_file()
        else ConfigSnapshot({"workspaces": []}, path, b"")
    )


def dump_config(
    path: Path, data: dict[str, Any], *, expected: bytes | None = None
) -> None:
    if not is_json_path(path):
        die(f"unsupported config extension for write (use .json): {path}")
    # Preserve existing config aliases: replacing the link itself would stop
    # updates reaching the user's actual configuration.
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    if expected is None and isinstance(data, ConfigSnapshot):
        if data.path != path:
            raise ValueError("configuration path changed; reload before applying")
        expected = data.revision
    with config_write_lock(path):
        _dump_locked(path, data, expected)


def _dump_locked(path: Path, data: dict[str, Any], expected: bytes | None) -> None:
    pending = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            delete=False,
        ) as stream:
            pending = Path(stream.name)
            if path.exists():
                os.chmod(pending, stat.S_IMODE(path.stat().st_mode))
            stream.write(json.dumps(data, indent=2) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        actual = path.read_bytes() if path.exists() else b""
        if expected is not None and actual != expected:
            raise ConfigConflictError("configuration changed; reload before applying")
        os.replace(pending, path)
        if isinstance(data, ConfigSnapshot):
            data.revision = path.read_bytes()
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


def default_write_path(root: Path) -> Path:
    return root / JSON_NAME


def find_workspace(cfg: dict[str, Any], name: str) -> dict[str, Any] | None:
    """First workspaces[] entry whose name matches, or None."""
    for ws in cfg.get("workspaces") or []:
        if isinstance(ws, dict) and ws.get("name") == name:
            return ws
    return None
