"""Private source branch, cached observations and the explicit push guard."""

import itertools
import json
import os
import re
from pathlib import Path

from orcan import quick_git as source
from orcan import quick_registry as registry
from orcan.quick_git import git, require

HOOKS = Path(__file__).resolve().parents[4] / "opt/orcan/quick-hooks"
ZERO = "0" * 40


def url(r):
    return f"https://{r.host}/{r.head_repo}.git"


def ref(r):
    return "refs/heads/" + r.head_branch


def tracking(r):
    return "refs/remotes/origin/" + r.head_branch


def settings(r):
    require(
        r.head_repo and source.safe_ref(r.head_branch) and os.access(HOOKS / "pre-push", os.X_OK),
        "No verified PR source or push guard",
    )
    return {
        "core.hooksPath": str(HOOKS),
        "http.followRedirects": "false",
        "push.default": "simple",
        "push.followTags": "false",
        "remote.pushDefault": "origin",
        "remote.origin.url": url(r),
        "remote.origin.fetch": ref(r) + ":" + tracking(r),
        "credential.https://" + r.host + ".helper": "!gh auth git-credential",
        "branch." + r.head_branch + ".remote": "origin",
        "branch." + r.head_branch + ".pushRemote": "origin",
        "branch." + r.head_branch + ".merge": ref(r),
    }


def configure(r, store):
    # The bare repository's symbolic HEAD must not claim the source branch.
    git(store, "symbolic-ref", "HEAD", "refs/quick/unborn")
    git(store, "config", "--local", "credential.helper", "")
    for option, value in settings(r).items():
        git(store, "config", "--local", option, value)


def verify_config(r):
    if not r.head_repo:
        return
    # A symbolic tracking ref must never redirect Check to a local branch.
    aliases = git(r.store, "for-each-ref", "--format=%(symref)", ref(r), tracking(r), "refs/quick")
    require(not aliases.strip(), "Symbolic PR refs refused")
    config = git(r.store, "config", "--local", "--no-includes", "-z", "--list").split("\0")
    for key, value in settings(r).items():
        prefix, _, last = key.rpartition(".")
        name = prefix + "." + last.lower() + "\n"
        require(
            [entry for entry in config if entry.startswith(name)] == [name + value],
            "Private Git destination changed",
        )


def check_owner(r, expected):
    worktrees = git(r.store, "worktree", "list", "--porcelain", "-z")
    owners = []
    for block in worktrees.split("\0\0"):
        lines = block.split("\0")
        if "branch " + ref(r) in lines:
            owners.append(lines[0])
    require(
        owners == (["worktree " + str(expected)] if expected else []),
        "Source branch already used by another worktree",
    )


def observe(r):
    require(
        r.head_repo and r.host == source.host(),
        "Legacy review or different host. No verified source.",
    )
    base, head, base_branch, branch, repo, identifier, base_id = source.revisions(r.repo, r.pr)
    require(
        (branch, repo, identifier, base_id)
        == (r.head_branch, r.head_repo, r.head_repo_id, r.base_repo_id),
        "PR source identity changed. Local work retained.",
    )
    return base, head, base_branch


def local(r):
    head = git(r.tree, "rev-parse", "--verify", "HEAD^{commit}")
    require(re.fullmatch(source.OID, head))
    return head


def dirty(r):
    return unsafe_index(r) or bool(
        git(r.tree, "status", "--porcelain=v1", "-z", "--ignored", "--untracked-files=all")
    )


def populated(tree, name):
    """Git does not list loose files inside an uninitialized gitlink."""
    parts = name.split("/")
    require(all(part not in ("", ".", "..") for part in parts))
    flags = os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(tree, flags)
    try:
        for part in parts:
            try:
                child = os.open(part, flags, dir_fd=fd)
            except FileNotFoundError:
                return False
            except NotADirectoryError:
                return True
            os.close(fd)
            fd = child
        with os.scandir(fd) as entries:
            return next(entries, None) is not None
    finally:
        os.close(fd)


def scan_index(r, index=None):
    unsafe = False

    def inspect(row):
        nonlocal unsafe
        meta, _, name = row.partition(b"\t")
        require(name and len(meta) >= 9, "Invalid Git index entry")
        if meta[:1].islower() or meta.startswith(b"S "):
            unsafe = True
        if meta[2:].startswith(b"160000 ") and populated(r.tree, os.fsdecode(name)):
            unsafe = True

    git(r.tree, "ls-files", "-v", "--stage", "-z", index=index, nul_record=inspect)
    return unsafe


