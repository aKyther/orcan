"""Recoverable, forward-only update of a private checkout under its exclusive lease."""

import json
import re
import tempfile
from dataclasses import asdict, replace
from pathlib import Path

from orcan import quick_branch as branch
from orcan import quick_git as source
from orcan import quick_registry as registry
from orcan.quick_git import git, require

STOP = "Interrupted Refresh: inspect local files, index and pins before retrying. No reset."


def identity(r):
    ids = []
    for path in (r.folder, r.root, r.tree, r.store, r.store / "worktrees" / r.tree.name):
        info = registry.directory(path).stat()
        ids.append([info.st_dev, info.st_ino])
    return ids


def fingerprint(r):
    fields = asdict(r)
    if not fields["remote_rewritten"]:
        fields.pop("remote_rewritten")
    if not fields["checked_base_branch"]:
        fields.pop("checked_base_branch")  # Compatibility with older journals.
    return registry.digest(json.dumps(fields, sort_keys=True))


def exact_files(r, revision):
    # Rebuild a temporary index without stat caches, assume-unchanged or sparse bits.
    require(not branch.unsafe_index(r) and not git(r.tree, "ls-files", "--others", "-z"), STOP)
    with tempfile.TemporaryDirectory() as tmp:
        index = str(Path(tmp) / "index")
        git(r.tree, "read-tree", revision, index=index)
        git(r.tree, "diff", "--no-ext-diff", "--no-textconv", "--exit-code", revision, index=index)
    git(r.tree, "diff-index", "--cached", "--quiet", revision, "--")


def advance(r, new, old):
    exact_files(r, old)
    intent = {
        "before": fingerprint(r),
        "paths": identity(r),
        "local": old,
        "base": new.base,
        "head": new.head,
        "base_branch": new.base_branch,
    }
    publish(r, new, intent, retry=False)


def finish_tracking(r, intent):
    """Replay the post-publication writes before dropping the journal."""
    require(
        r.host == source.host()
        and r.head_repo
        and (intent.get("head"), intent.get("base"), intent.get("base_branch"))
        == (r.head, r.base, r.base_branch)
        and intent.get("paths") == identity(r)
        and registry.lookup(r.key) == r
        and branch.local(r) == r.head,
        STOP,
    )
    tip = r.latest_head
    if r.changed != "updated" or tip == r.head:
        return
    require(
        git(r.store, "rev-parse", "refs/quick/pins/" + tip) == tip
        and branch.relation(r, r.head, tip) == "behind",
        STOP,
    )
    ref = branch.tracking(r)
    tracked = git(r.store, "rev-parse", "--verify", ref)
    # A concurrent fetch may already have advanced beyond the saved tip.
    if tracked != r.head:
        require(branch.relation(r, tip, tracked) in ("current", "behind"), STOP)
    require(branch.continuous(r, tip if tracked == r.head else tracked), STOP)
    branch.remember(r, tip)
    if tracked == r.head:
        git(r.store, "update-ref", "--no-deref", ref, tip, r.head)


def finish(r):
    from orcan.quick_review import checkout, idle_tree, quiet

    intent = json.loads(registry.read(r.folder / "refresh.json"))
    require(isinstance(intent, dict) and intent.get("paths") == identity(r), STOP)
    quiet(r)
    idle_tree(r.tree)
    if intent.get("after") == fingerprint(r):
        # Publication can precede both the tracking update and journal unlink.
        checkout(r)
        finish_tracking(r, intent)
        (r.folder / "refresh.json").unlink()
        return r
    require(intent.get("before") == fingerprint(r), STOP)
    require(
        all(re.fullmatch(source.OID, intent.get(k, "")) for k in ("head", "base", "local"))
        and source.safe_ref(intent.get("base_branch")),
        STOP,
    )
    new = replace(
        r,
        previous=r.head if r.head != intent["head"] else r.previous,
        base=intent["base"],
        head=intent["head"],
        latest_base=intent["base"],
        latest_head=intent["head"],
        base_branch=intent["base_branch"],
        checked_base_branch=intent["base_branch"],
        remote_rewritten=False,
        status="active",
        changed="current",
        unavailable=False,
    )
    new.validate(r.key)
    publish(r, new, intent, retry=True)
    return new


def legacy_pins(r, new, intent):
    """Freeze the old evidence before importing any new base or source pins."""
    path = r.folder / "refresh.json"
    present = set()
    for line in git(
        r.store, "for-each-ref", "--format=%(objectname) %(refname)", "refs/quick/pins"
    ).splitlines():
        sha, _, ref = line.partition(" ")
        require(re.fullmatch(source.OID, sha) and ref == "refs/quick/pins/" + sha, STOP)
        present.add(sha)
    if "legacy_pins" not in intent:
        require("legacy_digest" not in intent and json.loads(registry.read(path)) == intent, STOP)
        intent["legacy_pins"] = sorted(present)
        intent["legacy_digest"] = registry.digest(json.dumps(intent, sort_keys=True))
        registry.write(path, json.dumps(intent))
    pins = intent["legacy_pins"]
    body = {k: v for k, v in intent.items() if k != "legacy_digest"}
    require(
        intent.get("legacy_digest") == registry.digest(json.dumps(body, sort_keys=True))
        and isinstance(pins, list)
        and all(isinstance(sha, str) and sha in present for sha in pins)
        and {r.head, new.head, new.base} <= set(pins),
        STOP,
    )
    return set(pins) - {r.base, new.base}


