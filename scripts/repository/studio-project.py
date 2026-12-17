#!/usr/bin/env python3
"""Version 1 Studio project discovery and reviewed, instance-scoped attachment."""

from __future__ import annotations

import argparse
import hashlib
import json
import uuid
from contextlib import ExitStack
from pathlib import Path

from config_io import config_write_lock, dump_config, snapshot_config
from git_worktrees import (
    ManifestEntry,
    managed_worktrees_root,
    manifest_upsert,
    parse_porcelain,
    registered_checkout_paths,
)
from path_guards import checked_workspace_project
from studio_project_sources import (
    NAME,
    OID,
    Refusal,
    branch_ref,
    git,
    github_api,
    lock_branch_at,
    pull_request,
    remote_branches,
    resolve_remote,
)


def name(request: dict, key: str) -> str:
    value = request.get(key, "")
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise Refusal(
            f"Choose a valid {key} name (letters, digits, dots, hyphens or underscores)."
        )
    return value


def text(request: dict, key: str, default: str = "") -> str:
    value = request.get(key, default)
    if (
        not isinstance(value, str)
        or len(value) > 4096
        or any(ord(char) < 32 for char in value)
    ):
        raise Refusal(f"Invalid {key}.")
    return value


def problem(error: Refusal) -> dict:
    return {"code": error.code, "message": str(error)}


def lookup(repo: Path, request: dict, enterprise: str) -> dict:
    locals_ = git(
        repo, "for-each-ref", "--format=%(refname:short)", "refs/heads"
    ).splitlines()
    result = {
        "local": locals_[:500],
        "remotes": [
            part for part in git(repo, "remote").splitlines() if NAME.fullmatch(part)
        ],
        "branches": [],
        "pulls": [],
        "truncated": False,
    }
    selected = text(request, "remote")
    if not selected:
        return result
    remote = resolve_remote(repo, selected)
    result["remote_label"] = remote.display
    try:
        refs = remote_branches(repo, remote)
        result["branches"] = [
            {"branch": ref.removeprefix("refs/heads/"), "commit": oid}
            for ref, oid in sorted(refs.items())[:1000]
        ]
        result["branches_truncated"] = len(refs) > 1000
    except Refusal as error:
        result["git_error"] = problem(error)
    if request.get("pulls") is True:
        try:
            remote = resolve_remote(repo, selected, pr=True)
            for page in range(1, 6):
                rows = github_api(
                    remote, enterprise, f"?state=open&per_page=50&page={page}"
                )
                if not isinstance(rows, list) or len(rows) > 50:
                    raise Refusal(
                        "GitHub returned an invalid pull request page.",
                        "github_response",
                    )
                result["pulls"].extend(
                    item for row in rows if (item := pull_request(repo, remote, row))
                )
                if len(rows) < 50:
                    break
            else:
                result["truncated"] = True
        except Refusal as error:
            result["github_error"] = problem(error)
    return result


def reported(path: Path, cfg: dict, projects: Path, root: Path) -> bool:
    if path.parent == projects and not path.name.startswith("."):
        return True
    if path.is_relative_to(root) and not path.is_relative_to(root / "instances"):
        registry = root / "registry.json"
        if registry.is_file() and not registry.is_symlink():
            data = json.loads(registry.read_bytes())
            if isinstance(data, dict) and path in registered_checkout_paths(
                root, data.get("worktrees")
            ):
                return True
    return any(
        Path(item["path"]) == path
        for workspace in cfg.get("workspaces", [])
        for item in workspace.get("projects", [])
        if item.get("path")
    )


def assert_linked(path: Path, repo: Path, common: str, branch: str, oid: str) -> None:
    if (
        path == repo
        or path.resolve() != path
        or not (path / ".git").is_file()
        or git(path, "rev-parse", "--path-format=absolute", "--git-common-dir")
        != common
        or git(path, "symbolic-ref", "-q", "HEAD") != f"refs/heads/{branch}"
        or git(path, "rev-parse", "HEAD") != oid
    ):
        raise Refusal(
            "The preserved checkout changed. Refresh and review it before attaching.",
            "stale",
        )


