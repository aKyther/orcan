"""Resolve JSON settings for host commands without reading dotenv files."""
from __future__ import annotations

import math
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "docker/rootfs/usr/local/lib"))
from config_io import die
from defaults import PROCESS_DEFAULTS, RESOURCE_DEFAULTS, TMUX_DEFAULTS
from orcan.executor_config import ENVIRONMENT
from orcan.plugin_registry import resolve as resolve_plugins
from orcan.storage_config import resolve as resolve_storage
from path_guards import checked_project_dir


def resolve_settings(cfg: dict) -> dict:
    """Resolve core settings and project validated plugin values for legacy consumers."""
    try:
        plugins = resolve_plugins(cfg)
    except ValueError as error:
        die(str(error))
    ttyd = {key:value for key,value in plugins["ttyd"].items() if key not in {"enabled", "authentication"}}
    resources = cfg.get("resources") or {}
    if not isinstance(ttyd, dict) or not isinstance(resources, dict):
        die("ttyd and resources must be objects")

    tmux_cfg = cfg.get("tmux") if isinstance(cfg.get("tmux"), dict) else {}
    history_limit = tmux_cfg.get("history_limit", TMUX_DEFAULTS["history_limit"])
    if type(history_limit) is not int or not 1000 <= history_limit <= 200000:
        die("tmux.history_limit must be an integer from 1000 to 200000")
    initial_windows = int(
        tmux_cfg.get("initial_windows", TMUX_DEFAULTS["initial_windows"])
    )
    initial_windows = max(1, min(9, initial_windows))
    window_prefix = str(
        tmux_cfg.get("window_prefix") or TMUX_DEFAULTS["window_prefix"]
    ).strip() or str(TMUX_DEFAULTS["window_prefix"])
    cockpit = cfg.get("cockpit", {})
    if not isinstance(cockpit, dict) or set(cockpit) - {
        "pty_read_bytes",
        "pty_read_ms",
        "pty_chunk_bytes",
        "peek_chars",
    }:
        die(
            "cockpit supports pty_read_bytes, pty_read_ms, pty_chunk_bytes and peek_chars"
        )
    for key, (minimum, maximum) in {
        "pty_read_bytes": (4096, 1048576),
        "pty_read_ms": (1, 50),
        "pty_chunk_bytes": (4096, 65536),
        "peek_chars": (256, 8192),
    }.items():
        if key in cockpit and (
            type(cockpit[key]) is not int or not minimum <= cockpit[key] <= maximum
        ):
            die("Invalid cockpit budget: " + key)
    executor = {key: plugins["redis"][key] for key in ENVIRONMENT}
    return {
        **({"cockpit": cockpit} if cockpit else {}),
        "executor": executor,
        "plugins": plugins,
        "tmux": {
            "initial_windows": initial_windows,
            "history_limit": history_limit,
            "window_prefix": window_prefix,
        },
        "ttyd": ttyd,
        "resources": {
            "cpus": resources.get("cpus", RESOURCE_DEFAULTS["cpus"]),
            "memory": str(resources.get("memory", RESOURCE_DEFAULTS["memory"])),
            "shm_size": str(resources.get("shm_size", RESOURCE_DEFAULTS["shm_size"])),
            "tmpfs_size": str(
                resources.get("tmpfs_size", RESOURCE_DEFAULTS["tmpfs_size"])
            ),
        },
    }


HOST_PATH_FIELDS = {
    "data_root": "ORCAN_DATA",
    "cache_root": "ORCAN_CACHE_DIR",
    "projects_root": "ORCAN_PROJECTS_ROOT",
    "workspaces_root": "ORCAN_WORKSPACES_DIR",
    "runtime_root": "ORCAN_RUNTIME_DIR",
    "dotfiles_root": "ORCAN_DOTFILES_DIR",
    "plugins_root": "ORCAN_PLUGINS_DIR",
}


def host_paths(cfg: dict, home: Path) -> dict[str, str]:
    """Resolve the writable host roots and retain existing installation paths."""
    legacy_home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "orcan"
    instance = os.environ.get("ORCAN_NAMED_INSTANCE")
    if instance and not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", instance):
        die("invalid named instance for host paths")
    default_home = legacy_home / "instances" / instance if instance else legacy_home
    standard_home = home.resolve() == default_home.resolve()
    legacy_data = any((legacy_home / directory).exists() for directory in (
        "cache", "sandbox", "history", "codex", "claude", "cursor",
        "cursor-app", "gemini", "copilot",
    ))

    def configured(key, default):
        value = cfg.get(key) or os.environ.get(HOST_PATH_FIELDS[key]) or str(default)
        if not isinstance(value, str) or not Path(value).is_absolute() or any(c in value for c in "\n\r$`"):
            die(f"{key} must be an absolute path without shell expansions")
        checked_project_dir(value, must_exist=False)
        return Path(value)

    data = configured("data_root", legacy_home if legacy_data or not standard_home else Path.home() / ".orcan")
    instance_root = data / "instances" / instance if instance else data
    legacy_layout = not standard_home or data == legacy_home
    workspaces = home / "workspaces"
    runtime = home / "mounts"
    paths = {
        "data_root": data,
        "cache_root": configured("cache_root", data / ("cache" if (data / "cache").is_dir() or legacy_layout else ".cache")),
        "projects_root": configured("projects_root", data / "sandbox"),
        "workspaces_root": configured("workspaces_root", workspaces if legacy_layout or workspaces.is_dir() else instance_root / "workspaces"),
        "runtime_root": configured("runtime_root", runtime if legacy_layout or runtime.is_dir() else instance_root / "mounts"),
        "plugins_root": configured("plugins_root", data / "plugins"),
        "dotfiles_root": configured("dotfiles_root", data / "dotfiles" if (data / "dotfiles").is_dir() or legacy_layout else home / "dotfiles"),
    }
    return {HOST_PATH_FIELDS[key]: str(path) for key, path in paths.items()}


