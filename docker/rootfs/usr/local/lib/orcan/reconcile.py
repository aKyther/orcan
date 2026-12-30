"""Filesystem reconciliation: workspace symlinks, manifests, agent context.

The single implementation for "make the on-disk workspace trees match
orcan.config.json" — used both at container boot (``init-workspace``, once)
and on demand (``orcan-runtime-reconcile``, any time after a live config
change). Same function, two call sites: startup is just the first
reconcile, not a separate code path.

Idempotent: re-running with an unchanged config produces the same on-disk
state and reports no new creates/removes.

Destructive, by design: a workspace dropped from config is not archived on
the next reconcile — its entire on-disk tree is ``shutil.rmtree``'d, not just
the managed symlinks/manifest this module writes. That includes anything a
human or agent left there directly: ``.orcan/session-brief.md``, agent-inbox
tasks (``.orcan/tasks/``). There is no undo — see ``apply_workspaces()`` below and
docs/en/reference/security.md ("Mount layout tradeoffs").
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_DEFAULTS_ROOT = Path("/opt/cursor-defaults/templates/workspace")

# Every workspace root is always "<this>/<name>" (apply-config.py's
# DEFAULT_DEVELOPER_WORKSPACES) — scanning it directly means a workspace
# removed from config still gets pruned even if it was the *only* one that
# used to live there (deriving the scan root purely from the surviving
# workspace list would miss that case).
DEVELOPER_WORKSPACES_ROOT = Path("/home/developer/workspaces")

_KEEP_FILES = {
    "AGENTS.md",
    "CLAUDE.md",
    "README.workspace.md",
    ".manifest.json",
}


@dataclass
class WorkspaceReport:
    name: str
    root: str
    repo_count: int
    symlinks_created: list[str] = field(default_factory=list)
    symlinks_removed: list[str] = field(default_factory=list)
    dirs_relocated: list[str] = field(default_factory=list)
    skipped_missing_repos: list[str] = field(default_factory=list)


@dataclass
class ReconcileReport:
    workspaces: list[WorkspaceReport] = field(default_factory=list)
    stale_workspace_dirs_removed: list[str] = field(default_factory=list)

    def total_repos(self) -> int:
        return sum(w.repo_count for w in self.workspaces)

    def changed(self) -> bool:
        return bool(self.stale_workspace_dirs_removed) or any(
            w.symlinks_created or w.symlinks_removed or w.dirs_relocated
            for w in self.workspaces
        )


def iter_enabled_workspaces(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    workspaces = cfg.get("workspaces") or []
    if not workspaces:
        legacy = cfg.get("workspace") or {}
        if legacy.get("enabled") is False:
            return []
        projects = cfg.get("projects") or []
        if legacy or projects:
            merged = dict(legacy)
            merged.setdefault("projects", projects)
            workspaces = [merged]
    return [ws for ws in workspaces if ws.get("enabled") is not False]


def _resolve_path(path: Path) -> Path:
    try:
        return path.resolve()
    except OSError:
        return path


def _prepare_symlink_target(target: Path, src: Path) -> tuple[bool, str | None]:
    """Clear *target* so ``symlink_to(src)`` can run.

    Project slots under a workspace root must always be symlinks — a real
    directory there (legacy layout, manual clone, pre-worktree checkout) is
    relocated to ``<name>.orcan-reconcile-bak`` rather than left blocking.

    Returns ``(ready, backup_path)``. *backup_path* is set when a directory
    was moved aside.
    """
    if not target.exists() and not target.is_symlink():
        return True, None

    if target.is_symlink() or target.is_file():
        if target.is_symlink() and _resolve_path(target) == _resolve_path(src):
            return False, None
        target.unlink()
        return True, None

    if target.is_dir():
        if _resolve_path(target) == _resolve_path(src):
            return False, None
        bak = target.with_name(f"{target.name}.orcan-reconcile-bak")
        if bak.exists():
            suffix = 2
            while bak.exists():
                bak = target.with_name(f"{target.name}.orcan-reconcile-bak-{suffix}")
                suffix += 1
        try:
            target.rename(bak)
        except OSError as exc:
            print(
                f"skip: could not relocate blocking directory {target}: {exc}",
                file=sys.stderr,
            )
            return False, None
        print(
            f"replaced real directory with backup: {target} -> {bak}",
            file=sys.stderr,
        )
        return True, str(bak)

    return True, None


def _write_if_changed(path: Path, content: str) -> None:
    """Skip the write (and the mtime bump) when content is already current.

    Called on every reconcile (container boot *and* every `orcan sync` against
    a live container), so an unchanged workspace should cost no disk I/O.
    """
    try:
        if path.read_text(encoding="utf-8") == content:
            return
    except OSError:
        pass
    path.write_text(content, encoding="utf-8")


def _seed_agent_ignores(
    root: Path, defaults_root: Path, agents: set[str], templates_cache: dict
) -> None:
    from orcan.agent_context import sync_files

    templates = defaults_root.parent
    sync_files(
        root,
        {
            ".cursorignore": ("cursor", templates / "cursorignore"),
            ".cursorindexingignore": ("cursor", templates / "cursorindexingignore"),
            ".claudeignore": ("claude", templates / "claudeignore"),
            ".claude/settings.json": ("claude", templates / "claude/settings.json"),
            ".cursor/rules/workspace-context.mdc": (
                "cursor",
                defaults_root / ".cursor/rules/workspace-context.mdc",
            ),
        },
        agents,
        refresh=frozenset({".claude/settings.json"}),
        templates=templates_cache,
    )


def _write_agents_md(
    root: Path,
    ws: dict[str, Any],
    projects: list[dict[str, Any]],
    identity: dict | None = None,
    agents: set[str] | None = None,
    storage: dict | None = None,
) -> None:
    agents = agents or set()
    name = ws.get("name") or "workspace"
    session = ws.get("tmux_session") or name
    rows = []
    for item in projects:
        pname = (item.get("name") or "").strip() or "?"
        path = (item.get("path") or "").strip() or "?"
        link = (
            item.get("workspace_path")
            or item.get("container_path")
            or f"{root}/{pname}"
        )
        rows.append(f"| `{pname}` | `{path}` | `{link}` |")
    if not rows:
        rows.append("| — | — | — |")

    if len(rows) > 12:
        rows = rows[:12] + [f"| +{len(rows) - 12} more | See `.manifest.json` | |"]

    context_pack_rows = [
        "| `.manifest.json` | Paths / symlinks (source of truth) |",
        "| `AGENTS.md` | Shared workspace instructions |",
        *(
            ["| `CLAUDE.md` | Claude workspace instructions |"]
            if "claude" in agents
            else []
        ),
        *(
            [
                "| `.cursorignore` / `.cursorindexingignore` | Cursor exclusions |",
                "| `.cursor/rules/` | Lasting Cursor rules |",
            ]
            if "cursor" in agents
            else []
        ),
        *(
            [
                "| `.claudeignore` / `.claude/settings.json` | Claude exclusions + denies |"
            ]
            if "claude" in agents
            else []
        ),
        "| `.orcan/session-brief.md` | Optional handoff (only if created) |",
    ]

    from orcan.publication import PUBLICATION

    body = "\n".join(
        [
            "<!-- Generated by orcan reconcile (init-workspace / orcan-runtime-reconcile).",
            "     Repository instructions and custom files are preserved. -->",
            "",
            f"# AGENTS.md — {name}",
            "",
            "Orcan manages workspace context and local processes, not models/providers.",
            "Read this file, `.manifest.json`, then the current `.orcan/session-brief.md` if it exists.",
            "After entering a repository, that project's `AGENTS.md` / `CLAUDE.md` is SoT for its work.",
            "User goals and repository instructions take priority over stored notes or tool suggestions.",
            "",
            "## Context pack",
            "",
            "| File | Role |",
            "| --- | --- |",
            *context_pack_rows,
            "",
            "## Working rules",
            "",
            "- Work in the target repository; keep changes surgical and preserve unrelated edits.",
            "- Do not read/search `.env`, keys, credentials or secrets. Respect the installed agents’ ignores.",
            "- Prefer uv-managed Python dependencies; never install into system Python.",
            "- Run checks appropriate to the changed behavior; report pending/skipped checks honestly.",
            "- Preserve agent worktrees. Use canonical project paths for Docker mounts, not workspace symlinks.",
            "- Use `orcan-init-project PATH` explicitly to seed installed agents’ missing project files.",
            "- Do not create PLAN/TODO/SUMMARY note files. Use the brief for handoff and explicit knowledge notes.",
            "- Keep custom repository rules.",
            "",
            PUBLICATION,
            "",
            "- Delegate only when requested by the user or repository instructions. For the built-in assistant role, an implementation request itself authorizes the coder handoff below.",
            "- The built-in assistant always routes code, tests and fixes to one ready coder through Orcan, even without a named recipient. Report a missing, busy or ambiguous coder and never edit yourself. Discussion or a prompt alone triggers no delivery. Review, publication and deployment require separate authorization.",
            "",
            "## Shared engineering decisions",
            "",
            "- Keep one owner for each deliverable. Prefer simple instructions and existing tools. Add machinery only for a demonstrated gap and weigh its maintenance cost.",
            "- Check suggestions against evidence. Keep unrelated ideas separate and hand off only the decisions, risks and results the recipient needs.",
            "",
            "## Compact local checks",
            "",
            "- Use the project test command and its quiet mode first when available. Start with the smallest relevant cases, then cover the risks and all required checks.",
            "- Keep the real exit status, warnings, required reports and isolation. Keep successful logs out of model context. Inspect only relevant failure details and avoid automatic reruns.",
            "- Optional for noisy local tests: if `orcan-verify --help` works, use `orcan-verify -- COMMAND ...` with one temporary JUnit XML at `{junit}` only when logs and warnings can be discarded. It runs in place without isolation.",
            "- Report scope, counts and checkout state. Flag missing evidence, unexpected skips and empty runs. For concurrent edits, use an approved isolated checkout or a ready executor for the exact commit, or report the limitation.",
            "",
            "## Agent review",
            "",
            "- When the user directs a message, work assignment, or review request to an agent named by role or exact tab name, that request authorizes sending it in the same turn. Include the requested scope, limits and any instructions to coordinate with another agent.",
            "- Resolve the named role or tab to a recipient. If there is no unique match, ask which tab to use. Check that the selected pane is ready, send with the Orcan message command below, and report delivery. If the pane is unavailable, report the blocker.",
            "- Keep an explicit request for a draft or copy-ready prompt in chat.",
            "- Use the exact current window name, such as reviewer, for the existing agent. Its numeric index only describes its position. See [Agent review and handoffs](https://akyther.github.io/orcan/latest/guides/settings/#agent-review) for in-tab review, managed review, and delivery recovery.",
            "- For authorized tab review, send the base and target SHAs, scope, acceptance case, checks, exact reply window and any explicit limit. Specify a single review or an authorized fix cycle. No round count is required. Send only to a named pane ready for input.",
            "- In tab messages, return APPROVED, CHANGES_REQUESTED or BLOCKED with the reviewed SHA, evidence and gaps to the designated reply window. These labels guide people and agents. Managed review keeps its own first line: APPROVE, CHANGES_REQUESTED or an authorized QUESTION.",
            "- A single tab review stays single. An authorized tab fix cycle has no default round limit. Stop on APPROVED, BLOCKED, no new diff, reaching the user’s limit, withdrawn authorization or repeated disagreement without progress. Never extend the round limit yourself.",
            "- After CHANGES_REQUESTED, address only confirmed blockers and regressions. Before each fix, the coder checks authorization, reviewer availability and any explicit limit. If another review is unavailable, stop before editing and report the blocker.",
            "- The coder sends each ready revision to the reviewer and waits for the verdict before further edits. The reviewer independently checks each new revision. Approval covers only that revision. If review becomes impossible after editing, report PENDING_FINAL_REVIEW, reviewed and current SHAs and the last verdict. Stop edits and publication.",
            "- Review, commits and publication each require authorization.",
            "- Authorization to consult covers performing the review and returning findings. Further delegation or file edits require user authorization that covers those actions.",
            "- Use `./bin/orcan settings review` from the Orcan source checkout, or `orcan settings review` from an updated host installation. Inside a container built with the review command, use `orcan-review` with the same subcommands.",
            "- Use the applicable command with `message --to TAB --text TEXT` for untracked requests and replies. It submits the pasted text with Enter. For a tracked request, use the supplied reply command once instead. The examples below use the container entry point.",
            "- If the user asks for an isolated review or for a client or model different from the one in the reviewer tab, start a separate process with `orcan-review start --base REF --revision SHA --notes TEXT`. Use `--client claude` or `--client codex` and `--model MODEL` for explicit overrides. The named revision must be available locally. For `start`, `next` and `answer`, read the result in the current tab, or use `--reply-to TAB` to send it to another ready tab. If the chosen client or model is unavailable or fails, report the error and obtain authorization before changing the selection or making another potentially billable attempt.",
            "- Managed `start` defaults to one round. Pass `--rounds N` only for an explicitly authorized managed cycle. Use `orcan-review next --notes TEXT` only after CHANGES_REQUESTED, when a new committed diff has not yet been reviewed and the cycle has a round left.",
            "- If the user authorizes clarifications, pass `--questions N` at start. When a QUESTION is pending, relay it to the author. Use `orcan-review answer --text TEXT` only after the author replies and the cycle has a question reply left.",
            "- Managed review stops on approval, an unchanged diff or the limit. Settings caps rounds (default five), question replies and Claude budget. These caps never authorize extra paid calls.",
            "- Finish or close the cycle before starting another. If tmux delivery fails or the intended tab is unavailable, pause the cycle until the target is confirmed ready. Retry delivery of the pending request or the saved result only, without rerunning review.",
            "",
            "## Orcan project environments",
            "",
            "- For Python projects, use `uv run` through Orcan's configured tool entry point.",
            "- Use the container venv selected by `UV_PROJECT_ENVIRONMENT`. Ignore host",
            "  `.venv` directories and preserve their contents.",
            "- Keep installed dependencies, build outputs and tool caches out of worktrees.",
            "- Use Orcan's workspace/project paths and isolate outputs of parallel runs.",
            "- Use Orcan's `gradle`, `orcan-project-tool ./gradlew`, or `sbt` for JVM builds.",
            "- Use Orcan's `cargo`. Keep `CARGO_TARGET_DIR` under the project runtime.",
            "- Install local npm/pnpm dependencies only in an isolated project view.",
            "- Leave shared package cache maintenance to Orcan.",
            "- If a tool still writes into the worktree, report the unsupported invocation.",
            "",
            "## Handoff and selective memory",
            "",
            "At session start or resume, read the current brief if present and not already supplied by a hook. Check its goal against the user’s request and verify any stale state.",
            "Before your final reply after material work, update the brief yourself. Do this for implementation, substantive investigation or a blocker that another session may need to pick up. Skip brief updates for routine questions or acknowledgements.",
            "Run `orcan-compact --check --workspace WORKSPACE_ROOT` to get the current hash (omit the hash on first save). If an existing brief changed since you read it, reread it before drafting. Preserve unrelated work still in progress.",
            "Write a concise recap with the current goal, constraints, decisions, exact verification status, blocker if any and next action. Use single lines starting with `Project:` (when known) and `Next:` for the Cockpit preview. When a task is complete, record completion and any remaining action. Keep it within 800 words and 8000 UTF-8 bytes, including when you replace an oversized brief.",
            "Pass the new text on stdin to `orcan-memory --workspace WORKSPACE_ROOT recap --file - --expected-sha256 HASH`. Orcan checks the revision and archives the prior brief. On a conflict, reread and reconcile with the newer brief or leave it in place.",
            "Keep secrets, raw logs and transcripts out of recaps. Do not load `.orcan/brief-history/` unless needed.",
            "When starting substantive work in a known project, check for relevant prior findings with `orcan-memory --project /canonical/repo search 'TOPIC' --limit 3 --budget 3000`. Use a few task keywords and skip the lookup if a hook already supplied project notes.",
            "Project notes share the Git common directory across worktrees. Search is lexical, not guaranteed truth.",
            "Inspect relevant sources and timestamps; `show ID` reads only the chosen note.",
            "Save verified facts with `remember ID --title TITLE --text TEXT --source PATH`; avoid secrets/log dumps.",
            "Existing notes require their expected SHA to update/forget. `orcan-memory --help` lists operations.",
            "The active agent writes the recap as part of its current task. Orcan does not launch a separate agent or import transcripts.",
            "",
            "## Runtime capabilities",
            "",
            "Installed agent clients: "
            + (", ".join(sorted(agents)) or "selection unavailable on this host")
            + ".",
            "`orcan-plugins doctor` checks enabled built-ins; `orcan-plugins list` explains their roles.",
            "Cockpit is an interface over tmux; direct shell/tmux access remains available through the host CLI.",
            "",
            "## Projects",
            "",
            f"- Workspace root: `{root}`",
            f"- tmux session: `{session}`",
            "",
            "| Name | Canonical path | Symlink |",
            "| --- | --- | --- |",
            *rows,
            "",
            "Canonical paths are in `.manifest.json`; project directories under this workspace are navigation symlinks.",
            "Use `orcan-context-status` for installed agents’ context gaps. Custom project files are preserved.",
            "",
        ]
    )
    enabled = os.environ.get("ORCAN_REDIS_ENABLED") == "1"
    body += storage_guidance(storage)
    body += executor_guidance(enabled)
    if identity:
        body += (
            "\n\n## Container identity\n\n"
            + identity["name"]
            + " (version "
            + str(identity["version"])
            + "; template `"
            + identity["id"]
            + "`).\n\n"
            + "These instructions supplement Orcan base rules and repository instructions.\n\n"
            + identity["instructions"]
            + "\n"
        )
    previous_agents = (
        (root / "AGENTS.md").read_text() if (root / "AGENTS.md").is_file() else ""
    )
    content = body + "\n"
    if previous_agents != content:
        _write_if_changed(root / "AGENTS.md", content)
    claude = root / "CLAUDE.md"
    generated = (
        claude.is_file()
        and not claude.is_symlink()
        and previous_agents.startswith("<!-- Generated by orcan reconcile")
        and claude.read_text() == previous_agents
    )
    if (
        "claude" in agents
        and not claude.is_symlink()
        and (not claude.exists() or generated)
    ):
        if not generated or previous_agents != content:
            _write_if_changed(claude, content)
    elif "claude" not in agents and generated:
        claude.unlink()


def _apply_one_workspace(
    ws: dict[str, Any],
    defaults_root: Path,
    templates_cache: dict,
    identity: dict | None = None,
    agents: set[str] | None = None,
    storage: dict | None = None,
) -> WorkspaceReport:
    root = Path(ws["root"])
    root.mkdir(parents=True, exist_ok=True)

    projects = ws.get("projects") or []
    manifest = {
        "workspace": {
            "name": ws.get("name"),
            "root": ws.get("root"),
            "tmux_session": ws.get("tmux_session") or ws.get("name"),
        },
        "projects": projects,
    }
    if storage:
        manifest["storage"] = storage
    _write_if_changed(root / ".manifest.json", json.dumps(manifest, indent=2) + "\n")

    report = WorkspaceReport(
        name=ws.get("name") or "workspace", root=str(root), repo_count=len(projects)
    )
    desired_names: set[str] = set()
    for item in projects:
        name = (item.get("name") or "").strip()
        host_path = (item.get("path") or "").strip()
        # Symlink location is always under this workspace root — never use
        # container_path (parity path) as the link location.
        workspace_path = (item.get("workspace_path") or "").strip()
        if not name or not host_path:
            continue
        desired_names.add(name)
        target = Path(workspace_path) if workspace_path else root / name
        root_prefix = str(root).rstrip("/") + "/"
        if not str(target).startswith(root_prefix):
            target = root / name
        src = Path(host_path)
        if not src.is_dir():
            print(f"skip missing repo mount: {host_path}", file=sys.stderr)
            report.skipped_missing_repos.append(host_path)
            continue
        ready, backup = _prepare_symlink_target(target, src)
        if not ready:
            continue
        if backup is not None:
            report.dirs_relocated.append(f"{target} -> {backup}")
        target.symlink_to(src, target_is_directory=True)
        report.symlinks_created.append(str(target))

    # Drop leftover project symlinks from older configs / other workspaces.
    for child in root.iterdir():
        if child.name in _KEEP_FILES or child.name.startswith("."):
            continue
        if child.name in desired_names:
            continue
        if child.is_symlink():
            child.unlink()
            print(f"removed orphan symlink: {child}", file=sys.stderr)
            report.symlinks_removed.append(str(child))

    _write_agents_md(root, ws, projects, identity, agents, storage)
    _seed_agent_ignores(root, defaults_root, agents or set(), templates_cache)

    project_lines = [
        f"| `{item.get('name')}` | `{item.get('path')}` | `{item.get('workspace_path', item.get('container_path', ''))}` |"
        for item in projects
    ]
    readme = root / "README.workspace.md"
    _write_if_changed(
        readme,
        "\n".join(
            [
                f"# {ws.get('name', 'workspace')}",
                "",
                "These are the project folders connected to this workspace.",
                "",
                "| Project | Folder on your computer | Folder in Orcan |",
                "| --- | --- | --- |",
                *project_lines,
                "",
                "Shared instructions for assistants are in [AGENTS.md](AGENTS.md).",
                "",
            ]
        ),
    )
    return report


def apply_workspaces(
    cfg: dict[str, Any],
    defaults_root: Path | None = None,
    workspaces_parent: Path | None = None,
    agents: set[str] | None = None,
) -> ReconcileReport:
    """Reconcile every enabled workspace's on-disk tree with `cfg`.

    Idempotent — safe to call at container boot and again any time after a
    live config change (adding/removing a project or workspace).
    """
    if agents is None:
        from orcan.agent_context import enabled_agents

        agents = enabled_agents()
    defaults_root = defaults_root or DEFAULT_DEFAULTS_ROOT

    identity = None
    if cfg.get("identity") is not None:
        from orcan.identity import validate_identity

        identity = validate_identity(cfg["identity"])
    from orcan.storage_config import locations

    storage = locations(cfg.get("storage"), os.environ.get("ORCAN_NAMED_INSTANCE") or "default")
    workspaces = iter_enabled_workspaces(cfg)
    report = ReconcileReport()
    templates_cache: dict[Path, tuple[bytes, str]] = {}

    for ws in workspaces:
        report.workspaces.append(
            _apply_one_workspace(ws, defaults_root, templates_cache, identity, agents, storage)
        )

    # Remove whole workspace dirs that are no longer in config (visible via
    # the parent mount) — never touches a dir whose name is still active.
    # Scans the fixed workspaces-parent directly (not just parents derived
    # from the surviving list) so a removed workspace is pruned even when it
    # was the only one that used to live there.
    #
    # No quarantine, no --prune-orphans-style opt-in gate (unlike the tmux
    # side — see orcan-tmux-reconcile-sessions): dropping a workspace from
    # config is treated as an explicit decision, and the very next reconcile
    # (container boot, or `orcan-runtime-reconcile` after `orcan sync`) acts
    # on it immediately and irreversibly. This is intentional, not an
    # oversight — but it does mean removing a workspace from config is a
    # deletion of everything under that workspace root, not just the
    # symlinks/manifest this module manages.
    active_names = {
        str(ws.get("name") or "").strip()
        for ws in workspaces
        if str(ws.get("name") or "").strip()
    }
    parents = {Path(ws["root"]).parent for ws in workspaces if ws.get("root")}
    parents.add(workspaces_parent or DEVELOPER_WORKSPACES_ROOT)
    for parent in parents:
        if not parent.is_dir():
            continue
        for child in sorted(parent.iterdir()):
            if not child.is_dir() or child.name.startswith("."):
                continue
            if child.name in active_names:
                continue
            print(
                f"WARNING: {child} is being permanently deleted (rm -rf) because "
                "its workspace is no longer in config. This removes everything "
                "under it, not only the managed symlinks — including any "
                ".orcan/session-brief.md or agent-inbox tasks. There is no undo.",
                file=sys.stderr,
            )
            shutil.rmtree(child)
            report.stale_workspace_dirs_removed.append(str(child))

    return report



def storage_guidance(storage: dict | None) -> str:
    if not storage:
        return ""
    return f"""

