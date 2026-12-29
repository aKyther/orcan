"""Quick Review lifecycle. Publish a new generation only after checkout and context."""

import argparse
import json
import os
import re
import secrets
import sys
import tempfile
from dataclasses import asdict, replace
from itertools import chain
from pathlib import Path

from orcan import quick_branch as branch
from orcan import quick_git as source
from orcan import quick_projects as projects
from orcan import quick_registry as registry
from orcan import workspaces
from orcan.project_runtime import RUNTIME_ROOT, workspace_id, workspace_lease
from orcan.quick_git import ERRORS, Refused, git, require
from orcan.quick_registry import directory, read


def checked_store(r):
    store = directory(r.store)
    require(
        registry.digest(read(store / "config")) == read(r.folder / "config.sha256"),
        "Review Git configuration changed",
    )
    for path in (
        "objects",
        "refs",
        "worktrees",
        "objects/info/alternates",
        "config.worktree",
        "shallow",
    ):
        require(not (store / path).is_symlink())
    for relative in (
        "objects/info",
        "objects/pack",
        "refs/quick",
        "refs/quick/pins",
        "refs/quick/incoming",
    ):
        if os.path.lexists(store / relative):
            directory(store / relative)
    require(
        not (store / "objects/info/alternates").exists()
        and not (store / "config.worktree").exists()
    )
    return store


def checkout(r):
    verify_tree(r)
    r.verify()
    for item in r.attachments():
        # Check pointers and config without spawning Git per sibling.
        verify_links(item)


def verify_links(r):
    store = checked_store(r)
    tree = directory(r.tree)
    admin = directory(store / "worktrees" / tree.name)
    for file in ("index", "HEAD", "logs", "config.worktree", "commondir", "gitdir"):
        require(not (admin / file).is_symlink())
    require(
        read(tree / ".git") == f"gitdir: {admin}\n"
        and read(admin / "gitdir") == f"{tree}/.git\n"
        and read(admin / "commondir") == "../..\n"
        and not (admin / "config.worktree").exists(),
        "Worktree identity changed",
    )
    return admin


def verify_tree(r):
    admin = verify_links(r)
    tree = r.tree
    branch.verify_config(r)
    if r.head_repo or isinstance(r, projects.Private):
        branch.check_owner(r, r.tree)
        branch.local(r)
        require(
            read(admin / "HEAD").strip() == "ref: " + branch.ref(r)
            and git(tree, "symbolic-ref", "HEAD") == branch.ref(r),
            "Local branch changed. Work retained.",
        )
    else:
        require(
            branch.local(r) == read(admin / "HEAD").strip(),
            "Expected a legacy detached checkout",
        )


def generate(r, download=True):
    store = checked_store(r)
    branch.verify_config(r)
    marker = r.folder / "opening.json"
    if os.path.lexists(marker):
        recover_open(r, marker, download)
        return
    if download:
        source.fetch(store, r.repo, r.pr, r.base, r.head)
    r.generation = secrets.token_hex(8)
    require(not os.path.lexists(r.tree) and not os.path.lexists(r.root))
    git(store, "worktree", "add", "--detach", str(r.tree), r.head, timeout=120)
    # Never recursively remove a published directory or reset a checkout on failure.
    # Build and verify the workspace before attaching the branch.
    r.prepare()
    r.verify()
    if not r.head_repo:
        checkout(r)
        r.save()
        return

    branch.verify_config(r)
    ref = branch.ref(r)
    branch.check_owner(r, None)
    if download:
        require(
            not git(store, "for-each-ref", "--format=%(refname)", ref, branch.tracking(r)),
            "Source or tracking branch already exists",
        )
    from orcan.quick_refresh import identity

    registry.write(
        marker,
        json.dumps(
            {
                "generation": r.generation,
                "paths": identity(r),
                "manifest": registry.digest(r.manifest()),
            }
        ),
    )
    advanced = tracked = attached = False
    try:
        # Flush metadata before attaching the new checkout.
        with r.publishing():
            if download:
                git(store, "update-ref", "--no-deref", ref, r.head, branch.ZERO)
                advanced = True
                git(store, "update-ref", "--no-deref", branch.tracking(r), r.head, branch.ZERO)
                tracked = True
            require(git(store, "rev-parse", ref) == r.head, "Local branch changed")
            git(r.tree, "symbolic-ref", "HEAD", ref)
            attached = True
            checkout(r)
    except Exception:
        # Keep the new files, but release the branch on a failed publication.
        # Compare-and-swap only our exact changes. Never rewind a concurrent edit.
        if attached:
            git(r.tree, "update-ref", "--no-deref", "HEAD", r.head, r.head)
        if advanced:
            git(store, "update-ref", "--no-deref", "-d", ref, r.head)
        if tracked:
            git(store, "update-ref", "--no-deref", "-d", branch.tracking(r), r.head)
        raise
    marker.unlink()


