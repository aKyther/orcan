"""Explicit removal of one Quick Review. Never resolve a checkout link for deletion."""

import hashlib
import os
import stat
from contextlib import contextmanager
from pathlib import Path

from orcan import quick_registry as registry
from orcan.quick_git import require

WARNING = (
    "Permanent loss of ALL generations and Git commits.",
    "Includes unsaved, untracked and ignored files,",
    "all private projects, Git stores, context and history.",
    "Shared sources and external runtime caches stay.",
)


@contextmanager
def opened(name, parent=None):
    fd = os.open(name, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


def mount(fd):
    # st_dev alone cannot detect a same-device bind mount on Linux.
    with Path(f"/proc/self/fdinfo/{fd}").open() as stream:
        for line in stream:
            if line.startswith("mnt_id:"):
                return int(line.split()[1])
    raise ValueError("Mount identity unavailable")


def identity(info):
    return (
        info.st_dev,
        info.st_ino,
        info.st_mode,
        info.st_size,
        info.st_ctime_ns,
        info.st_mtime_ns,
    )


def inventory(fd, device, mount_id, path=(), result=None):
    if result is None:
        result = {}
    require(len(path) < 128 and mount(fd) == mount_id, "Nested mount or excessive directory depth")
    require(os.access(".", os.W_OK | os.X_OK, dir_fd=fd), "Review directory is not writable")
    result[path] = identity(os.fstat(fd))
    with os.scandir(fd) as entries:
        for item in entries:
            require(len(result) < 500000, "Review too large for safe deletion")
            info = item.stat(follow_symlinks=False)
            require(info.st_dev == device, "Nested mount")
            key = (*path, item.name)
            if stat.S_ISDIR(info.st_mode):
                with opened(item.name, fd) as child:
                    require(identity(os.fstat(child)) == identity(info), "Directory changed")
                    inventory(child, device, mount_id, key, result)
            else:
                result[key] = identity(info)
    return result


def erase(fd, snapshot, mount_id, path=(), unlinked=None):
    if unlinked is None:
        unlinked = set()
    require(mount(fd) == mount_id and identity(os.fstat(fd)) == snapshot[path], "Directory changed")
    for name in os.listdir(fd):
        key = (*path, name)
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        actual = identity(info)
        expected = snapshot.get(key)
        # A previous unlink of the same inode updates ctime on its other links.
        if expected and actual[:2] in unlinked:
            expected = (*expected[:4], actual[4], expected[5])
        require(actual == expected, "Review changed during deletion")
        if stat.S_ISDIR(info.st_mode):
            with opened(name, fd) as child:
                erase(child, snapshot, mount_id, key, unlinked)
            require(os.path.samestat(info, os.stat(name, dir_fd=fd, follow_symlinks=False)))
            os.rmdir(name, dir_fd=fd)
        else:
            os.unlink(name, dir_fd=fd)
            if info.st_nlink > 1:
                unlinked.add(actual[:2])


def verify_store(r):
    from orcan.quick_review import checked_store

    folder = r.folder
    store = checked_store(r)
    # Allow edited files, branches and detached commits. Never operate on a
    # Git admin directory pointing to a checkout outside this entry.
    admin = store / "worktrees"
    if os.path.lexists(admin):
        for entry in registry.directory(admin).iterdir():
            registry.directory(entry)
            tree = folder / entry.name
            require(
                entry.name.startswith("tree-")
                and not os.path.lexists(entry / "locked")
                and registry.read(entry / "gitdir") == f"{tree}/.git\n"
                and registry.read(registry.directory(tree) / ".git") == f"gitdir: {entry}\n",
                "Locked or foreign worktree",
            )


def delete(r, force=""):
    from orcan.quick_review import exclusive, idle_tree, quiet

    folder = r.folder
    require(
        registry.lookup(r.key) == r,
        "Review identity changed",
    )
    registry.directory(r.root)
    if not os.path.lexists(folder / "name"):
        # A legacy entry must still have its exact manifest and project links.
        r.verify()
    for project in [r, *r.attachments()]:
        registry.directory(project.folder)
        verify_store(project)
    with opened(folder.parent) as parent, opened(r.key, parent) as fd:
        info = os.fstat(fd)
        mount_id = mount(parent)
        snapshot = inventory(fd, os.fstat(parent).st_dev, mount_id)
        code = hashlib.sha256(os.fsencode(folder))
        for item in sorted(snapshot.items()):
            code.update(repr(item).encode())
        phrase = f"DELETE {r.name} {code.hexdigest()[:16]}"
        if not force:
            return {"name": r.name, "warning": " ".join(WARNING), "confirmation": phrase}
        require(force == phrase, "Wrong confirmation or review changed. Preview again.")
        with exclusive(r):
            quiet(r)
            idle_tree(folder)
            require(
                registry.lookup(r.key) == r and inventory(fd, info.st_dev, mount_id) == snapshot,
                "Review changed. Preview again.",
            )
            quiet(r)
            require(os.path.samestat(info, folder.lstat()))
            erase(fd, snapshot, mount_id)
            require(os.path.samestat(info, os.stat(r.key, dir_fd=parent, follow_symlinks=False)))
            os.rmdir(r.key, dir_fd=parent)
        return {"deleted": r.name}