## Host artifact storage

- Configured host path and in-container path: `{storage['path']}` (same absolute path).
- Expected host mountpoint: `{storage['mount_path']}`; require mount: {storage['require_mount']}.
- Large disposable dumps/screenshots: `{storage['scratch_path']}` (`ORCAN_SCRATCH_DIR`).
- Executor-managed payloads: `{storage['executor_path']}`; use executor commands for its logs/reports.

This is a host bind, potentially SSHFS or another network filesystem. Configuration
is not proof of runtime availability: verify the bind at the configured storage path
and the scratch directory before writing. The expected host mountpoint need not itself
be a mount inside the container. Do not create a local replacement when storage is missing.
Use scratch for large diagnostic dumps, screenshots and explicit exports. Keep only
useful evidence, use task-specific subdirectories, and remove only your own disposable
files when no longer needed; executor retention does not clean arbitrary scratch data.
Keep repositories, worktrees, builds, test working directories, databases and locks local.
Tests may archive completed reports through the executor; do not move their execution
or caches onto this storage. Do not change global TMPDIR: /tmp is the small local RAM
filesystem, separate from this mount. Read bounded diagnostic fragments rather than
loading whole logs or scanning the entire shared storage into agent context.
"""

def executor_guidance(enabled: bool) -> str:
    if not enabled:
        return "\n## Background executor\n\nDISABLED: run checks directly. The user can enable it with host `orcan up --with-redis`.\n"
    return """