def unsafe_index(r):
    # Hidden changes and in-progress operations must block a fast-forward.
    admin = r.store / "worktrees" / r.tree.name
    return scan_index(r) or any(
        os.path.lexists(admin / name)
        for name in (
            "MERGE_HEAD",
            "CHERRY_PICK_HEAD",
            "REVERT_HEAD",
            "rebase-merge",
            "rebase-apply",
            "sequencer",
            "BISECT_LOG",
            "index.lock",
            "locked",
        )
    )


def relation(r, head, remote):
    if head == remote:
        return "current"
    if not source.complete(r.store, head, remote):
        return "unknown"
    left, right = map(
        int, git(r.store, "rev-list", "--left-right", "--count", head + "..." + remote).split()
    )
    return "diverged" if left and right else "ahead" if left else "behind"


REWIND = "Source rewound or ancestry unknown. Inspect the PR and local commits before publishing."


VERIFIED = "refs/quick/verified-head"


def verified(r):
    return git(r.store, "for-each-ref", "--format=%(objectname)", VERIFIED)


def remember(r, tip):
    """Advance the private witness only along a proven line of descent."""
    saved = verified(r)
    if saved == tip:
        return
    require(not saved or relation(r, saved, tip) == "behind", REWIND)
    git(r.store, "update-ref", "--no-deref", VERIFIED, tip, saved or ZERO)


PENDING = (
    "Interrupted PR observation. Retry Check or the interrupted Refresh. Inspect pins if it fails."
)


def observation_identity(r):
    # A failed Check can still update the timestamp and availability fields.
    from orcan.quick_refresh import identity

    return [
        r.key,
        r.generation,
        r.head,
        r.base,
        r.base_branch,
        r.base_repo_id,
        r.head_repo_id,
        r.head_repo,
        r.head_branch,
        identity(r),
    ]


ANCESTRY = "Cannot prove ancestry of interrupted PR heads. Push blocked. Inspect the source branch and pins."


def prove_successors(r, chain):
    # A missing pin may still be a commit in a later verified download.
    # Require positive ancestry for each step, including across another crash.
    for older, newer in itertools.pairwise(chain):
        try:
            git(r.store, "merge-base", "--is-ancestor", older, newer)
        except source.ERRORS as error:
            raise source.Refused(ANCESTRY) from error


def fetch_observation(r, base, tip, *, download):
    """Under the review lock, preserve a fetched head before accepting another."""
    path = r.folder / "observation.json"
    owner = observation_identity(r)
    chain = [tip]
    prior = None
    if os.path.lexists(path):
        prior = json.loads(registry.read(path))
        require(isinstance(prior, dict) and prior.get("owner") == owner, PENDING)
        successors = prior.get("successors", [])
        require(isinstance(successors, list) and len(successors) < 16, PENDING)
        chain = [prior.get("tip"), *successors]
        require(
            all(isinstance(sha, str) and re.fullmatch(source.OID, sha) for sha in chain), PENDING
        )
        saved = chain[-1]
        if saved != tip:
            pin = git(r.store, "for-each-ref", "--format=%(objectname)", "refs/quick/pins/" + saved)
            if pin:
                require(pin == saved, PENDING)
                prove_successors(r, chain)
                witness = verified(r)
                if not witness or relation(r, saved, witness) not in ("current", "behind"):
                    require(continuous(r, saved), PENDING)
                    remember(r, saved)
                chain = [tip]
                prior = None
            else:
                require(len(chain) < 16 and tip not in chain, ANCESTRY)
                chain.append(tip)
    record = {"owner": owner, "tip": chain[0], "successors": chain[1:]}
    registry.write(path, json.dumps(record))
    if download:
        try:
            source.fetch(r.store, r.repo, r.pr, base, tip)
        except source.ERRORS:
            if not git(r.store, "for-each-ref", "--format=%(objectname)", "refs/quick/pins/" + tip):
                if prior is not None:
                    # Roll back only this failed transport, never an older observation.
                    registry.write(path, json.dumps(prior))
                else:
                    path.unlink()
            raise
    for sha in (base, tip):
        require(git(r.store, "rev-parse", "--verify", "refs/quick/pins/" + sha) == sha, PENDING)
    prove_successors(r, chain)
    return path


