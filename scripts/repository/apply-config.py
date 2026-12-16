#!/usr/bin/env python3
"""Apply orcan.config.json into runtime JSON, workspace artifacts, and Compose mounts."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import nullcontext
from pathlib import Path
from urllib.parse import quote

# Host scripts live next to this file.
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(
    0, str(Path(__file__).resolve().parents[2] / "docker/rootfs/usr/local/lib")
)
from config_io import config_write_lock, die, discover_config, dump_config
from config_io import load_config as load_user_config
from tool_config_mounts import blockers as tool_mount_blockers, compose_lines as tool_mount_lines
from host_config import HOST_PATH_FIELDS, host_environment
from host_config import resolve_settings as _resolved_runtime_settings
from orcan.identity import validate_identity
from orcan.review_settings import resolve_review
from orcan.storage_config import resolve as resolve_storage
from orcan.tab_roles import custom_profiles
from path_guards import (
    DEFAULT_DEVELOPER_WORKSPACES,
    PathGuardError,
    checked_project_dir,
    checked_workspace_project,
    is_sensitive_path,
)


def resolve_abs(path: str, label: str) -> Path:
    try:
        return checked_project_dir(path, must_exist=True, require_readable=True)
    except PathGuardError as exc:
        die(f"{label} {exc}")


def ensure_dir(path: Path, label: str) -> Path:
    try:
        resolved = checked_project_dir(path, must_exist=False)
    except PathGuardError as exc:
        die(f"{label} {exc}")
    resolved.mkdir(parents=True, exist_ok=True)
    return resolved


def load_config(path: Path) -> dict:
    return load_user_config(path)


def normalize_workspaces_raw(cfg: dict) -> list[dict]:
    if cfg.get("projects_dir"):
        die(
            "'projects_dir' was removed; use workspaces[] or workspace.projects[] "
            "(see orcan.config.example.json)"
        )

    raw_list = cfg.get("workspaces")
    if raw_list is not None:
        if not isinstance(raw_list, list):
            die("workspaces must be an array")
        return raw_list

    ws_raw = cfg.get("workspace")
    if isinstance(ws_raw, dict):
        merged = dict(ws_raw)
        if cfg.get("projects") and not merged.get("projects"):
            merged["projects"] = cfg["projects"]
        if merged.get("projects"):
            return [merged]

    if cfg.get("projects"):
        wrapper: dict = {}
        if isinstance(ws_raw, dict):
            wrapper.update(ws_raw)
        wrapper["projects"] = cfg["projects"]
        return [wrapper]

    die("config requires workspaces[], workspace.projects[], or legacy projects[]")


def default_workspace_root(ws_name: str, explicit: str) -> str:
    if explicit:
        return explicit
    return f"{DEFAULT_DEVELOPER_WORKSPACES.rstrip('/')}/{ws_name}"


def parse_projects(
    projects_raw: list,
    ws_root: str,
    label: str,
    *,
    repo_root: Path | None = None,
) -> list[dict]:
    if not isinstance(projects_raw, list) or not projects_raw:
        die(f"{label} must contain at least one project")

    projects: list[dict] = []
    seen_paths: set[str] = set()
    seen_names: set[str] = set()

    for i, item in enumerate(projects_raw):
        if not isinstance(item, dict):
            die(f"{label}[{i}] must be an object")
        if item.get("alias"):
            die(
                f"{label}[{i}].alias was removed; use name as the subdirectory "
                f"under the workspace root"
            )
        if item.get("mount"):
            die(
                f"{label}[{i}].mount was removed; all projects use path parity "
                f"(host path = container path) with a symlink under the workspace root"
            )
        if item.get("role"):
            die(f"{label}[{i}].role was removed; use name and path only")
        name = str(item.get("name") or "").strip()
        path = str(item.get("path") or "").strip()
        if not name or not path:
            die(f"{label}[{i}] requires name and path")
        if name in seen_names:
            die(f"duplicate project name in {label}: {name}")
        if ".." in Path(name).parts or name.startswith("/"):
            die(f"{label}[{i}].name must be a simple directory name (got: {name})")

        resolved = resolve_abs(path, f"{label}[{i}].path")
        path_key = str(resolved)
        if path_key in seen_paths:
            die(f"duplicate project path in {label}: {path_key}")
        if repo_root is not None:
            try:
                checked_workspace_project(resolved, repo_root)
            except PathGuardError as exc:
                die(f"{label}[{i}].path {exc}")
        seen_names.add(name)
        seen_paths.add(path_key)

        workspace_path = f"{ws_root.rstrip('/')}/{name}"

        if "windows" in item:
            die(
                f"{label}[{i}].windows is no longer supported; "
                'use root-level "tmux": {{ "initial_windows": … }} and rename tabs in tmux'
            )

        projects.append(
            {
                "name": name,
                "path": path_key,
                "workspace_path": workspace_path,
                "container_path": path_key,
            }
        )

    return projects


def build_workspace_entry(
    cfg: dict,
    ws_raw: dict,
    ws_index: int,
    ws_count: int,
    repo_root: Path,
    seen_names: set[str],
    seen_roots: set[str],
    seen_tmux: set[str],
) -> dict:
    if not isinstance(ws_raw, dict):
        die(f"workspaces[{ws_index}] must be an object")

    projects_raw = ws_raw.get("projects") or []
    label = f"workspaces[{ws_index}].projects"
    ws_name = str(ws_raw.get("name") or "").strip()
    if not ws_name and projects_raw:
        ws_name = str(
            projects_raw[0].get("name") or f"workspace-{ws_index + 1}"
        ).strip()
    if not ws_name:
        die(f"workspaces[{ws_index}] requires name (or projects[].name)")

    if ws_name in seen_names:
        die(f"duplicate workspace name: {ws_name}")
    seen_names.add(ws_name)

    if ws_raw.get("default_project") or cfg.get("default_project"):
        die(
            "default_project was removed; the agent starts in the workspace root. "
            "Agents start in the workspace root."
        )

    if ws_raw.get("mount_mode"):
        die(
            f"workspaces[{ws_index}].mount_mode was removed; all projects use path parity "
            f"with symlinks under {DEFAULT_DEVELOPER_WORKSPACES}/<name>"
        )

    explicit_root = str(ws_raw.get("root") or "").strip()
    if explicit_root:
        die(
            f"workspaces[{ws_index}].root was removed; workspace roots are always "
            f"{DEFAULT_DEVELOPER_WORKSPACES}/<name>"
        )
    ws_root = default_workspace_root(ws_name, "")
    if not ws_root.startswith("/"):
        die(f"workspaces[{ws_index}].root must be an absolute path (got: {ws_root})")
    if is_sensitive_path(ws_root):
        die(f"refusing sensitive workspaces[{ws_index}].root: {ws_root}")
    if ws_root in seen_roots:
        die(f"duplicate workspace root: {ws_root}")
    seen_roots.add(ws_root)

    meta_raw = str(ws_raw.get("meta_path") or "").strip()
    if meta_raw:
        die(
            f"workspaces[{ws_index}].meta_path was removed; workspace roots are always "
            f"{DEFAULT_DEVELOPER_WORKSPACES}/<name> (host meta: workspaces/<name>/)"
        )
    meta_path = ensure_dir(
        workspace_metadata_root(repo_root) / ws_name,
        f"workspace meta for {ws_name}",
    )

    if "tmux" in ws_raw:
        die(
            f"workspaces[{ws_index}].tmux was removed; tmux session name is always "
            f"the workspace name ({ws_name!r}). "
            f'Use root-level "tmux": {{ "initial_windows": … }} for window defaults only.'
        )

    tmux_name = ws_name
    if tmux_name in seen_tmux:
        die(f"duplicate tmux session name: {tmux_name}")
    seen_tmux.add(tmux_name)

    projects = parse_projects(projects_raw, ws_root, label, repo_root=repo_root)

    for p in projects:
        wp = p["workspace_path"]
        prefix = ws_root.rstrip("/") + "/"
        if not wp.startswith(prefix):
            die(
                f"internal error: project {p['name']!r} workspace_path {wp!r} "
                f"is not under workspace root {ws_root!r}"
            )

    workspace = {
        "name": ws_name,
        "root": ws_root,
        "meta_path": str(meta_path),
        "enabled": ws_raw.get("enabled", True) is not False,
        "tmux_session": tmux_name,
        "project_count": len(projects),
        "projects": projects,
    }
    return workspace


def workspace_metadata_root(repo_root: Path) -> Path:
    return Path(os.environ.get("ORCAN_WORKSPACES_DIR") or repo_root / "workspaces")


def primary_workspace(workspaces: list[dict]) -> dict:
    if not workspaces:
        return {"name": "", "root": "/home/developer", "meta_path": ""}
    for ws in workspaces:
        if ws.get("enabled") is not False:
            return ws
    return workspaces[0]


def prune_stale_workspace_metas(repo_root: Path, active_names: set[str]) -> None:
    """Remove workspaces/<name>/ dirs for workspaces no longer in config."""
    host_workspaces = workspace_metadata_root(repo_root)
    if not host_workspaces.is_dir():
        return
    for child in sorted(host_workspaces.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        if child.name in active_names:
            continue
        print(
            f"warning: removing stale workspace meta (no longer in orcan config): {child}",
            file=sys.stderr,
        )
        shutil.rmtree(child)


def main_repo_git_dir_from_worktree(project_path: Path) -> str | None:
    """Resolve a git worktree's shared `.git` *directory* by reading its pointer.

    A worktree's own `.git` is a plain *file* (not a directory) containing
    `gitdir: <main-repo>/.git/worktrees/<name>`. A normal repo (or a
    non-repo directory) has `.git` as a directory or nothing, so this only
    ever fires for genuine worktrees.

    Deliberately returns `<main-repo>/.git` only — never `<main-repo>`
    itself. Git worktree operations (commit, push, log, branch, fetch) only
    ever need the shared object database, refs, and per-worktree metadata
    under `.git`; they never need the main checkout's actual working-tree
    files. Mounting the whole main repo would let the agent browse and edit
    the main branch's files from inside a feature-branch worktree, which
    defeats the isolation `orcan context worktree create` exists to give —
    "work on this branch" should not silently also mean "and see main".

    Reads the pointer straight off disk instead of shelling out to `git`:
    at `orcan sync` time the whole point is that git doesn't work yet inside
    the worktree (its .git dir isn't mounted), so a git subprocess here
    would be circular. This also means it works for *any* worktree
    regardless of how it was created — a bare `git worktree add`, `orcan
    context worktree create`, or one made by an older Orcan version.
    """
    git_file = project_path / ".git"
    if not git_file.is_file():
        return None
    try:
        first_line = git_file.read_text(encoding="utf-8").splitlines()[0]
    except (OSError, IndexError, UnicodeDecodeError):
        return None
    if not first_line.startswith("gitdir:"):
        return None
    gitdir = Path(first_line.split(":", 1)[1].strip())
    if not gitdir.is_absolute():
        gitdir = (project_path / gitdir).resolve()
    # Standard worktree layout: <main-repo>/.git/worktrees/<name>
    if gitdir.parent.name == "worktrees" and gitdir.parent.parent.name == ".git":
        return str(gitdir.parent.parent)  # <main-repo>/.git — not the working tree
    return None


def worktree_git_dir_paths(project_paths: set[str]) -> set[str]:
    """`<main-repo>/.git` paths for every project path that is itself a git worktree.

    Without that shared .git dir also mounted at the same host path, every
    git command inside the worktree fails with "not a git repository",
    because its `.git` pointer resolves to a path the container can't see.
    Only `.git` is mounted, never the main checkout's working-tree files —
    see main_repo_git_dir_from_worktree() for why that boundary matters.
    """
    extra: set[str] = set()
    for raw in project_paths:
        git_dir = main_repo_git_dir_from_worktree(Path(raw))
        if git_dir:
            extra.add(git_dir)
    return extra


def managed_projects_root(env: dict | None = None) -> Path | None:
    """The stable, always-mounted project root (see docker-compose.yml).

    Set by sync-runtime.sh before apply-config.py runs (`ORCAN_PROJECTS_ROOT`,
    default ``${ORCAN_DATA}/sandbox``). Any project path already living
    under this root needs no bind entry of its own in the generated Compose
    overlay — it's already visible via the one stable base-compose mount —
    which is what lets adding/removing such a project skip the Compose
    recreate that a growing/shrinking bind-mount list would otherwise force.
    """
    raw = (
        (env if env is not None else os.environ).get("ORCAN_PROJECTS_ROOT", "").strip()
    )
    if not raw:
        return None
    return Path(raw)


def _is_under(child: Path, parent: Path) -> bool:
    """True if child is parent or lives under it, symlinks resolved on both sides.

    A project path is typically already fully resolved by the time it lands
    in config, while ``managed_root`` comes straight from
    ``$ORCAN_PROJECTS_ROOT`` as set by the user/environment. Comparing one
    resolved and one unresolved path with plain ``relative_to()`` silently
    fails (and misclassifies a managed project as unmanaged) whenever any
    component on the managed-root side is a symlink — e.g. a symlinked
    ``$HOME``.
    """

    def _resolved(p: Path) -> Path:
        try:
            return p.resolve()
        except OSError:
            return p

    try:
        _resolved(child).relative_to(_resolved(parent))
        return True
    except ValueError:
        return False


def write_compose_projects(
    workspaces: list[dict], repo_root: Path, managed_root: Path | None = None, storage_root: str = "", tool_mounts: list[dict[str, str]] | None = None
) -> str:
    """One bind for all workspace metas + parity binds for every project path.

    Paths already under `managed_root` are covered by the stable base-compose
    mount and deliberately excluded here — see managed_projects_root().
    """
    host_workspaces = ensure_dir(workspace_metadata_root(repo_root), "workspace metas root")
    metadata_mount = json.dumps(f"{host_workspaces}:{DEFAULT_DEVELOPER_WORKSPACES}", ensure_ascii=False)
    lines = [
        "# Generated by apply-config.py — do not edit by hand.",
        "services:",
        "  orcan:",
        "    volumes:",
        # Single parent mount — avoids per-workspace bind overlap / cross-visible trees.
        f"      - {metadata_mount}",
    ]

    if storage_root:
        quoted = json.dumps(storage_root)
        lines.extend(["      - type: bind", f"        source: {quoted}", f"        target: {quoted}", "        bind:", "          create_host_path: false"])

    parity_paths: set[str] = set()
    for ws in workspaces:
        for project in ws["projects"]:
            parity_paths.add(project["path"])

    parity_paths |= worktree_git_dir_paths(parity_paths)

    if managed_root is not None:
        parity_paths = {p for p in parity_paths if not _is_under(Path(p), managed_root)}

    if tool_mounts:
        issues = tool_mount_blockers(tool_mounts, (*parity_paths, managed_root, storage_root))
        if issues:
            die("\n".join(issues))
        lines.extend(tool_mount_lines(tool_mounts))

    for path in sorted(parity_paths):
        if storage_root and Path(path).is_relative_to(Path(storage_root)):
            continue
        # A plain YAML scalar treats a space followed by # as a comment.
        lines.append("      - " + json.dumps(f"{path}:{path}", ensure_ascii=False))
    return "\n".join(lines) + "\n"


def write_workspace_manifest(runtime: dict) -> dict:
    return {
        "workspaces": [
            {
                "name": ws["name"],
                "root": ws["root"],
                "meta_path": ws["meta_path"],
                "tmux_session": ws["tmux_session"],
                "project_count": ws["project_count"],
                "projects": ws["projects"],
            }
            for ws in runtime["workspaces"]
        ],
    }


def write_code_workspace(
    repo_root: Path,
    workspace: dict,
    projects: list[dict],
    *,
    suffix: str,
    use_container_paths: bool,
) -> Path:
    runtime_dir = Path(os.environ.get("ORCAN_RUNTIME_DIR") or repo_root / "mounts")
    runtime_dir.mkdir(parents=True, exist_ok=True)
    safe_name = quote(workspace["name"], safe="")
    out_path = runtime_dir / f"{safe_name}.{suffix}.code-workspace"

    ws_folder = workspace["root"] if use_container_paths else workspace["meta_path"]
    folders = [{"name": workspace["name"], "path": ws_folder}]
    for p in projects:
        folders.append(
            {
                "name": p["name"],
                "path": (p["container_path"] if use_container_paths else p["path"]),
            }
        )

    payload = {
        "folders": folders,
        "settings": {"files.exclude": {"**/.git": True}},
    }
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=runtime_dir, delete=False
    ) as stream:
        pending = Path(stream.name)
        try:
            stream.write(json.dumps(payload, indent=2) + "\n")
            stream.close()
            pending.replace(out_path)
        finally:
            pending.unlink(missing_ok=True)
    return out_path



def build_from_config(cfg: dict, repo_root: Path) -> dict:
    if cfg.get("default_project"):
        die("default_project was removed; agents start in the workspace root.")
    if cfg.get("default_workspace"):
        die("default_workspace was removed; list workspaces[] only (min. one entry)")

    raw_list = normalize_workspaces_raw(cfg)
    ws_count = len(raw_list)
    seen_names: set[str] = set()
    seen_roots: set[str] = set()
    seen_tmux: set[str] = set()

    workspaces: list[dict] = []
    for i, ws_raw in enumerate(raw_list):
        workspaces.append(
            build_workspace_entry(
                cfg, ws_raw, i, ws_count, repo_root, seen_names, seen_roots, seen_tmux
            )
        )

    primary_ws = primary_workspace(workspaces)
    container_project_dir = primary_ws["root"]

    try:
        identity = validate_identity(cfg.get("identity"))
        review = resolve_review(cfg)
    except (TypeError, ValueError) as error:
        die(str(error))
    runtime: dict = {
        "identity": identity,
        "workspaces": workspaces,
        **_resolved_runtime_settings(cfg),
    }

    if cfg.get("storage") is not None:
        runtime["storage"] = resolve_storage(cfg["storage"])
    if "review" in cfg:
        runtime["review"] = review
    project_paths = [p["path"] for ws in workspaces for p in ws["projects"]]

    return {
        "runtime": runtime,
        "project_dir": str(repo_root),
        "container_project_dir": container_project_dir,
        "project_paths": project_paths,
        "primary_workspace": primary_ws,
        "workspaces": workspaces,
    }


def synthesize_from_env(project_dir: str, repo_root: Path) -> dict:
    pd = resolve_abs(project_dir, "PROJECT_DIR")
    ws_name = pd.name
    ws_root = default_workspace_root(ws_name, "")
    meta_path = ensure_dir(workspace_metadata_root(repo_root) / ws_name, "workspace meta")
    projects = [
        {
            "name": pd.name,
            "path": str(pd),
            "workspace_path": f"{ws_root}/{pd.name}",
            "container_path": str(pd),
        }
    ]
    workspace = {
        "name": ws_name,
        "root": ws_root,
        "meta_path": str(meta_path),
        "enabled": True,
        "tmux_session": ws_name,
        "project_count": 1,
        "projects": projects,
    }
    runtime = {
        "workspaces": [workspace],
        **_resolved_runtime_settings({}),
    }
    return {
        "runtime": runtime,
        "project_dir": str(pd),
        "container_project_dir": ws_root,
        "project_paths": [str(pd)],
        "primary_workspace": workspace,
        "workspaces": [workspace],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        default="",
        help="Path to orcan.config.json (optional)",
    )
    parser.add_argument("--root", default="", help="Repository root")
    parser.add_argument("--project-dir", default="", help="Fallback PROJECT_DIR")
    parser.add_argument("--ensure-ownership-default", action="store_true")
    parser.add_argument("--export-workspace", metavar="NAME", help="Export one prepared workspace for VS Code")
    parser.add_argument("--container", action="store_true", help="Use container paths in the workspace export")
    args = parser.parse_args()

    root = Path(args.root or Path.cwd()).resolve()
    if args.export_workspace is not None:
        runtime_path = Path(os.environ.get("ORCAN_RUNTIME_DIR") or root / "mounts") / "runtime-config.json"
        if not runtime_path.is_file():
            die("runtime config not found; run orcan sync before exporting")
        runtime = json.loads(runtime_path.read_text(encoding="utf-8"))
        for workspace in runtime["workspaces"]:
            if workspace["name"] == args.export_workspace:
                print(write_code_workspace(
                    root, workspace, workspace["projects"],
                    suffix="container" if args.container else "host",
                    use_container_paths=args.container,
                ))
                return
        die(f"workspace not found: {args.export_workspace}")
    if args.container:
        parser.error("--container requires --export-workspace")

    config_path = Path(args.config) if args.config else None
    if config_path is not None and not config_path.is_absolute():
        config_path = (root / config_path).resolve()
    if config_path is None:
        config_path = discover_config(root)

    if config_path and not config_path.is_file():
        config_path = None
    config = load_config(config_path) if config_path else {}
    host = None
    if args.ensure_ownership_default:
        # Sync needs the resolved roots to generate its artifacts, but not a
        # second host settings process before this one.
        host = host_environment(config, root)
        os.environ.update({name: host[name] for name in HOST_PATH_FIELDS.values()})
        Path(host["ORCAN_PROJECTS_ROOT"]).mkdir(parents=True, exist_ok=True)

    runtime_dir = Path(os.environ.get("ORCAN_RUNTIME_DIR") or root / "mounts")
    workspaces_dir = workspace_metadata_root(root)
    runtime_path = runtime_dir / "runtime-config.json"
    compose_path = runtime_dir / "compose-projects.generated.yml"
    manifest_path = workspaces_dir / "index.json"

    if config_path:
        built = build_from_config(config, root)
        print(f"Applied config: {config_path}")
    else:
        project_dir = args.project_dir or os.environ.get("PROJECT_DIR") or str(root)
        built = synthesize_from_env(project_dir, root)
        print("No CONFIG file; synthesized single-repo workspace from PROJECT_DIR")
    if host is None:
        host = host_environment(config, root, built["runtime"])

    try:
        profiles = custom_profiles(root / "roles")
    except (OSError, ValueError) as error:
        die(f"role profiles: {error}")
    if profiles:
        built["runtime"]["tab_roles"] = profiles
        for identifier, profile in profiles.items():
            if profile is None:
                print(f"Warning: invalid Orcan role profile {identifier!r}", file=sys.stderr)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    identity_path = runtime_dir / "frozen-identity.json"
    identity = built["runtime"].get("identity")
    if identity_path.is_symlink():
        die("container identity record must not be a symlink")
    if identity_path.exists():
        frozen = json.loads(identity_path.read_text(encoding="utf-8"))
        if frozen != identity:
            die("container identity is immutable; create a replacement container")
    else:
        if identity and not os.environ.get("ORCAN_STUDIO_CREATE_RUNTIME"):
            die("identity can only be assigned during Studio container creation")
        with identity_path.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(identity, indent=2) + "\n")
    workspaces_dir.mkdir(parents=True, exist_ok=True)
    active_names = {
        ws["name"] for ws in built["workspaces"] if ws.get("enabled") is not False
    }
    ownership_config = (
        config_path
        if args.ensure_ownership_default and config_path and config_path.is_file()
        else None
    )
    lock = nullcontext()
    ownership = config.get("ownership")
    expected_config = None
    if ownership_config is not None and (
        not isinstance(ownership, dict) or "excluded_paths" not in ownership
    ):
        # Persist only after validation, before publishing files checked against
        # the authored configuration's mtime by setup and startup preflight.
        status = subprocess.run(
            [
                sys.executable, str(Path(__file__).with_name("data-ownership.py")),
                "--config", str(ownership_config), "--check-only", "--ensure-default",
            ],
            check=False,
        ).returncode
        if status:
            raise SystemExit(status)
        expected_config = {
            **config,
            "ownership": {**(ownership or {}), "excluded_paths": ["$ORCAN_PROJECTS_ROOT"]},
        }
    if ownership_config is not None:
        lock = config_write_lock(ownership_config.resolve())
    project_overlay = write_compose_projects(
        built["workspaces"], root, Path(host["ORCAN_PROJECTS_ROOT"]), host["ORCAN_STORAGE_ROOT"],
        built["runtime"].get("tool_config_mounts"),
    )
    with lock:
        if ownership_config is not None:
            current_config = load_config(ownership_config)
            # The default may be left in memory when the JSON is read-only.
            if current_config.revision != config.revision:
                # JSON distinguishes booleans from numbers, unlike dict equality.
                if expected_config is None or json.dumps(
                    current_config, sort_keys=True
                ) != json.dumps(expected_config, sort_keys=True):
                    die("configuration changed during sync; run orcan sync again")
        prune_stale_workspace_metas(root, active_names)
        runtime_path.write_text(
            json.dumps(built["runtime"], indent=2) + "\n", encoding="utf-8"
        )
        compose_path.write_text(project_overlay, encoding="utf-8")
        manifest_path.write_text(
            json.dumps(write_workspace_manifest(built["runtime"]), indent=2) + "\n",
            encoding="utf-8",
        )

    if os.environ.get("ORCAN_PLUGINS_DIR"):
        plugins_parent = Path(host["ORCAN_PLUGINS_DIR"])
        namespace = os.environ.get("ORCAN_NAMED_INSTANCE") or "default"
        for plugin, settings in built["runtime"]["plugins"].items():
            folder = "executor" if plugin == "redis" else plugin
            target = ensure_dir(plugins_parent / folder / namespace, f"{plugin} settings")
            if plugin == "cockpit":
                settings = settings | built["runtime"].get("cockpit", {})
            snapshot = target / "settings.json"
            if snapshot.is_symlink():
                die(f"generated plugin settings must not be a symlink: {snapshot}")
            dump_config(snapshot, settings)

    primary_ws = built["primary_workspace"]
    print(f"PROJECT_DIR={built['project_dir']} (orchestrator home)")
    print(
        f"WORKSPACE_ROOT={primary_ws['root']} (agent/tmux start directory in container)"
    )
    print(f"workspaces: {len(built['workspaces'])} (one tmux session each)")
    for ws in built["workspaces"]:
        print(f"  - {ws['name']} @ {ws['root']} (repos={ws['project_count']})")
        print(f"    meta: {ws['meta_path']}")
        for p in ws["projects"]:
            print(f"      {p['name']}: {p['path']} (symlink → {p['workspace_path']})")
    print(f"runtime config: {runtime_path}")
    print(f"compose mounts: {compose_path}")


if __name__ == "__main__":
    main()