def checkout_plan(
    repo: Path, root: Path, request: dict, enterprise: str, cfg: dict
) -> dict:
    workspace, project = name(request, "workspace"), name(request, "project")
    mode = text(request, "mode")
    path, common, branch, oid, remote, pull = repo, "", "", "", None, None
    existing = False
    local = ""
    tracking_mapping: list[str] = []
    if mode == "mount":
        pass
    elif mode == "attach":
        if not (repo / ".git").is_file():
            raise Refusal("Choose a reported linked Git worktree.")
        common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
        branch = git(repo, "branch", "--show-current")
        oid = git(repo, "rev-parse", "HEAD")
        if git(repo, "rev-parse", "--show-toplevel") != str(repo) or not any(
            item.path == repo
            and not item.prunable
            and item.branch == branch
            and item.head == oid
            for item in parse_porcelain(git(repo, "worktree", "list", "--porcelain"))
        ):
            raise Refusal(
                "The selected directory is not a linked checkout of the reported Git repository."
            )
    elif mode in ("local", "new", "remote", "pull", "retry"):
        if not (repo / ".git").is_dir() or (repo / ".git").is_symlink():
            raise Refusal(
                "Choose a reported original Git repository for worktree creation."
            )
        common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
        if Path(common).resolve() != repo / ".git":
            raise Refusal(
                "The reported repository has a different Git common directory.", "stale"
            )
        branch = text(request, "branch")
        if mode in ("remote", "pull"):
            remote = resolve_remote(repo, text(request, "remote"), pr=mode == "pull")
        if mode == "pull":
            number = request.get("pull")
            if type(number) is not int or not 1 <= number <= 2_147_483_647:
                raise Refusal("Choose an open pull request.")
            pull = pull_request(
                repo, remote, github_api(remote, enterprise, f"/{number}")
            )
            if not pull or pull["number"] != number:
                raise Refusal(
                    "The pull request is closed, deleted or belongs to a fork.", "stale"
                )
            branch = pull["branch"]
        ref = branch_ref(repo, branch)
        local = git(repo, "rev-parse", "--verify", ref, required=False)
        if remote:
            oid = remote_branches(repo, remote, ref).get(ref, "")
            if not oid or (pull and pull["commit"] != oid):
                raise Refusal(
                    "The remote branch has changed or disappeared. Refresh the source and review again.",
                    "stale",
                )
            if local and local != oid:
                raise Refusal(
                    "The local branch differs from the remote commit. Choose another checkout strategy.",
                    "diverged",
                )
            tracking = f"refs/remotes/{remote.name}/{branch}"
            tracking_mapping = git(
                repo,
                "config",
                "--get-all",
                f"remote.{remote.name}.fetch",
                required=False,
            ).splitlines()
            if tracking_mapping not in (
                [f"+refs/heads/*:refs/remotes/{remote.name}/*"],
                [f"refs/heads/*:refs/remotes/{remote.name}/*"],
                [f"+{ref}:{tracking}"],
                [f"{ref}:{tracking}"],
            ):
                raise Refusal(
                    "This remote's fetch mapping does not support verified upstream tracking.",
                    "bad_remote",
                )
            if local and (
                git(repo, "config", "--get", f"branch.{branch}.remote", required=False)
                != remote.name
                or git(
                    repo, "config", "--get", f"branch.{branch}.merge", required=False
                )
                != ref
            ):
                raise Refusal(
                    "The local branch has a different or missing upstream. Its configuration was kept.",
                    "diverged",
                )
        elif mode == "new":
            start = text(request, "start", "HEAD")
            if start != "HEAD" and not OID.fullmatch(start):
                start = branch_ref(repo, start)
            oid = git(
                repo, "rev-parse", "--verify", "--end-of-options", f"{start}^{{commit}}"
            )
        elif mode == "retry":
            oid = text(request, "commit")
            upstream_remote = text(request, "remote")
            if upstream_remote and (
                git(repo, "config", "--get", f"branch.{branch}.remote", required=False)
                != upstream_remote
                or git(
                    repo, "config", "--get", f"branch.{branch}.merge", required=False
                )
                != ref
            ):
                raise Refusal(
                    "The preserved checkout has no reviewed upstream. Verify it on the server before attaching.",
                    "stale",
                )
        else:
            oid = local
        if not OID.fullmatch(oid):
            raise Refusal("The selected start point or branch is unavailable.", "stale")
        raw_path = root / workspace / project
        if raw_path.resolve() != raw_path:
            raise Refusal("The managed checkout path crosses a symlink.")
        trees = parse_porcelain(git(repo, "worktree", "list", "--porcelain"))
        found = next(
            (item for item in trees if item.branch == branch and not item.prunable),
            None,
        )
        if found:
            path = found.path
            attached_here = path == raw_path and any(
                item["name"] == project and Path(item["path"]).resolve() == path
                for row in cfg.get("workspaces", [])
                if row["name"] == workspace
                for item in row.get("projects", [])
            )
            if (
                (
                    request.get("reuse") is not True
                    and mode != "retry"
                    and not attached_here
                )
                or not path.is_relative_to(root)
                or path.is_relative_to(root / "instances")
            ):
                raise Refusal(
                    "The branch is checked out. Choose explicit attachment for a matching managed checkout on this instance.",
                    "checkout_in_use",
                )
            if mode == "retry" and (
                path != raw_path or path != Path(text(request, "checkout"))
            ):
                raise Refusal(
                    "The preserved checkout moved. Refresh and review it again.",
                    "stale",
                )
            assert_linked(path, repo, common, branch, oid)
            existing = True
        else:
            path = raw_path
            if mode == "retry" or request.get("reuse") is True:
                raise Refusal("The selected existing checkout is unavailable.", "stale")
            if path.exists() or (mode == "new" and local):
                raise Refusal(
                    "The checkout path or local branch already exists. Choose another name.",
                    "checkout_in_use",
                )
    else:
        raise Refusal("Choose a checkout mode.")
    return {
        "mode": mode,
        "repository": str(repo),
        "common": common,
        "local_commit": local,
        "workspace": workspace,
        "project": project,
        "destination": str(path),
        "branch": branch,
        "commit": oid,
        "remote": remote,
        "tracking_mapping": tracking_mapping,
        "pull": pull,
        "existing": existing,
    }