def checked_head(r):
    # A 5.1.0 Check could leave its only surviving observation in review.json.
    if isinstance(r, registry.Review) and not r.remote_rewritten:
        return r.latest_head
    return ""


def continuous(r, tip):
    # A successful ordinary push advances the tracking ref. Git may also move
    # it backwards on a manual fetch. Include its retained tips, never messages.
    tracked = git(r.store, "rev-parse", "--verify", tracking(r))
    history = git(r.store, "reflog", "show", "--format=%H", tracking(r)).splitlines()
    tips = set(history) | {tracked, r.head, checked_head(r) or r.head}
    # Check and Refresh observations survive tracking resets and reflog expiry.
    saved = verified(r)
    if saved:
        tips.add(saved)
    require(all(re.fullmatch(source.OID, sha) for sha in tips), REWIND)
    tips.discard(tip)
    while tips:
        batch = [tips.pop() for _ in range(min(128, len(tips)))]
        if git(r.store, "rev-list", "--max-count=1", *batch, "^" + tip):
            return False
    return True


def status(r, live=False):
    from orcan.quick_review import ERRORS, checkout

    result = {
        "branch": None,
        "local_head": None,
        "dirty": None,
        "relation": "unknown",
        "remote_state": "unavailable",
        "remote_head": None,
        "shallow": None,
    }
    if r.status == "cleaned":
        return result
    try:
        checkout(r)
        head = local(r)
        result.update(local_head=head, dirty=dirty(r), shallow=(r.store / "shallow").exists())
        if not r.head_repo:
            result["remote_state"] = "legacy"
            return result
        result["branch"] = r.head_branch
        if not r.unavailable and r.host == source.host():
            remote = git(r.store, "rev-parse", "--verify", tracking(r))
            require(re.fullmatch(source.OID, remote))
            state = "cached"
            if live or r.remote_rewritten:
                state = "rewritten" if r.remote_rewritten else "verified"
                remote = r.latest_head
            result.update(remote_head=remote, remote_state=state)
            result["relation"] = relation(r, head, remote)
    except ERRORS:
        pass
    return result


def pre_push(args, stream):
    """Resolve only the registered current worktree, never a path from the push arguments."""
    from orcan.quick_review import verify_tree

    admin = Path.cwd()
    require(len(admin.parents) >= 3)
    folder = admin.parent if admin.name.startswith("tree-") else admin.parents[2]
    parent = folder.parent if folder.name.startswith("project-") else folder
    require(parent.parent == registry.registry() and registry.KEY.fullmatch(parent.name))
    with registry.locked(parent):
        review = registry.lookup(parent.name)
        require(review and review.status != "cleaned", "Review unavailable")
        require(
            not any(
                os.path.lexists(parent / (n + ".json")) for n in ("refresh", "opening", "adding")
            ),
            "Finish interrupted Quick Review operation first",
        )
        require(not os.path.lexists(parent / "observation.json"), PENDING)
        review.verify()
        r = next((x for x in [review, *review.attachments()] if x.folder == folder), None)
        require(
            r and r.head_repo and admin in (r.tree, r.store / "worktrees" / r.tree.name),
            "Not the current verified checkout",
        )
        verify_tree(r)
        require(args == ["origin", url(r)], "Unexpected push destination")
        data = stream.read(4097)
        require(len(data) <= 4096)
        if not data:
            return
        rows = data.decode().splitlines()
        require(len(rows) == 1 and len(rows[0].split()) == 4, "Push only the PR source branch")
        src, tip, dest, old = rows[0].split()
        require(
            src == dest == ref(r) and tip == local(r) and old != ZERO,
            "Ref creation, deletion or redirection refused",
        )
        _, published, base_branch = observe(r)
        require(
            base_branch == r.base_branch,
            "PR base branch changed. Inspect Check and confirm Refresh, or open the extra PR separately.",
        )
        require(old == published, "PR head changed. Check again.")
        require(continuous(r, old), REWIND)
        git(r.tree, "merge-base", "--is-ancestor", old, tip)