def recover_open(r, marker, download):
    from orcan.quick_refresh import identity

    intent = json.loads(read(marker))
    require(isinstance(intent, dict) and re.fullmatch("[0-9a-f]{16}", intent.get("generation", "")))
    r.generation = intent["generation"]
    require(
        r.head_repo
        and intent.get("manifest") == registry.digest(r.manifest())
        and identity(r) == intent.get("paths"),
        "Interrupted setup changed. Inspect space.",
    )
    quiet(r)
    idle_tree(r.tree)
    r.verify()
    admin = verify_links(r)
    branch.verify_config(r)
    ref = branch.ref(r)
    head = read(admin / "HEAD").strip()
    require(
        head in (r.head, "ref: " + ref) and branch.local(r) == r.head,
        "Interrupted checkout changed",
    )
    branch.check_owner(r, None if head == r.head else r.tree)
    for name in (ref, branch.tracking(r)):
        actual = git(r.store, "for-each-ref", "--format=%(objectname)", name)
        if not actual and download:
            git(r.store, "update-ref", "--no-deref", name, r.head, branch.ZERO)
        elif name == ref or download:
            require(actual == r.head, "Interrupted PR branch changed")
    if head == r.head:
        git(r.tree, "symbolic-ref", "HEAD", ref)
    checkout(r)
    r.save()
    marker.unlink()


def can_advance(r, head):
    quiet(r)
    checkout(r)
    idle_tree(r.tree)
    require(
        not branch.dirty(r),
        "Local changes, populated submodule or Git operation. Save work before Refresh.",
    )
    local = branch.local(r)
    require(
        branch.relation(r, local, head) in ("current", "behind")
        and branch.relation(r, r.head, head) in ("current", "behind")
        and branch.relation(r, r.head, local) in ("current", "behind"),
        "Cannot prove fast-forward. Check local commits or rewritten history.",
    )
    return local


def configured():
    return workspaces.load_config()


def reserved():
    names = set()
    for ws in workspaces.iter_workspaces(configured()):
        session = re.sub(r"[^a-zA-Z0-9_-]", "_", ws["tmux_session"]).strip("_")[:50]
        names.update((ws["name"], ws["tmux_session"], session))
    return names


def allocate(repo, pr):
    from orcan.quick_tmux import sessions

    taken = reserved() | set(registry.names()) | {row[1] for row in sessions()}
    stem = pr + "-" + re.sub("[^a-z0-9_-]", "-", repo.split("/")[1])[:60]
    if stem in taken:
        stem += "-" + registry.identity(repo, pr)[:12]
    require(stem not in taken, "Review name already taken")
    return stem


def reserve(root, key, repo, pr):
    # Serialize only the short name reservation. Git, API and session operations
    # never hold an instance-wide lock.
    with registry.locked(root):
        if not os.path.lexists(root / key):
            require(sum(1 for _ in registry.catalog(root)) < 255, "Quick Review limit reached")
            name = allocate(repo, pr)
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                folder = directory(Path(tmp) / "reserved", True)
                registry.write(folder / "name", name)
                folder.rename(root / key)


