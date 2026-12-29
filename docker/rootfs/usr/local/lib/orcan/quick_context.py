"""On-demand main PR context. Remote material never enters review state."""

import json
import os
import re
import stat
import time
from contextlib import contextmanager

from orcan import quick_branch as branch
from orcan import quick_git as source
from orcan import quick_registry as registry
from orcan.quick_git import ERRORS, git, require


def owner(r):
    return [r.key, r.base_repo_id, r.head_repo_id, r.head_repo, r.head_branch]


def reviewed(r):
    path = r.folder / "reviewed.json"
    if not os.path.lexists(path):
        return None
    data = json.loads(registry.read(path))
    require(
        isinstance(data, dict)
        and data.get("owner") == owner(r)
        and all(
            isinstance(data.get(k), str) and re.fullmatch(source.OID, data[k])
            for k in ("base", "head")
        )
        and source.safe_ref(data.get("base_branch")),
        "Invalid reviewed marker",
    )
    return {k: data[k] for k in ("base", "head", "base_branch")}


PIN_WARNING = "Missing or mismatched Git pins. Inspect the private refs before marking."


def same_base(r, last):
    return last and (last["base"], last["base_branch"]) == (r.base, r.base_branch)


def check_pins(r, last):
    # The object can still exist after the private ref is lost or redirected.
    tips = {r.base, r.head}
    if same_base(r, last):
        tips.add(last["head"])
    refs = {"refs/quick/pins/" + sha: sha for sha in tips}
    rows = git(
        r.store, "for-each-ref", "--format=%(refname) %(objectname) %(objecttype):%(symref)", *refs
    )
    require(
        set(rows.splitlines()) == {f"{ref} {sha} commit:" for ref, sha in refs.items()}, PIN_WARNING
    )


def mark(r, revision, preview):
    require(
        revision == (r.base, r.head, r.base_branch),
        "Pinned revisions or base branch changed. Read context again.",
    )
    require(
        r.head_repo and source.complete(r.store, r.base, r.head), "Cannot verify the pinned history"
    )
    prior = reviewed(r)  # Never overwrite an invalid or foreign marker.
    if preview is not None:
        from orcan.quick_refresh import identity

        require(preview == (identity(r), prior), "Review changed. Reload context.")
    require(registry.lookup(r.key) == r, "Review changed. Reload context.")
    check_pins(r, prior)
    saved = {"base": r.base, "head": r.head, "base_branch": r.base_branch}
    registry.write(r.folder / "reviewed.json", json.dumps({"owner": owner(r), **saved}))
    return {"review": r.name, "reviewed": saved}


def scope(r):
    try:
        last = reviewed(r)
    except ERRORS:
        return None, "invalid_marker"
    try:
        check_pins(r, last)
    except ERRORS:
        return last, "invalid_pins"
    if not last:
        return None, "unmarked"
    if not same_base(r, last):
        return last, "base_changed"
    try:
        if branch.relation(r, last["head"], r.head) in ("current", "behind"):
            return last, "incremental"
    except ERRORS:
        pass
    return last, "unproven_history"


def brief(r):
    try:
        with registry._directory_fd(r.root) as root:
            return brief_at(root)
    except ERRORS:
        return None


def brief_at(root):
    """Project/Next only, relative to a verified open workspace directory."""
    from orcan.attention import brief_fields

    try:
        with registry._directory_fd(".orcan", root) as folder:
            fd = os.open(
                "session-brief.md", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder
            )
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(fd)
                require(
                    stat.S_ISREG(info.st_mode)
                    and info.st_uid == os.getuid()
                    and info.st_nlink == 1
                    and info.st_size <= 8192
                )
                data = stream.read(8193)
                require(len(data) == info.st_size)
                return brief_fields(data.decode()) or None
    except ERRORS:
        return None


def guidance(data):
    if data["reason"] == "invalid_pins":
        return PIN_WARNING
    if data["observation_pending"]:
        return "Resolve the interrupted Check before marking."
    if data["dirty"] is not False or data["local_head"] != data["head"]:
        return "Inspect local work separately from the pinned PR."
    if data["full_review"]:
        return "Review the full pinned diff and verify history."
    if data["commits"]:
        return "Inspect the delta and recheck earlier findings."
    return "Pair already marked. Verify the assigned scope."