## Background executor: ENABLED configuration

Check `orcan-executor doctor` before use; the flag alone does not mean services are ready.
Use `doctor --lane heavy|light|default` for the profile queue. A configured lane is not a ready worker.
`orcan-executor settings` shows effective parallel/queue limits, default timeout and retention.
Host help: `orcan executor help`; inside Orcan: `orcan-executor help`.
When ready, prefer the executor for approved heavy or verbose work: builds, compilation,
tests, static analysis, code generation, documentation and report generation.
Use reviewed Orcan-managed project profiles for these tasks, not only test profiles. A non-test
profile needs no --test and must not claim that tests ran. Keep quick reads and small
interactive edits direct. Do not enqueue unapproved deployment or destructive operations.
If a procedure is missing, use `orcan-executor init --repo PATH --kind KIND` and
review/edit the returned Orcan-owned config path. Do not add .orcan or executor
configuration to the source project. Existing committed profiles remain readable.
Submission freezes the selected procedure; its SHA-256 accompanies the result.
Keep agent context small: submit procedures to the executor; do not stream or paste
successful command/test output into the session.
For pytest, request JUnit XML with
--junitxml {junit}; for Gradle/JVM tests, declare the produced JUnit XML paths in the
profile's junit globs (including custom test tasks). Other test runners should emit
JUnit XML or use a reviewed project wrapper that produces it. Preserve the command's
real exit code; never hide failure with `|| true` or a pipeline that reports success.
Set require_junit=true for test profiles (minimum_tests defaults to 1). Required
reports must be generated or updated during this run. Missing, unchanged, malformed
or insufficient reports prevent success; missing XML or zero tests is not evidence
that the intended tests passed. Non-test procedures rely on the real exit code.
Committed profiles may opt in to verification reuse with a reviewed reuse contract.
Declare every source, shared dependency, fixture, build/config and environment input;
omit inputs to use the full tracked tree. Mutable integration operations stay fresh.
Opted-in profiles join identical active work and may return a verified receipt for
unchanged input hashes. Report reused proof ID/SHA/date and zero newly executed tests;
never describe reused evidence as a fresh JUnit run. --force bypasses reuse/joining.
Missing/expired/changed evidence requires fresh execution; never copy old XML to pass.
New failures provide diagnostics.json and a failed step log reference, without
attaching raw mixed output. Read the failed step artifact only when needed.
Use the compact result first: status, exact SHA, counters and bounded failure messages.
Do not fetch full logs or passed-case output after success. On failure, list artifacts
and read only the relevant failed-case report or bounded diagnostic fragment; broaden
only if needed to identify the cause. Report skips and checks that never ran honestly.
With split_lanes=false, all new profiles use one shared queue with 1..10 workers.
With split lanes enabled, choose a lane supported by a ready worker. Keep explicit
tool parallelism (for example Gradle --max-workers=1), including on a shared queue.
Profiles may set timeout_seconds; explicit --timeout wins over profile and runtime defaults.
The global max_running cap limits simultaneous jobs, not each build's threads or RAM.
CPU/RAM quotas are container-wide; do not assume Celery isolates subprocess resources.
Use diagnostics to inspect sanitized Redis/AOF health, communication failures and
interrupted-job candidates before recovery. Dashboard samples older than 90s are stale.
A missing worker heartbeat is not proof that a child stopped. recover --job refuses
an execution lock still held by a worker/child and refuses completed jobs. It keeps
old worktrees and rechecks state under lock; never force-remove a lock or checkout.
Publication state uncertain means acceptance is unknown, not definitely unsent.
Recovery is explicit; no automatic resend of failed tests or uncertain notifications.
Capacity waits are retried without running the procedure; never retry failed tests blindly.
Repository turns rotate per lane, with FIFO inside each Git common directory.
Worktrees share a turn; unrelated lanes and the global parallel cap remain separate.
For the same continuing task, opt in to --replace-pending UNIQUE_TASK_GROUP and use
the explicit requesting session UUID. Matching owned queued ancestor-SHA checks
may be cancelled atomically. Do not share groups across independent tasks/sessions.
Running/claimed/shared checks and divergent histories are preserved. --reuse is a
separate alternative for identical SHA; it cannot combine with replacement.
A superseded cancellation is not acceptance of the new SHA; await its own result.
If no notification integration is available, report pending work and return control rather
than polling or running an interactive listener.
Return control after submission; receive the compact result through the registered
session notification. Do not block the conversation waiting for a long task.