def workspace_target(cfg: dict, request: dict, plan: dict) -> tuple[dict | None, bool]:
    workspace = next(
        (row for row in cfg.get("workspaces", []) if row["name"] == plan["workspace"]),
        None,
    )
    if workspace:
        for item in workspace.get("projects", []):
            same_path = Path(item["path"]).resolve() == Path(plan["destination"])
            if item["name"] == plan["project"] and same_path:
                return workspace, True
            if item["name"] == plan["project"] or same_path:
                raise Refusal(
                    "This workspace already uses the project name or checkout path.",
                    "duplicate",
                )
    if (workspace is None) != (request.get("new_workspace") is True):
        raise Refusal(
            "The workspace has changed. Select it again before applying.", "stale"
        )
    return workspace, False


def create_checkout(repo: Path, plan: dict) -> None:
    branch, oid = plan["branch"], plan["commit"]
    ref = branch_ref(repo, branch)
    remote = plan["remote"]
    if remote:
        temporary = f"refs/orcan/studio/{uuid.uuid4().hex}"
        try:
            git(
                repo,
                "fetch",
                "--no-tags",
                "--no-recurse-submodules",
                "--no-write-fetch-head",
                "--refmap=",
                "--",
                remote.url,
                f"{ref}:{temporary}",
                timeout=35,
            )
            if git(repo, "rev-parse", "--verify", temporary) != oid:
                raise Refusal(
                    "The remote branch changed during fetch. Review the new head.",
                    "stale",
                )
            tracking = f"refs/remotes/{remote.name}/{branch}"
            previous = git(repo, "rev-parse", "--verify", tracking, required=False)
            git(repo, "update-ref", tracking, oid, previous or "0" * len(oid))
        finally:
            git(repo, "update-ref", "-d", temporary, required=False)
    local = git(repo, "rev-parse", "--verify", ref, required=False)
    if local != plan["local_commit"]:
        raise Refusal("The local branch changed. Review again.", "stale")
    destination = Path(plan["destination"])
    git(repo, "worktree", "add", "--detach", "--", str(destination), oid, timeout=40)
    try:
        if not local:
            git(repo, "update-ref", ref, oid, "0" * len(oid))
        with lock_branch_at(repo, ref, oid):
            git(destination, "switch", "--no-guess", "--", branch, timeout=20)
            assert_linked(destination, repo, plan["common"], branch, oid)
    except (Refusal, OSError):
        # Remove only this untouched detached checkout. Git refuses removal if
        # another operation has started using it or written local changes.
        if git(destination, "rev-parse", "HEAD", required=False) == oid and not git(
            destination, "symbolic-ref", "-q", "HEAD", required=False
        ):
            git(repo, "worktree", "remove", "--", str(destination), required=False)
        if destination.exists():
            raise Refusal(
                f"The branch handoff failed. Inspect the preserved checkout at {destination} before retrying.",
                "checkout_in_use",
            ) from None
        raise