def context(r, remote):
    last, reason = scope(r)
    try:
        require(source.complete(r.store, r.base, r.head))
        start = last["head"] if reason == "incremental" else r.base
        span = start + ".." + r.head
        commits = git(r.store, "rev-list", "--max-count=41", span).splitlines()
        require(all(re.fullmatch(source.OID, s) for s in commits))
    except ERRORS:
        if reason != "invalid_pins":
            reason = "unproven_history"
        span, commits = None, None
    try:
        dirty = branch.dirty(r)
    except ERRORS:
        dirty = None
    result = {
        "review": r.name,
        "state": r.status,
        "brief": brief(r),
        "host": r.host,
        "project": r.repo,
        "pr": r.pr,
        "base_branch": r.base_branch,
        "branch": r.head_branch,
        "source": r.head_repo,
        "base": r.base,
        "head": r.head,
        "local_head": branch.local(r),
        "dirty": dirty,
        "reviewed": last,
        "full_review": reason != "incremental",
        "reason": reason,
        "range": span,
        "commits": commits[:40] if commits is not None else None,
        "truncated": commits is not None and len(commits) > 40,
        "observation_pending": os.path.lexists(r.folder / "observation.json"),
    }
    result["suggestion"] = guidance(result)
    if remote:
        result["remote"] = lookup(r)
    return result


def lookup(r):
    deadline = time.monotonic() + 6
    warnings = []
    result = {"untrusted": True, "warnings": warnings}
    root = f"repos/{r.repo}"
    pr = f"{root}/pulls/{r.pr}"
    commit = f"{root}/commits/{r.head}"

    def request(endpoint, fields):
        left = deadline - time.monotonic()
        require(left > 0)
        return source.api(endpoint, fields, timeout=left)

    def clean(value, size):
        if value is None:
            return None
        require(isinstance(value, str))
        if len(value) > size and "text truncated" not in warnings:
            warnings.append("text truncated")
        return "".join(c if c.isprintable() else " " for c in value[:size])

    try:
        require(r.host == source.host() and r.head_repo)
        row = request(
            pr,
            "[.number,.html_url,.base.repo.id,.base.sha,.base.ref,"
            ".head.repo.id,.head.sha,.head.ref,.title,.body]",
        )
        require(
            isinstance(row, list)
            and len(row) == 10
            and isinstance(row[1], str)
            and all(type(row[i]) is int for i in (0, 2, 5))
        )
        row[1] = row[1].lower()
        if row[:8] != [
            int(r.pr),
            f"https://{r.host}/{r.repo}/pull/{r.pr}",
            r.base_repo_id,
            r.base,
            r.base_branch,
            r.head_repo_id,
            r.head,
            r.head_branch,
        ]:
            warnings.append("PR changed or identity mismatch")
            return result
        result.update(title=clean(row[8], 160), description=clean(row[9], 640))
    except ERRORS:
        warnings.append("PR unavailable")
        return result

    # Review bodies can belong to earlier revisions. Keep their commit IDs.
    for name, endpoint, fields in (
        ("reviews", pr + "/reviews", "[.[]|[.commit_id,.state,.body]]"),
        ("comments", pr + "/comments", "[.[]|[.original_commit_id,.path,.body]]"),
        (
            "checks",
            commit + "/check-runs",
            "[.check_runs[]|[.head_sha,.name,(.conclusion // .status)]]",
        ),
        ("statuses", commit + "/status", ".sha as $sha | [.statuses[]|[$sha,.context,.state]]"),
    ):
        try:
            rows = request(endpoint + "?per_page=4", fields)
            require(isinstance(rows, list))
            items = []
            for row in rows[:3]:
                require(isinstance(row, list) and len(row) == 3)
                sha, label, text = row
                require(isinstance(sha, str) and re.fullmatch(source.OID, sha))
                ci = name in ("checks", "statuses")
                require(not ci or sha == r.head)
                items.append(
                    {"sha": sha, "label": clean(label, 48), "text": clean(text, 32 if ci else 128)}
                )
            result[name] = items
            if len(rows) > 3:
                warnings.append(name + " truncated")
        except ERRORS:
            warnings.append(name + " unavailable")
    return result


