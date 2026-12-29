"""Private project checkouts live beside generations of one Quick Review."""

import json
import os
import re
import secrets
import tempfile
from dataclasses import dataclass, fields
from pathlib import Path

from orcan import quick_branch as branch
from orcan import quick_git as source
from orcan import quick_registry as registry
from orcan.quick_git import git, require


@dataclass(frozen=True)
class Private:
    owner: registry.Review
    mode: str
    project: str
    label: str
    generation: str
    head: str
    head_branch: str
    repo: str = ""
    pr: str = ""
    base: str = ""
    base_branch: str = ""
    head_repo: str = ""
    head_repo_id: int = 0
    base_repo_id: int = 0

    def __post_init__(self):
        require(
            re.fullmatch(r"[0-9a-f]{16}", self.generation)
            and re.fullmatch(rf"{source.PART}(?:/{source.PART}){{0,3}}", self.project)
            and re.fullmatch(source.PART, self.label)
            and self.label not in ("AGENTS.md", "CLAUDE.md", "REVIEW.md")
            and source.safe_ref(self.head_branch)
            and re.fullmatch(source.OID, self.head)
        )
        if self.mode == "worktree":
            require(
                not any(
                    (
                        self.repo,
                        self.pr,
                        self.base,
                        self.base_branch,
                        self.head_repo,
                        self.head_repo_id,
                        self.base_repo_id,
                    )
                )
            )
        else:
            require(
                self.mode == "pr"
                and re.fullmatch(source.REPO, self.repo)
                and re.fullmatch(source.NUMBER, self.pr)
                and re.fullmatch(source.OID, self.base)
                and re.fullmatch(source.REPO, self.head_repo)
                and self.repo == self.repo.lower()
                and self.head_repo == self.head_repo.lower()
                and source.safe_ref(self.base_branch)
                and all(type(i) is int and i > 0 for i in (self.base_repo_id, self.head_repo_id))
                and (self.repo == self.head_repo) == (self.base_repo_id == self.head_repo_id)
                and (self.repo != self.head_repo or self.base_branch != self.head_branch)
            )

    def record(self):
        return {f.name: getattr(self, f.name) for f in fields(self) if f.name != "owner"}

    @property
    def host(self):
        return self.owner.host

    @property
    def folder(self):
        return self.owner.folder / ("project-" + self.generation)

    @property
    def store(self):
        return self.folder / "objects.git"

    @property
    def tree(self):
        return self.folder / ("tree-" + self.generation)


def local_revision(project):
    common = source.common_dir(project)
    path = source.project(project)
    options = ("-c", "protocol.https.allow=never", "rev-parse")
    require(
        git(path, *options, "--path-format=absolute", "--git-common-dir") == str(common)
        and git(path, *options, "--show-toplevel") == str(path),
        "Unverified sandbox checkout",
    )
    head = git(path, *options, "--verify", "HEAD")
    require(re.fullmatch(source.OID, head), "Local commit required")
    return common, head


def import_tip(item, store):
    # Expose just one commit through a disposable bare repo. Never run
    # upload-pack in the source or keep a dependency on its object files.
    common, head = local_revision(item.project)
    objects = common / "objects"
    require(
        head == item.head
        and objects.resolve(strict=True) == objects
        and objects.is_dir()
        and str(objects).isprintable()
        and not (objects / "info").is_symlink()
        and not os.path.lexists(objects / "info/alternates"),
        "Local object source unavailable",
    )
    with tempfile.TemporaryDirectory(dir=store.parent) as tmp:
        view = Path(tmp)
        git(view, "init", "--bare", "--template=")
        (view / "objects/info").mkdir(exist_ok=True)
        registry.write(view / "objects/info/alternates", str(objects) + "\n")
        registry.write(view / "refs/heads/snapshot", head + "\n")
        registry.write(view / "shallow", head + "\n")
        git(
            store,
            "-c",
            "protocol.file.allow=always",
            "-c",
            "protocol.https.allow=never",
            "fetch",
            "--update-shallow",
            "--no-tags",
            "--no-write-fetch-head",
            "--no-recurse-submodules",
            view.as_uri(),
            "refs/heads/snapshot:" + branch.ref(item),
            timeout=120,
        )
    require(
        git(store, "rev-parse", branch.ref(item)) == head
        and git(store, "cat-file", "-t", head) == "commit",
        "Local snapshot mismatch",
    )


def prepare(item):
    from orcan.quick_review import verify_tree

    # Only the temporary store is disposable. Once the checkout is published
    # it belongs to the review until an explicitly confirmed Delete.
    with tempfile.TemporaryDirectory(dir=item.owner.folder) as tmp:
        store = Path(tmp) / "objects.git"
        store.mkdir(mode=0o700)
        git(store, "init", "--bare", "--template=")
        git(store, "config", "core.logAllRefUpdates", "true")
        if item.mode == "pr":
            branch.configure(item, store)
            source.fetch(store, item.repo, item.pr, item.base, item.head)
            git(store, "update-ref", branch.ref(item), item.head, branch.ZERO)
            git(store, "update-ref", branch.tracking(item), item.head, branch.ZERO)
        else:
            git(store, "config", "push.default", "nothing")
            git(store, "config", "core.hooksPath", str(branch.HOOKS))
            import_tip(item, store)
        item.folder.mkdir(mode=0o700)
        store.rename(item.store)
    registry.write(
        item.folder / "config.sha256", registry.digest(registry.read(item.store / "config"))
    )
    git(item.store, "worktree", "add", str(item.tree), item.head_branch, timeout=120)
    verify_tree(item)
    require(branch.local(item) == item.head)