def create(repo, pr, metadata):
    folder = directory(registry.registry() / registry.identity(repo, pr))
    name = read(folder / "name")
    base, head, base_branch, head_branch, remote, remote_id, base_id = metadata or source.revisions(
        repo, pr
    )
    r = registry.Review(
        source.host(),
        repo,
        pr,
        name,
        base,
        head,
        base_branch,
        head_branch,
        status="suspended",
        head_repo=remote,
        head_repo_id=remote_id,
        base_repo_id=base_id,
    )
    require(re.fullmatch(r"[0-9]+-[a-z0-9_-]{1,90}", name))
    if not os.path.lexists(r.store):
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            store = directory(Path(tmp) / "objects.git", True)
            git(store, "init", "--bare", "--template=")
            git(store, "config", "core.logAllRefUpdates", "true")
            branch.configure(r, store)
            registry.write(folder / "config.sha256", registry.digest(read(store / "config")))
            store.rename(r.store)
    generate(r)
    return r


def quiet(r):
    from orcan.quick_tmux import session

    require(not session(r), "Close the review session manually after saving work")


def idle_tree(tree, proc=Path("/proc")):
    # Metadata only. A shell in a different session may still use the tree.
    remaining = 32768
    for task in proc.iterdir():
        if not task.name.isdecimal():
            continue
        try:
            if task.stat().st_uid != os.getuid():
                continue
            descriptors = () if task.name == str(os.getpid()) else (task / "fd").iterdir()
            for link in chain((task / "cwd", task / "exe"), descriptors):
                remaining -= 1
                require(remaining >= 0, "Process scan incomplete")
                try:
                    path = Path(os.readlink(link))
                except FileNotFoundError:
                    continue
                require(not path.is_relative_to(tree), "Worktree in use")
        except FileNotFoundError:
            continue


def cleanup(r):
    require(r.status == "archived", "Archive first")
    quiet(r)
    checkout(r)
    admin = r.store / "worktrees" / r.tree.name
    for item in r.attachments():
        verify_tree(item)
        require(
            branch.local(item) == item.head and not branch.dirty(item),
            "Additional private project has changes or local commits. Retained.",
        )
    require(branch.local(r) == r.head, "Local HEAD differs from pin. Work retained.")
    require(
        not (admin / "locked").exists() and not branch.dirty(r),
        "Tracked, ignored or untracked work retained",
    )
    require(
        not git(r.tree, "status", "--porcelain", "--ignored", "--untracked-files=all"),
        "Tracked, ignored or untracked work retained",
    )
    # Ignore assume-unchanged and skip-worktree flags in the user's index.
    with tempfile.TemporaryDirectory() as tmp:
        index = str(Path(tmp) / "index")
        source.git(r.tree, "read-tree", r.head, index=index)
        source.git(
            r.tree, "diff", "--no-ext-diff", "--no-textconv", "--exit-code", r.head, index=index
        )
    # Keep the repository, pins, other generations and all user workspace files.
    # A local commit followed by a switch back to the pinned SHA can otherwise
    # lose its last reflog when Git removes the worktree.
    require(
        set(git(r.tree, "reflog", "show", "--format=%H", "HEAD").splitlines())
        <= set(
            git(r.store, "for-each-ref", "--format=%(objectname)", "refs/quick/pins").splitlines()
        ),
        "Local checkout history retained",
    )
    idle_tree(r.tree)
    quiet(r)
    checkout(r)
    require(not branch.unsafe_index(r), "Index or submodule changed. Keep this checkout.")
    # Record the recoverable state before removal so an interrupted cleanup
    # never leaves an archived entry pointing at a missing checkout.
    r.status = "cleaned"
    r.save()
    try:
        git(r.store, "worktree", "remove", str(r.tree), timeout=120)
    except Exception:
        if r.tree.is_dir():
            r.status = "archived"
            r.save()
        raise