def execute(args: argparse.Namespace) -> dict:
    request = json.loads(args.request)
    if not isinstance(request, dict) or request.get("version") != 1:
        raise Refusal("Unsupported Studio project protocol.")
    config = Path(args.config).resolve()
    projects = Path(args.projects).resolve()
    root = managed_worktrees_root(projects, args.instance)
    if root.resolve() != root:
        raise Refusal("The instance worktree root crosses a symlink.")
    repo = Path(text(request, "repository"))
    if not repo.is_absolute() or repo.resolve() != repo or not repo.is_dir():
        raise Refusal("Choose a canonical reported directory on this instance.")
    checked_workspace_project(repo, Path(args.home))
    initial = snapshot_config(config, config.read_bytes())
    if not reported(repo, initial, projects, root):
        raise Refusal("The directory is outside this instance's reported inventory.")
    github = initial.get("plugins", {}).get("github", {})
    enterprise = (
        github.get("hostname", "")
        if isinstance(github, dict) and github.get("enabled") is True
        else ""
    )
    if args.action == "sources":
        if not (repo / ".git").is_dir() or (repo / ".git").is_symlink():
            raise Refusal("Choose a reported original Git repository.")
        return {"ok": True, **lookup(repo, request, enterprise)}
    with ExitStack() as locks:
        if args.action == "apply":
            # Serialize allocations across repositories sharing this projects root.
            locks.enter_context(config_write_lock(projects / "orcan-studio-project"))
            if (repo / ".git").is_dir():
                if (repo / ".git").is_symlink():
                    raise Refusal("The repository’s Git directory crosses a symlink.")
                locks.enter_context(
                    config_write_lock(repo / ".git" / "orcan-studio-worktree")
                )
        cfg = snapshot_config(config, config.read_bytes())
        if cfg.revision != initial.revision:
            raise Refusal("Instance configuration changed. Review again.", "stale")
        plan = checkout_plan(repo, root, request, enterprise, cfg)
        destination = Path(plan["destination"])
        checked_workspace_project(destination, Path(args.home))
        workspace, attached = workspace_target(cfg, request, plan)
        remote = plan.pop("remote")
        internal = {
            "checked": plan,
            "remote": {
                "name": remote.name,
                "url": remote.url,
                "repository": remote.github,
                "ref": f"refs/heads/{plan['branch']}",
                "upstream": f"refs/remotes/{remote.name}/{plan['branch']}",
            }
            if remote
            else None,
            "instance": args.instance,
            "config": str(config),
            "revision": hashlib.sha256(cfg.revision).hexdigest(),
        }
        review = hashlib.sha256(
            json.dumps(internal, sort_keys=True).encode()
        ).hexdigest()
        if args.action == "plan":
            visible = {
                key: value
                for key, value in plan.items()
                if key not in ("common", "tracking_mapping", "local_commit")
            }
            return {
                "ok": True,
                "plan": {
                    **visible,
                    "ready": True,
                    "blockers": [],
                    "review": review,
                    "remote": f"{remote.name} · {remote.display}"
                    if remote and remote.github
                    else remote.name
                    if remote
                    else None,
                    "upstream": f"{remote.name}/{plan['branch']}" if remote else None,
                    "changes": [
                        f"{'Keep' if attached else 'Attach'} {destination} as {plan['project']} in {plan['workspace']}"
                    ],
                },
            }
        if attached:
            return {
                "ok": True,
                "outcome": "complete",
                "result": {"path": str(destination), "completed": ["already attached"]},
            }
        if text(request, "review") != review:
            raise Refusal(
                "The source or selection changed. Review again before applying.",
                "stale",
            )
        created = (
            plan["mode"] in ("new", "local", "remote", "pull") and not plan["existing"]
        )
        if created:
            plan["remote"] = remote
            create_checkout(repo, plan)
        try:
            if (
                created
                and remote
                and git(
                    repo,
                    "config",
                    "--get",
                    f"branch.{plan['branch']}.remote",
                    required=False,
                )
                == ""
            ):
                git(
                    repo,
                    "branch",
                    "--set-upstream-to",
                    f"{remote.name}/{plan['branch']}",
                    plan["branch"],
                )
            if created or plan["mode"] == "retry":
                assert_linked(
                    destination, repo, plan["common"], plan["branch"], plan["commit"]
                )
                manifest_upsert(
                    ManifestEntry(
                        plan["workspace"],
                        plan["project"],
                        str(repo),
                        str(destination),
                        plan["branch"],
                    )
                )
            if workspace is None:
                workspace = {"name": plan["workspace"], "projects": []}
                cfg.setdefault("workspaces", []).append(workspace)
            workspace.setdefault("projects", []).append(
                {"name": plan["project"], "path": str(destination)}
            )
            dump_config(config, cfg)
        except (ValueError, OSError, SystemExit):
            if not created:
                raise Refusal(
                    "Attachment was refused. Refresh the instance configuration and review again.",
                    "stale",
                ) from None
            return {
                "ok": True,
                "outcome": "partial",
                "result": {
                    "path": str(destination),
                    "completed": ["worktree created"],
                    "pending_workspaces": [plan["workspace"]],
                    "retry": "attachments_only",
                    "error": "The checkout was preserved. Review its Git attachment again.",
                    "branch": plan["branch"],
                    "commit": plan["commit"],
                },
            }
        return {
            "ok": True,
            "outcome": "complete",
            "result": {"path": str(destination), "completed": ["workspace attached"]},
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("sources", "plan", "apply"))
    parser.add_argument("--request", required=True)
    for option in ("config", "home", "projects", "instance"):
        parser.add_argument(f"--{option}", required=True)
    try:
        result = execute(parser.parse_args())
    except Refusal as error:
        result = {"ok": False, "error": str(error), "code": error.code}
    except (ValueError, OSError, KeyError, TypeError, SystemExit):
        result = {
            "ok": False,
            "error": "Orcan could not verify the project and instance configuration.",
            "code": "invalid_source",
        }
    print(json.dumps(result))


if __name__ == "__main__":
    main()