def add(r, project, mode, pr):
    require(len(r.private) + len(r.extra) < 12, "Review project limit reached")
    if mode == "mount":
        r.add(project)
        return Path(project).name
    require(mode in ("worktree", "pr"))
    if mode == "worktree":
        require(
            not any(x.project == project and x.mode == mode for x in r.attachments()),
            "Private worktree already linked",
        )
    if mode == "pr":
        require(r.host == source.host(), "Different GitHub host")
        repo = source.origin(project)
        pr = source.number(repo, pr)
        require(
            (repo, pr) not in {(x.repo, x.pr) for x in [r, *r.attachments()]}, "PR already linked"
        )
    suffix = "pr-" + pr if mode == "pr" else "wt"
    stem = Path(project).name[:75] + "-" + suffix
    names = {p["name"].casefold() for p in r.workspace()["projects"]}
    label = next(
        (
            name
            for name in [stem, *[f"{stem}-{i}" for i in range(2, 15)]]
            if name.casefold() not in names and not os.path.lexists(r.root / name)
        ),
        None,
    )
    require(label, "Project link conflict")
    generation = secrets.token_hex(8)
    if mode == "pr":
        base, head, base_branch, head_branch, remote, remote_id, base_id = source.revisions(
            repo, pr
        )
        item = Private(
            r,
            mode,
            project,
            label,
            generation,
            head,
            head_branch,
            repo,
            pr,
            base,
            base_branch,
            remote,
            remote_id,
            base_id,
        )
    else:
        _, head = local_revision(project)
        item = Private(r, mode, project, label, generation, head, "review/" + r.name + "/" + label)
    prepare(item)
    r.add(project, item)
    return label


def recover_add(r, project, mode, pr):
    from orcan.quick_refresh import identity
    from orcan.quick_review import checkout, verify_tree

    marker = r.folder / "adding.json"
    data = json.loads(registry.read(marker))
    stop = "Interrupted Add. Retry the same project and mode or inspect space."
    require(
        isinstance(data, dict)
        and data.get("paths") == identity(r)
        and project == data.get("project"),
        stop,
    )
    item = Private(r, **data["private"]) if data.get("private") else None
    require(mode == (item.mode if item else "mount"), stop)
    if mode == "pr":
        require(
            r.host == source.host()
            and source.origin(project) == item.repo
            and source.number(item.repo, pr) == item.pr,
            stop,
        )
    label = item.label if item else Path(project).name
    verify_tree(r)
    if registry.digest(r.manifest()) == data.get("after"):
        checkout(r)
        marker.unlink()
        return label
    old = r.manifest()
    require(registry.digest(old) == data.get("before"), stop)
    if registry.read(r.root / ".manifest.json") == old:
        checkout(r)
    if item:
        require(item.project == project, stop)
        verify_tree(item)
        r.private.append(item.record())
    else:
        r.extra.append(project)
    require(registry.digest(r.manifest()) == data.get("after"), stop)
    path = r.root / ".manifest.json"
    current = registry.read(path)
    require(current in (old, r.manifest()), stop)
    link = r.root / label
    if not os.path.lexists(link):
        require(current == old, stop)
        link.symlink_to(item.tree if item else source.project(project))
    require(os.readlink(link) == str(item.tree if item else source.project(project)), stop)
    if current == old:
        registry.write(path, r.manifest())
    checkout(r)
    r.save()
    marker.unlink()
    return label


def current_branch(item):
    from orcan.quick_review import ERRORS, verify_links

    try:
        admin = verify_links(item)
        target = registry.read(admin / "HEAD").strip()
        if re.fullmatch(source.OID, target):
            return "detached " + target[:12]
        if target.startswith("ref: refs/heads/"):
            name = target.removeprefix("ref: refs/heads/")
            if source.safe_ref(name):
                return name
    except ERRORS:
        pass
    return None


def describe(r):
    from orcan.quick_review import ERRORS

    rows = [
        {
            "name": r.repo.split("/")[1],
            "mode": "primary",
            "branch": current_branch(r),
            "repo": r.repo,
            "pr": r.pr,
            "head_repo": r.head_repo,
        }
    ]
    for rel in r.extra:
        name = None
        try:
            _, tip = local_revision(rel)
            value = git(
                source.project(rel),
                "-c",
                "protocol.https.allow=never",
                "rev-parse",
                "--abbrev-ref",
                "HEAD",
            )
            if value == "HEAD":
                name = "detached " + tip[:12]
            elif source.safe_ref(value):
                name = value
        except ERRORS:
            pass
        rows.append({"name": Path(rel).name, "mode": "mount", "project": rel, "branch": name})
    for item in r.attachments():
        rows.append(
            {
                "name": item.label,
                "mode": item.mode,
                "project": item.project,
                "branch": current_branch(item),
                "repo": item.repo,
                "pr": item.pr,
                "head_repo": item.head_repo,
            }
        )
    return rows
