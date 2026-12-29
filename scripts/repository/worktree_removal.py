"""Bind a workspace editor removal to one registered linked Git checkout."""

from __future__ import annotations

import hashlib
import os
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from context_selection import NAME_RE
from git_worktrees import is_under_managed_root, managed_root, read_managed_registry


def check(ok):
    if not ok:
        raise ValueError(
            "Managed worktree changed or ownership uncertain. Keep its directory and reopen."
        )


def git(path, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    result = subprocess.run(
        [
            "git",
            "-C",
            str(path),
            "-c",
            "core.fsmonitor=false",
            "-c",
            "core.hooksPath=/dev/null",
            *args,
        ],
        capture_output=True,
        env=env,
        check=False,
        timeout=15,
    )
    check(result.returncode == 0)
    return result.stdout.removesuffix(b"\n")


def inode(path):
    info = path.lstat()
    return info.st_dev, info.st_ino


def stamp(info):
    return info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_ctime_ns, info.st_mtime_ns


def mount_id(fd):
    # st_dev alone misses bind mounts inside a checkout on Linux.
    if sys.platform.startswith("linux"):
        with Path(f"/proc/self/fdinfo/{fd}").open() as stream:
            for line in stream:
                if line.startswith("mnt_id:"):
                    return int(line.split()[1])
        raise ValueError("Cannot verify worktree mount")
    return os.fstat(fd).st_dev


def tree_state(path, gitlinks=None):
    """Fingerprint directory entries without following symlinks or reading file data."""
    digest = hashlib.sha256()
    remaining = 500000
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    parent = os.open(path.parent, flags)
    try:
        mount = mount_id(parent)
        device = os.fstat(parent).st_dev
    finally:
        os.close(parent)

    populated = False

    def visit(directory, parts=()):
        nonlocal remaining, populated
        depth = len(parts)
        check(depth < 128 and mount_id(directory) == mount)
        names = sorted(os.listdir(directory))
        if gitlinks and parts in gitlinks and names:
            populated = True
        for name in names:
            remaining -= 1
            check(remaining >= 0 and (depth == 0 or name != ".git"))
            info = os.stat(name, dir_fd=directory, follow_symlinks=False)
            check(info.st_dev == device)
            digest.update(repr((depth, name, stamp(info))).encode())
            child_parts = (*parts, name)
            if gitlinks and child_parts in gitlinks and not stat.S_ISDIR(info.st_mode):
                populated = True
            if stat.S_ISDIR(info.st_mode):
                child = os.open(name, flags, dir_fd=directory)
                try:
                    check(os.path.samestat(info, os.fstat(child)))
                    visit(child, child_parts)
                finally:
                    os.close(child)

    root = os.open(path, flags)
    try:
        visit(root)
    finally:
        os.close(root)
    return digest.digest(), populated


@dataclass(frozen=True)
class Target:
    workspace: str
    project: str
    path: Path
    admin: Path
    identity: tuple

    @property
    def label(self):
        return f"{self.workspace}/{self.project}"

    @classmethod
    def inspect(cls, workspace, project, path):
        check(NAME_RE.fullmatch(workspace) and NAME_RE.fullmatch(project))
        check(
            not any(
                os.environ.get(key)
                for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")
            )
        )
        root = managed_root()
        check(
            root.resolve() == root
            and path.is_absolute()
            and path.resolve(strict=True) == path
            and is_under_managed_root(path)
            and len(path.relative_to(root).parts) == 2
            and not path.is_mount()
        )
        entries = read_managed_registry(root).get("worktrees", [])
        check(isinstance(entries, list) and all(isinstance(e, dict) for e in entries))
        matches = [e for e in entries if e.get("path") == str(path)]
        check(len(matches) == 1)
        entry = matches[0]
        check(entry.get("workspace") == workspace and entry.get("project") == project)
        repo = Path(entry.get("repo", ""))
        check(
            repo.is_absolute()
            and repo.resolve(strict=True) == repo
            and not repo.is_relative_to(path)
        )
        marker = path / ".git"
        check(stat.S_ISREG(marker.lstat().st_mode))
        common = Path(
            os.fsdecode(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir"))
        )
        admin = Path(os.fsdecode(git(path, "rev-parse", "--absolute-git-dir")))
        check(
            common.resolve() == common
            and admin.resolve() == admin
            and admin.parent == common / "worktrees"
            and not os.path.lexists(admin / "locked")
            and not os.path.lexists(admin / "index.lock")
        )
        check(
            git(path, "rev-parse", "--show-toplevel") == os.fsencode(path)
            and git(path, "rev-parse", "--path-format=absolute", "--git-common-dir")
            == os.fsencode(common)
        )
        backlink = admin / "gitdir"
        check(
            stat.S_ISREG(backlink.lstat().st_mode)
            and backlink.stat().st_size <= 4096
            and (admin / os.fsdecode(backlink.read_bytes().removesuffix(b"\n"))).resolve() == marker
        )
        branch = git(path, "symbolic-ref", "HEAD")
        check(branch == os.fsencode("refs/heads/" + entry["branch"]))
        identity = (
            os.environ.get("ORCAN_NAMED_INSTANCE", ""),
            root,
            repo,
            admin,
            common,
            *(inode(d) for d in (root, repo, path, admin, common)),
            stamp(marker.lstat()),
            stamp(backlink.lstat()),
            branch,
            git(path, "rev-parse", "HEAD"),
        )
        return cls(workspace, project, path, admin, identity)

    def verify(self):
        check(self == self.inspect(self.workspace, self.project, self.path))

    def snapshot(self):
        self.verify()
        flags = git(self.path, "ls-files", "-v", "--stage", "-z").split(b"\0")
        gitlinks = {
            tuple(os.fsdecode(row.split(b"\t", 1)[1]).split("/"))
            for row in flags
            if row[2:].startswith(b"160000 ")
        }
        tree, populated = tree_state(self.path, gitlinks)
        dirty = populated or bool(
            git(self.path, "status", "--porcelain=v1", "-z", "--ignored", "--untracked-files=all")
        )
        dirty = dirty or any(flag[:1].islower() or flag.startswith(b"S ") for flag in flags)
        # Git removes the linked worktree's administration directory too.
        state = dirty, tree, tree_state(self.admin)[0]
        self.verify()
        return state