1. Inspect project procedures with `orcan-executor profiles --repo .`.
   Explicit `init --kind python|java|scala|custom` scaffolds them outside the project.
   Review/edit the returned config; commit intended source changes, not this config.
   Without Git, use submit --directory with explicit --include FILE entries; the SHA identifies an executor snapshot.
   Selected tests may use pytest node IDs, Gradle selectors or sbt suites; full scope is explicit.
2. Commit intended changes, then `orcan-executor submit --repo . --sha HEAD --profile selected --test SELECTOR --task TASK`.
   Small or long approved checks run in a separate detached worktree. Record job ID and SHA; return control.
   New edits require a new committed snapshot. A queued_locally response needs explicit recovery.
   Use --reuse for identical active checks; cancel JOB stops queued obsolete work.
   A queued_locally response can mean broker outage OR a missing lane worker; fix readiness before recover.
   Select the notification adapter for this process before submitting. If launched
   through a *-tmux shortcut or `exec orcan-executor agent -- COMMAND`, the wrapper
   exports ORCAN_AGENT_INSTANCE_ID. In that registered tmux instance use --notify-tmux;
   do not combine it with --notify-codex-thread, and do not
   use --replace-pending with it. The wrapper preserves client flags and resume arguments.
   After consuming its result use `orcan-executor ack JOB --tmux-instance "$ORCAN_AGENT_INSTANCE_ID"`.
   Never invent, copy from another process or persist that instance UUID in shared instructions.
   The adapter verifies the live registered pane/process; invalid context rejects submission
   before enqueueing, with no fallback. It pastes a literal result and sends Enter, so
   an active client prompt can consume that input; this is not structured client acceptance.
   *-tmux aliases are available only with Redis/executor enabled; launch a new pane for
   a new agent process. Without a wrapper instance, keep the standard adapters below.
   Codex may opt in with --notify-codex-thread UUID (its own CODEX_THREAD_ID when available).
   Never guess the target session. The supervised notification controller queues a compact result;
   queued is not consumed. After reading it use ack JOB --codex-thread UUID. No tmux typing is used.
   Claude uses only --notify-tmux in Orcan. Start it in a dedicated pane with
   claude-tmux (or claude-tmux-yolo), or `exec orcan-executor agent -- claude`.
   If Claude has no registered wrapper instance, report terminal delivery unavailable
   and prepare that launch command for a new pane; do not configure an MCP channel,
   infer a destination, restart an active session or silently select another adapter.