def execute(
    action,
    target,
    value="",
    confirm=False,
    client=None,
    expected=None,
    *,
    mode="mount",
    pr="",
    remote=False,
    revision=None,
    preview=None,
):
    from orcan.quick_tmux import enter

    metadata = None
    if action == "open":
        repo = source.origin(target)
        pr = source.number(repo, value)
        key = registry.identity(repo, pr)
        root = registry.registry(True)
        if not os.path.lexists(root / key) or not os.path.lexists(directory(root / key) / "name"):
            if not os.path.lexists(root / key / "review.json"):
                metadata = source.revisions(repo, pr)
            reserve(root, key, repo, pr)
    else:
        selected = registry.find(target)
        require(selected, "Review unavailable")
        if action in ("archive", "cleanup", "delete"):
            require(target in (selected.key, selected.name), "Review changed. Check again.")
            if expected is None:
                expected = selected
        key = selected.key
        root = registry.registry()
    with registry.locked(root / key):
        r = registry.lookup(key)
        if action == "open" and not r:
            r = create(repo, pr, metadata)
        require(r and (expected is None or expected == r), "Review changed. Check again.")
        opening = r.folder / "opening.json"
        if os.path.lexists(opening) and r.status != "cleaned" and action in ("resume", "open"):
            from orcan.quick_refresh import identity

            intent = json.loads(read(opening))
            require(
                isinstance(intent, dict)
                and intent.get("manifest") == registry.digest(r.manifest())
                and intent.get("paths") == identity(r),
                "Interrupted setup changed. Inspect space.",
            )
            checkout(r)
            opening.unlink()
        pending = os.path.lexists(r.folder / "refresh.json")
        adding = os.path.lexists(r.folder / "adding.json")
        if action == "status":
            return {
                **asdict(r),
                **branch.status(r),
                "projects": projects.describe(r),
                "refresh_pending": pending,
                "observation_pending": os.path.lexists(r.folder / "observation.json"),
                "add_pending": adding,
                "open_pending": os.path.lexists(opening),
            }
        if action == "cleanup":
            require(not os.path.lexists(r.folder / "observation.json"), branch.PENDING)
        if os.path.lexists(opening):
            require(
                action in ("open", "resume", "delete"), "Interrupted setup. Retry Open or Resume."
            )
        if adding and action != "delete":
            require(
                action == "add" and not pending and value in source.projects(),
                "Interrupted Add. Retry the same project and mode or inspect space.",
            )
            label = projects.recover_add(r, value, mode, pr)
            return {**asdict(r), "added": label, "projects": projects.describe(r)}
        if pending and action != "delete":
            require(
                action == "refresh" and confirm,
                "Interrupted Refresh. Retry refresh --confirm or inspect space.",
            )
            from orcan.quick_refresh import finish

            with exclusive(r):
                new = finish(r)
                result = {**asdict(new), **branch.status(new)}
                if new.changed == "updated":
                    result["notice"] = (
                        "Saved pinned revision. Run a separate Refresh for newer changes."
                    )
                return result
        if action in ("context", "mark-reviewed"):
            from orcan.quick_context import context, mark

            require(r.status != "cleaned", "Resume the cleaned checkout first")
            checkout(r)
            if action == "mark-reviewed":
                require(not os.path.lexists(r.folder / "observation.json"), branch.PENDING)
                return mark(r, revision, preview)
            return context(r, remote)
        if action in ("open", "resume"):
            require(r.name not in reserved(), "Workspace name now reserved by configuration")
            if r.status == "cleaned":
                r.status = "suspended"
                generate(r, download=False)
            checkout(r)
            enter(r, configured(), client)
            r.status = "active"
        elif action == "suspend":
            require(r.status == "active", "Only active reviews can be suspended")
            r.status = "suspended"
        elif action == "archive":
            require(confirm, "Archive requires --confirm")
            require(r.status != "cleaned")
            quiet(r)
            r.status = "archived"
        elif action == "add":
            require(
                r.status != "cleaned" and value in source.projects(), "Select a mounted project"
            )
            checkout(r)
            label = projects.add(r, value, mode, pr)
            return {**asdict(r), "added": label, "projects": projects.describe(r)}
        elif action in ("check", "refresh"):
            require(r.host == source.host(), "Different GitHub host")
            if action == "refresh":
                require(confirm, "Refresh requires --confirm")
                quiet(r)
            require(r.status != "cleaned", "Resume the cleaned checkout first")
            checkout(r)
            original = replace(r)
            try:
                base, head, base_branch = branch.observe(r)
                previous_remote = git(r.store, "rev-parse", "--verify", branch.tracking(r))
                marker = branch.fetch_observation(
                    r,
                    base,
                    head,
                    download=(base, head) not in ((r.base, r.head), (r.latest_base, r.latest_head)),
                )
                forward = branch.continuous(r, head)
                if not forward and (prior := branch.checked_head(r)):
                    # Preserve the last successful Check before recording a rewind.
                    saved = branch.verified(r)
                    if not saved or branch.relation(r, saved, prior) == "behind":
                        branch.remember(r, prior)
                if forward:
                    branch.remember(r, head)
                    git(
                        r.store,
                        "update-ref",
                        "--no-deref",
                        branch.tracking(r),
                        head,
                        previous_remote,
                    )
                marker.unlink()
            except ERRORS:
                r.unavailable = True
                r.changed = ""
                r.save()
                raise
            if action == "refresh":
                require(forward, branch.REWIND)
                require(
                    base_branch == r.base_branch
                    or (not r.unavailable and base_branch == r.checked_base_branch),
                    "PR base branch changed. Run Check, inspect the new base, then confirm Refresh.",
                )
            r.unavailable = False
            r.checked_base_branch = base_branch
            r.remote_rewritten = not forward
            r.latest_base, r.latest_head = base, head
            r.changed = (
                "current"
                if (base, head, base_branch) == (r.base, r.head, r.base_branch)
                else "updated"
            )
            if action == "refresh":
                with exclusive(r):
                    old = can_advance(r, head)
                    if r.changed == "current":
                        r.save()
                        return {**asdict(r), **branch.status(r, live=True)}
                    new = replace(
                        r,
                        previous=r.head if r.head != head else r.previous,
                        base=base,
                        head=head,
                        base_branch=base_branch,
                        status="active",
                        changed="current",
                    )
                    from orcan.quick_refresh import advance

                    advance(original, new, old)
                    return {**asdict(new), **branch.status(new, live=True)}
            r.save()
            return {**asdict(r), **branch.status(r, live=True)}
        elif action == "compare":
            require(r.previous, "No previous revision")
            require(
                source.complete(checked_store(r), r.previous, r.head),
                "Previous head comparison crosses a shallow boundary",
            )
            counts = git(
                checked_store(r), "rev-list", "--left-right", "--count", r.previous + "..." + r.head
            )
            left, right = map(int, counts.split())
            return {
                "previous": r.previous,
                "head": r.head,
                "removed_commits": left,
                "added_commits": right,
            }
        elif action == "delete":
            from orcan.quick_delete import delete

            return delete(r, value)
        elif action == "cleanup":
            require(confirm, "Cleanup requires --confirm")
            with exclusive(r):
                cleanup(r)
            return asdict(r)
        else:
            raise Refused("Unknown action")
        r.save()
        if action in ("open", "resume"):
            return {**asdict(r), **branch.status(r)}
        return asdict(r)