def host_environment(cfg: dict, home: Path, runtime: dict | None = None) -> dict[str, str]:
    """Map known JSON fields to process variables; never accept arbitrary exports."""
    settings = resolve_settings(cfg)
    for section in ("ttyd", "resources", "executor"):
        if section in cfg and not isinstance(cfg[section], dict):
            die(section + " must be an object")
    cpus = settings["resources"]["cpus"]
    if isinstance(cpus, bool) or not isinstance(cpus, (int, float)) or not math.isfinite(cpus) or cpus <= 0:
        die("resources.cpus must be a positive number")
    if not isinstance(cfg.get("timezone", "UTC"), str):
        die("timezone must be a string")
    paths = host_paths(cfg, home)
    try:
        storage = resolve_storage(cfg.get("storage"))
    except ValueError as error:
        die(str(error))
    image = cfg.get("image", "orcan:latest")
    if not isinstance(image, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/:@-]*", image):
        die("invalid configured Docker image reference")
    registry = cfg.get("registry", {})
    if not isinstance(registry, dict) or set(registry) - {"host", "repository", "tag"}:
        die("registry supports host, repository and tag")
    if any(not isinstance(value, str) or any(c.isspace() for c in value) for value in registry.values()):
        die("registry values must be strings without whitespace")
    root = Path(paths["ORCAN_RUNTIME_DIR"])
    workspaces = (runtime or {}).get("workspaces", [])
    ws = next((ws for ws in workspaces if ws.get("enabled") is not False), {})
    namespace = os.environ.get("ORCAN_NAMED_INSTANCE") or "default"
    plugin_root = Path(paths["ORCAN_PLUGINS_DIR"])
    executor_legacy = Path(paths["ORCAN_DATA"]) / "history" / "executor" / namespace
    has_legacy_executor = executor_legacy.is_dir() and any(executor_legacy.iterdir())
    result = {
        "IMAGE_LOCAL": image,
        "IMAGE_REGISTRY": registry.get("host", "ghcr.io"),
        "IMAGE_REPOSITORY": registry.get("repository", "akyther/orcan"),
        "IMAGE_TAG": registry.get("tag", ""),
        **paths,
        "ORCAN_COCKPIT_DATA_DIR": str(plugin_root / "cockpit" / namespace),
        "ORCAN_EXECUTOR_DATA_DIR": str(executor_legacy if has_legacy_executor else plugin_root / "executor" / namespace),
        "ORCAN_EXECUTOR_CONTAINER_DIR": (
            "/home/developer/.local/share/orcan/history/executor/" + namespace
            if has_legacy_executor
            else "/home/developer/.local/share/orcan/plugins/executor"
        ),
        "ORCAN_STORAGE_ROOT": storage["path"],
        "ORCAN_STORAGE_MOUNT": (storage["mount_path"] or storage["path"]) if storage["path"] else "",
        "ORCAN_STORAGE_REQUIRE_MOUNT": int(storage["require_mount"]),
        "ORCAN_SCRATCH_DIR": str(Path(storage["path"]) / "orcan" / (os.environ.get("ORCAN_NAMED_INSTANCE") or "default") / "scratch") if storage["path"] else "",

        "PROJECT_DIR": str(home),
        "CONTAINER_PROJECT_DIR": ws.get("root", "/home/developer"),
        "ORCAN_CONFIG_HOST": str(root / "runtime-config.json"),
        "ORCAN_CONFIG": "/etc/orcan/config.json",
        "ORCAN_COMPOSE_PROJECTS": str(root / "compose-projects.generated.yml"),
        "ORCAN_WORKSPACE_MANIFEST": str(Path(paths["ORCAN_WORKSPACES_DIR"]) / "index.json"),
        "WORKSPACE_ROOT": ws.get("root", "/home/developer"),
        "WORKSPACE_NAME": ws.get("name", ""),
        "WORKSPACE_META_PATH": ws.get("meta_path", ""),
        "TMUX_HISTORY_LIMIT": settings["tmux"]["history_limit"],
        "USER_UID": os.getuid(), "USER_GID": os.getgid(),
        "DOCKER_GID": Path("/var/run/docker.sock").stat().st_gid if Path("/var/run/docker.sock").exists() else 999,
        "TZ": cfg.get("timezone", "UTC"),
        "ORCAN_EXECUTOR_BIND": settings["plugins"]["redis"]["bind"],
        "ORCAN_EXECUTOR_PORT": settings["plugins"]["redis"]["port"],
    }
    for key, value in settings["ttyd"].items():
        result["TTYD_" + key.upper()] = value
    for key, variable in {"cpus": "CPUS", "memory": "MEMORY", "shm_size": "SHM_SIZE", "tmpfs_size": "TMPFS_SIZE"}.items():
        result[variable] = settings["resources"][key]
    resources = cfg.get("resources", {})
    for key, default in PROCESS_DEFAULTS.items():
        value = resources.get(key, default)
        if type(value) is not int or value < 1024:
            die("resources." + key + " must be an integer >= 1024")
        result["ULIMIT_" + key.upper()] = value
    for key, variable in ENVIRONMENT.items():
        value = settings["executor"][key]
        result[variable] = int(value) if isinstance(value, bool) else value
    for key, value in result.items():
        if not isinstance(value, (str, int, float)) or isinstance(value, bool) or "\x00" in str(value):
            die("invalid host setting: " + key)
    return {key: str(value) for key, value in result.items()}