def local_lines(data):
    reasons = {
        "unmarked": "no reviewed pair",
        "invalid_marker": "invalid marker",
        "invalid_pins": "missing or mismatched Git pins",
        "base_changed": "base changed",
        "unproven_history": "uncertain history",
    }
    yield (
        "Full review: " + reasons[data["reason"]]
        if data["full_review"]
        else "Incremental review since last marking"
    )
    yield "Base " + data["base"]
    yield "Head " + data["head"]
    dirty = {True: "dirty", False: "clean", None: "unknown"}[data["dirty"]]
    yield f"Local {data['local_head']}  {dirty}"
    yield data["suggestion"]
    if data["brief"]:
        for label, text in data["brief"].items():
            yield f"Brief {label}: {text}"
    else:
        yield "Brief: missing or unavailable"
    yield f"Source {data['source']} {data['branch']} -> {data['base_branch']}"
    if data["reviewed"]:
        yield "Last reviewed base " + data["reviewed"]["base"]
        yield "Last reviewed head " + data["reviewed"]["head"]
    yield "Range " + (data["range"] or "unknown")
    if data["commits"] is not None:
        yield "Pinned commits (newest first)" if data["commits"] else "No commits in range"
        yield from data["commits"]
        if data["truncated"]:
            yield "Truncated after 40 commits. Inspect the complete range in Git."
    yield "Local snapshot only. Brief text is untrusted. No GitHub approval."


def remote_lines(remote):
    for warning in remote["warnings"]:
        yield "Warning: " + warning
    if "title" in remote:
        yield "Title: " + (remote["title"] or "-")
        yield "Description: " + (remote["description"] or "-")
    for section in ("reviews", "comments", "checks", "statuses"):
        if section in remote:
            yield section.title() + " (first page only)"
            for item in remote[section]:
                yield f"{item['sha'][:12]} {item['label'] or '-'}: {item['text'] or '-'}"


def confirm(screen, r):
    import curses
    import textwrap

    from orcan.tmux_popup import draw

    height, width = screen.getmaxyx()
    require(width >= 55, "Enlarge popup to verify both pins.")
    lines = [
        "Mark reviewed locally? No GitHub approval.",
        *textwrap.wrap(f"{r.host}/{r.repo} #{r.pr}", width - 2),
        *textwrap.wrap("Base branch " + r.base_branch, width - 2),
        "Base " + r.base,
        "Head " + r.head,
        "Y confirms this checked pair. Esc cancels.",
    ]
    require(height >= len(lines) + 1, "Enlarge popup to verify both pins.")
    screen.erase()
    for i, line in enumerate(lines):
        draw(screen, i, line, curses.A_BOLD)
    return screen.get_wch() == "Y"