def exclusive(r):
    from orcan.project_runtime import private_directory

    private_directory(RUNTIME_ROOT)
    return workspace_lease(RUNTIME_ROOT / "quick-reviews", workspace_id(r.name), exclusive=True)


def message(error):
    if isinstance(error, Refused):
        return str(error)
    if isinstance(error, BlockingIOError):
        return "Review runtime busy. Wait for project tools to finish and retry."
    if isinstance(error, FileNotFoundError):
        return "Missing review files or tool. Check mounts and orcan-quick-review space."
    if isinstance(error, PermissionError):
        return "Access denied. Verify sandbox ownership and repository access."
    if isinstance(error, OSError) and error.errno == 28:
        return "Disk full. Inspect orcan-quick-review space before retrying."
    return "Quick Review unavailable. Check sandbox, Git, configuration and tmux."


HELP = {
    "context": "Show pinned main PR scope, current brief headers and local changes (JSON, current review by default)",
    "mark-reviewed": "Record an explicitly reviewed pinned pair locally, without approving",
    "lifecycle": "List review age, tmux sessions and optional main PR state and disk estimates (JSON)",
    "space": "Inspect allocated bytes, interrupted operations and unreferenced checkouts",
    "projects": "List mounted checkouts",
    "list": "List active and historical review records",
    "inbox": "Request open reviews from GitHub",
    "open": "Open a project by sandbox path and PR number or URL",
    "resume": "Reuse the local checkout and keep edits and commits",
    "suspend": "Hide from Active without stopping jobs",
    "archive": "Confirm archival of a closed review and keep its files",
    "delete": "Preview permanent loss of the entire review. Repeat with --force and the exact phrase",
    "cleanup": "Remove a clean archived checkout with explicit confirmation",
    "add": "Mount a shared project or add a private checkout",
    "status": "Show local work and compare with the cached remote tip",
    "check": "Verify GitHub and update the cached source tip",
    "refresh": "Confirm or retry a clean in-place fast-forward",
    "compare": "Count commits changed since the previous head",
}