3. A separate controller owns `orcan-executor listen --after STREAM_ID` (blocking JSONL).
   Never block the interactive agent on this listener or repeatedly poll status. Save cursor; deduplicate event_id.
   Without a connected controller, report verification pending. Acceptance requires a completed result for the exact SHA.
4. Success contains counters, never stdout; report it briefly. Skips did not run.
   Failures contain at most three short errors. Use `logs JOB --offset 0 --limit 4000` only as needed;
   follow next_offset. `artifacts JOB` lists full JSON/XML for bounded `logs --artifact NAME` reading.
5. Detailed results/artifacts expire after 1 hour by default, even unread.
   The detail budget may expire completed artifacts earlier; modified worktrees are retained
   independently. Job output and copied artifacts have byte limits; exceeding them cannot pass.
   Reviewed profiles may opt in to cleanup_archived_reports for untracked JUnit copies only
   after byte-identical archival. Never delete arbitrary ignored files or force-remove worktrees. Compact history and measurements
   remain for 30 days (up to 10000 expired entries). Use history --hours 3 or stats --hours 3. Active jobs do not expire.
   Dirty executor worktrees are retained; never force-remove them. Keep the Git common directory available.

Dashboard: same host/Tailscale as ttyd, separate default port 8765 (`orcan executor url`).
It shows measured log/result/detail bytes, task throughput and queue/run times over selected history windows.
Execution duration is not time saved; token estimates are bytes/4, not provider usage or cost. Metrics stay out of agent results.
After consuming a terminal result, run `orcan-executor ack JOB`; this records use, not test acceptance.
Redis/Celery are local processes in Orcan. No automatic AI invocation occurs without explicit notification opt-in; no automatic merge, push or deployment occurs.
"""