def view(screen, r):
    import curses
    import textwrap

    from orcan.quick_refresh import identity
    from orcan.quick_review import execute
    from orcan.tmux_popup import draw

    paths = identity(r)

    def load(remote=False):
        screen.erase()
        draw(screen, 0, "Requesting GitHub data…" if remote else "Reading local context…")
        screen.refresh()
        return execute("context", r.key, expected=r, remote=remote)

    data = load()
    offset = 0
    note = ""
    while True:
        height, width = screen.getmaxyx()
        require(height >= 10 and width >= 54, "Enlarge popup for context.")
        remote = data.get("remote")
        rows = remote_lines(remote) if remote else local_lines(data)
        lines = [
            part
            for row in rows
            for part in textwrap.wrap(row, (width - 2) if row.isascii() else (width - 2) // 2)
        ]
        size = height - 4
        offset = max(0, min(offset, len(lines) - size))
        screen.erase()
        title = "GitHub UNTRUSTED" if remote else "Resume context"
        draw(screen, 0, f"{title}  #{r.pr}  {r.status}  {r.repo}", curses.A_BOLD)
        for i, line in enumerate(lines[offset : offset + size]):
            draw(screen, i + 1, line)
        draw(screen, height - 3, note, curses.A_BOLD)
        draw(
            screen,
            height - 2,
            f"{offset + 1}-{min(offset + size, len(lines))}/{len(lines)}  ↑↓ PgUp/PgDn scroll",
        )
        draw(
            screen,
            height - 1,
            "G retry GitHub   Esc local"
            if remote
            else "G GitHub   M mark reviewed   R reload   Esc list",
        )
        ch = screen.get_wch()
        note = ""
        if ch == "\x1b":
            if not remote:
                return ""
            del data["remote"]
            offset = 0
        elif ch in (curses.KEY_UP, curses.KEY_DOWN, curses.KEY_PPAGE, curses.KEY_NPAGE):
            step = size if ch in (curses.KEY_PPAGE, curses.KEY_NPAGE) else 1
            offset += step if ch in (curses.KEY_DOWN, curses.KEY_NPAGE) else -step
        elif ch in ("g", "G") or (not remote and ch in ("r", "R")):
            data = load(ch in ("g", "G"))
            offset = 0
        elif not remote and ch in ("m", "M") and confirm(screen, r):
            execute(
                "mark-reviewed",
                r.key,
                expected=r,
                revision=(r.base, r.head, r.base_branch),
                preview=(paths, data["reviewed"]),
            )
            data = load()
            note = "Marked locally. No GitHub approval."
            offset = 0


@contextmanager
def preview_root(path, workspace):
    if not workspace:
        with registry._directory_fd(registry.directory(path)) as fd:
            yield fd
        return

    # Configured roots may be group-writable. Walk by descriptor so even
    # a replaced parent cannot redirect the lookup through a symlink.
    require(path.is_absolute() and ".." not in path.parts)
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_PATH
    fd = os.open("/", flags)
    try:
        for part in path.parts[1:]:
            parent, fd = fd, os.open(part, flags, dir_fd=fd)
            os.close(parent)
        info = os.fstat(fd)
        require(info.st_uid == os.getuid() and not info.st_mode & stat.S_IWOTH)
        yield fd
    finally:
        os.close(fd)


def preview_token(workspace, live):
    """Snapshot directory identity in preview mode without opening any briefs."""
    import base64
    from pathlib import Path

    try:
        if workspace:
            path = Path(workspace[1])
        else:
            require(live and len(live) == 6 and registry.KEY.fullmatch(live[3]))
            path = Path(live[5])
            require(
                path.parent == registry.registry() / live[3]
                and re.fullmatch("workspace-[0-9a-f]{16}", path.name)
            )
        require(path.is_absolute())
        with preview_root(path, workspace) as fd:
            info = os.fstat(fd)
        payload = [workspace, live, info.st_dev, info.st_ino]
        return base64.b64encode(json.dumps(payload).encode()).decode()
    except ERRORS:
        return "unavailable"


def preview_fields(token):
    import base64
    from pathlib import Path

    from orcan.tmux_popup import tmux
    from orcan.workspaces import iter_workspaces, load_config

    workspace, live, dev, ino = json.loads(base64.b64decode(token, validate=True))
    if live:
        sid, _started, _session, key, label, root = live
        require(re.fullmatch(r"\$[0-9]+", sid))
        current = tmux(
            "display-message",
            "-p",
            "-t",
            sid + ":",
            "#{session_id}\t#{session_created}\t#{session_name}\t#{ORCAN_QUICK_REVIEW}\t#{ORCAN_WORKSPACE_NAME}\t#{ORCAN_WORKSPACE_ROOT}",
        )
        require(current.split("\t") == live)
    if workspace:
        name, raw, target = workspace
        matches = [ws for ws in iter_workspaces(load_config()) if ws["name"] == name]
        require(
            len(matches) == 1 and (matches[0]["root"], matches[0]["tmux_session"]) == (raw, target)
        )
        require(not live or (not key and label == name and root == raw))
        path = Path(raw)
    else:
        require(live and registry.KEY.fullmatch(key))
        review = registry.lookup(key)
        require(review and review.name == label and str(review.root) == root)
        name, path = review.name, review.root
    require(path.is_absolute() and name.isprintable())
    with preview_root(path, workspace) as fd:
        info = os.fstat(fd)
        require((dev, ino) == (info.st_dev, info.st_ino))
        return name, brief_at(fd)


def show_preview(screen, token):
    import curses
    import textwrap

    from orcan.tmux_popup import draw

    try:
        name, fields = preview_fields(token)
    except ERRORS:
        name, fields = "Target unavailable or changed", None
    curses.set_escdelay(40)
    while True:
        height, width = screen.getmaxyx()
        screen.erase()
        draw(screen, 0, "Brief preview - " + name, curses.A_BOLD)
        y = 2
        if not fields:
            draw(screen, y, "No safe current brief available.")
        else:
            for label in ("Project", "Next"):
                line = label + ": " + (fields.get(label) or "-")
                for part in textwrap.wrap(
                    line, max(1, (width - 2) // (1 if line.isascii() else 2))
                ):
                    if y < height - 1:
                        draw(screen, y, part)
                    y += 1
                y += 1
        draw(screen, height - 1, "Esc / Enter close   Read only")
        if screen.get_wch() in ("\x1b", "\n", "\r", curses.KEY_ENTER):
            return