def main():
    if sys.argv[1:2] == ["--popup"]:
        from orcan.quick_tmux import popup_args

        return popup_args(sys.argv[2:])

    parser = argparse.ArgumentParser(description="Review a mounted GitHub project in isolated tmux")
    commands = parser.add_subparsers(dest="action")
    for name, description in HELP.items():
        cmd = commands.add_parser(name, help=description, allow_abbrev=False)
        if name == "lifecycle":
            cmd.add_argument(
                "target",
                metavar="REVIEW",
                nargs="?",
                help="Inspect one name or key including local changes",
            )
            cmd.add_argument(
                "--days", type=int, default=14, help="Record age threshold in days (default 14)"
            )
            cmd.add_argument(
                "--remote", action="store_true", help="Ask gh for up to five main PR states"
            )
            cmd.add_argument(
                "--space", action="store_true", help="Estimate Cleanup and Delete separately"
            )
        elif name == "context":
            cmd.add_argument("target", metavar="REVIEW", nargs="?")
            cmd.add_argument(
                "--remote",
                action="store_true",
                help="Request untrusted PR text, reviews and CI through gh",
            )
        elif name not in ("projects", "list", "inbox", "space"):
            cmd.add_argument("target", metavar="PROJECT" if name == "open" else "REVIEW")
        if name == "add":
            options = cmd.add_mutually_exclusive_group()
            options.add_argument(
                "--mount", action="store_true", help="Mount as-is (shared, default)"
            )
            options.add_argument(
                "--worktree", action="store_true", help="New private branch at local HEAD"
            )
            options.add_argument("--pr", metavar="PR_OR_URL", help="Another PR in this workspace")
        if name == "mark-reviewed":
            cmd.add_argument(
                "--base-branch",
                required=True,
                metavar="BRANCH",
                help="Expected base_branch from the reviewed context",
            )
            cmd.add_argument("--base", required=True, metavar="SHA")
            cmd.add_argument("--head", required=True, metavar="SHA")
        if name == "delete":
            cmd.add_argument("--force", dest="value", metavar="PHRASE", default="")
        if name in ("open", "add"):
            cmd.add_argument("value", metavar="PR_OR_URL" if name == "open" else "PROJECT")
        if name in ("cleanup", "refresh", "archive"):
            cmd.add_argument("--confirm", action="store_true")
    args = parser.parse_args()
    try:
        if args.action == "lifecycle":
            from orcan.quick_lifecycle import report

            result = report(args.target, args.days, args.remote, args.space)
        elif args.action == "space":
            from orcan.quick_space import space

            result = space()
        elif args.action == "list":
            result = [asdict(r) for r in registry.records()]
        elif args.action == "projects":
            result = source.projects()
        elif args.action == "inbox":
            result = [
                {"repo": repo, "pr": pr, "host": source.host()} for repo, pr in source.inbox()
            ]
        elif args.action in ("context", "mark-reviewed"):
            target = args.target
            if target is None:
                target = os.environ.get("ORCAN_QUICK_REVIEW", "")
                require(registry.KEY.fullmatch(target), "Pass a review name outside Quick Review.")
            result = execute(
                args.action,
                target,
                remote=getattr(args, "remote", False),
                revision=(args.base, args.head, args.base_branch)
                if args.action == "mark-reviewed"
                else None,
            )
        elif args.action:
            result = execute(
                args.action,
                args.target,
                getattr(args, "value", ""),
                getattr(args, "confirm", False),
                mode="pr"
                if getattr(args, "pr", None) is not None
                else "worktree"
                if getattr(args, "worktree", False)
                else "mount",
                pr=getattr(args, "pr", None) or "",
            )
        else:
            parser.print_help()
            return 0
        print(json.dumps(result, indent=2))
        return 0
    except ERRORS as error:
        print(message(error), file=sys.stderr)
        return 1