def recover_observation(r, new, intent, current):
    # After the local branch moved, replay the verified observation even
    # if the network is down or the author has since rewound the branch.
    marker = None
    if current == new.head and "observed" in intent:
        pair = intent["observed"]
        require(
            isinstance(pair, list)
            and len(pair) == 2
            and all(isinstance(v, str) and re.fullmatch(source.OID, v) for v in pair),
            STOP,
        )
        base, tip = pair
        require(branch.verified(r) == tip, STOP)
        for sha in pair:
            require(git(r.store, "rev-parse", "refs/quick/pins/" + sha) == sha, STOP)
    else:
        base, tip, target = branch.observe(r)
        require(
            target == new.base_branch,
            "Base branch changed during recovery. Inspect the PR before retrying.",
        )
        pins = legacy_pins(r, new, intent) if "observed" not in intent else set()
        marker = branch.fetch_observation(
            r, base, tip, download=(base, tip) != (new.base, new.head)
        )
        while pins:
            batch = [pins.pop() for _ in range(min(128, len(pins)))]
            require(not git(r.store, "rev-list", "--max-count=1", *batch, "^" + tip), STOP)
    forward = branch.relation(r, new.head, tip) in ("current", "behind") and branch.continuous(
        r, tip
    )
    if forward:
        branch.remember(r, tip)
    if marker:
        marker.unlink()
    require(forward, "Cannot prove the saved head leads to the current PR. Inspect the branch.")
    if (base, tip) != (new.base, new.head):
        new.latest_base, new.latest_head = base, tip
        new.changed = "updated"


def publish(r, new, intent, *, retry):
    from orcan.quick_review import checkout, idle_tree, quiet, verify_tree

    old = intent["local"]
    journal = r.folder / "refresh.json"
    manifest = r.root / ".manifest.json"
    require(r.host == source.host() and r.head_repo, STOP)
    verify_tree(r)
    current = branch.local(r)
    require(current in (old, new.head), STOP)
    if retry:
        require(
            branch.relation(r, r.head, old) in ("current", "behind")
            and branch.relation(r, old, new.head) in ("current", "behind"),
            STOP,
        )
        for sha in (new.head, new.base):
            require(git(r.store, "rev-parse", "refs/quick/pins/" + sha) == sha, STOP)
        require(git(r.store, "rev-parse", branch.tracking(r)) == new.head, STOP)
    installed = registry.read(manifest)
    require(installed in (r.manifest(), new.manifest()), STOP)
    checkout(r if installed == r.manifest() else new)
    # A completed read-tree may precede the ref update. Only those two exact
    # index/working tree states are resumable. Mixed files require inspection.
    target_tree = git(r.tree, "rev-parse", new.head + "^{tree}")
    indexed = git(r.tree, "write-tree")
    at_target = indexed == target_tree
    if not at_target:
        require(current == old and installed == r.manifest(), STOP)
    if retry:
        try:
            exact_files(r, new.head if at_target else old)
        except source.Refused as error:
            raise source.Refused(STOP) from error
        recover_observation(r, new, intent, current)
    if not at_target:
        # Exercise the same parser and limits on the proposed index before
        # read-tree can change either the real index or the working files.
        with tempfile.TemporaryDirectory() as tmp:
            index = str(Path(tmp) / "index")
            git(r.tree, "read-tree", new.head, index=index)
            require(not branch.scan_index(r, index), STOP)
    with new.publishing():
        # The verified observation now replaces the legacy snapshot atomically.
        intent.pop("legacy_pins", None)
        intent.pop("legacy_digest", None)
        intent["observed"] = [new.latest_base, new.latest_head]
        intent["after"] = fingerprint(new)
        quiet(r)
        idle_tree(r.tree)
        require(identity(r) == intent["paths"] and registry.lookup(r.key) == r, STOP)
        require(branch.local(r) == current and git(r.tree, "write-tree") == indexed, STOP)
        registry.write(journal, json.dumps(intent))
        if not at_target:
            git(r.tree, "update-index", "--refresh")
            git(r.tree, "read-tree", "-m", "-u", old, new.head, timeout=120)
        exact_files(r, new.head)
        if current != new.head:
            require(git(r.tree, "symbolic-ref", "HEAD") == branch.ref(r), STOP)
            git(r.tree, "update-ref", "--no-deref", branch.ref(r), new.head, old)
        require(branch.local(new) == new.head and not branch.dirty(new), STOP)
        for name in ("AGENTS.md", "CLAUDE.md"):
            path = r.root / name
            # Preserve custom instructions, including files from older versions.
            if path.lstat().st_size == len(r.context().encode()):
                try:
                    generated = registry.read(path) == r.context()
                except UnicodeError:
                    generated = False
                if generated:
                    registry.write(path, new.context())
        require(registry.read(manifest) == installed, STOP)
        registry.write(manifest, new.manifest())
        checkout(new)
    finish_tracking(new, intent)
    journal.unlink()
