"""On-demand review inventory. No background polling or persisted observations."""

import curses
import time
from collections import Counter
from datetime import UTC, datetime

from orcan import quick_git as source
from orcan import quick_registry as registry
from orcan import quick_tmux
from orcan.quick_git import ERRORS, require
from orcan.tmux_popup import draw

MAX_REQUESTS = 5
SECONDS = 6


def main_pr(r, timeout):
    """Use only the base identity. A closed PR can have no surviving head repo."""
    try:
        require(r.host == source.host() and r.base_repo_id > 0)
        data = source.api(
            f"repos/{r.repo}/pulls/{r.pr}",
            "[.number,.html_url,.base.repo.full_name,.base.repo.id,.state,.merged]",
            timeout=timeout,
        )
        require(isinstance(data, list) and len(data) == 6)
        number, url, repo, identifier, state, merged = data
        require(
            type(number) is int
            and str(number) == r.pr
            and url.lower() == f"https://{r.host}/{r.repo}/pull/{r.pr}"
            and repo.lower() == r.repo
            and type(identifier) is int
            and identifier == r.base_repo_id
            and state in ("open", "closed")
            and type(merged) is bool
            and (not merged or state == "closed")
        )
        return "merged" if merged else state
    except ERRORS:
        return "unknown"


def session_state(r, sessions):
    if sessions is None:
        return "unknown"
    key, root = r.key, str(r.root)
    matches = [
        (k, path) for _, name, k, path in sessions if k == key or path == root or name == r.name
    ]
    if not matches:
        return "absent"
    return "live" if matches == [(key, root)] else "unknown"


def inventory(target=None, days=14):
    require(1 <= days <= 36500, "Use --days between 1 and 36500")
    entries = {}
    skipped = 0
    if target is not None:
        r = registry.find(target)
        require(r, "Review unavailable")
        entries[r.key] = r
    elif root := registry.registry():
        with registry._directory_fd(root) as parent:
            for folder in registry.catalog(root):
                try:
                    r = registry._load(parent, folder.name)
                except ERRORS:
                    r = None
                if r:
                    entries[folder.name] = r
                else:
                    skipped += 1
    try:
        sessions = quick_tmux.sessions() if entries else []
    except ERRORS:
        sessions = None
    now = datetime.now(UTC)
    names = Counter(r.name for r in entries.values())
    rows = []
    for key, r in entries.items():
        updated = datetime.fromisoformat(r.updated)
        age = (now - updated).days if updated.tzinfo else -1
        session = session_state(r, sessions)
        rows.append(
            {
                "key": key,
                "name": r.name,
                "duplicate_name": names[r.name] > 1 if target is None else None,
                "host": r.host,
                "repo": r.repo,
                "pr": r.pr,
                "status": r.status,
                "session": session,
                "age_days": age if age >= 0 else None,
                "inactive_hint": age >= days if session == "absent" and age >= 0 else None,
                "main_pr": "unchecked",
                "extra_prs": [f"{p.repo}#{p.pr}" for p in r.attachments() if p.mode == "pr"],
                "private_projects": len(r.private),
                "shared_mounts": len(r.extra),
            }
        )
    rows.sort(key=lambda x: (not x["inactive_hint"], -(x["age_days"] or 0), x["key"]))
    return entries, {
        "items": rows,
        "days": days,
        "skipped_records": skipped,
        "advice": "Age since registry update only. Inspect local commits, files and extra projects before any removal.",
    }


def measure(entries, result, selected=None):
    from orcan.quick_space import space

    disk = space(selected)
    sizes = {row["key"]: row for row in disk["items"]}
    result["space_complete"] = disk["complete"]
    for row in result["items"]:
        key = row["key"]
        size = sizes.get(key)
        try:
            require(size and size["name"] == row["name"] and registry.lookup(key) == entries[key])
            require(size["state"] not in ("unknown", "incomplete"))
        except ERRORS:
            size = {}
            result["space_complete"] = False
        for field in (
            "allocated_bytes",
            "cleanup_estimate_bytes",
            "delete_estimate_bytes",
            "interrupted",
        ):
            row[field] = size.get(field)


def report(target=None, days=14, remote=False, disk=False):
    entries, result = inventory(target, days)
    rows = result["items"]
    selected = rows[0]["key"] if target is not None else None
    if disk:
        measure(entries, result, selected)
    if remote:
        deadline = time.monotonic() + SECONDS
        for row in rows[:MAX_REQUESTS]:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            row["main_pr"] = main_pr(entries[row["key"]], min(remaining, 3))
        result["unchecked"] = sum(row["main_pr"] == "unchecked" for row in rows)
    if selected:
        from orcan import quick_branch as branch
        from orcan.quick_review import verify_tree

        r = entries[selected]
        checks = []
        for project in [r, *r.attachments()]:
            check = {
                "project": r.repo if project is r else project.label,
                "dirty": None,
                "head_differs_from_pin": None,
            }
            checks.append(check)
            if project is r and r.status == "cleaned":
                continue
            try:
                verify_tree(project)
                check["head_differs_from_pin"] = branch.local(project) != project.head
                check["dirty"] = branch.dirty(project)
            except ERRORS:
                pass
        require(registry.lookup(selected) == r, "Review changed. Retry lifecycle.")
        rows[0]["local_work"] = checks
    return result


def mib(value):
    return "?" if value is None else f"{value / 1048576:.2f}"


def label(row):
    age = row["age_days"]
    age = f"{age}d" if age is not None else "?"
    flag = "*" if row["inactive_hint"] else " "
    extras = f" +{len(row['extra_prs'])}PR" if row["extra_prs"] else ""
    used = f"{mib(row['allocated_bytes']):>7} " if "allocated_bytes" in row else ""
    return (
        f"{flag}{age:>6} {row['session']:<7} {row['main_pr']:<9} {row['status']:<9} "
        f"{used}{row['repo']}#{row['pr']}{extras}"
    )


def menu(screen):
    entries, result = inventory()
    query = note = ""
    index = 0
    while True:
        height, width = screen.getmaxyx()
        require(height >= 13 and width >= 55, "Enlarge popup for lifecycle")
        size = height - 9
        rows = [
            r
            for r in result["items"]
            if query.lower() in " ".join((label(r), r["name"], r["host"], *r["extra_prs"])).lower()
        ]
        index = min(index, max(0, len(rows) - 1))
        first = index // size * size
        screen.erase()
        draw(screen, 0, "Lifecycle   * 14d+ since record update, no tmux session", curses.A_BOLD)
        draw(screen, 1, "Filter: " + query[-(width - 10) :])
        used = "    MiB " if "space_complete" in result else ""
        draw(screen, 2, f"    Age Tmux    Main PR   Record    {used}Project")
        for i, row in enumerate(rows[first : first + size], first):
            draw(screen, 3 + i - first, label(row), curses.A_REVERSE if i == index else 0)
        if rows:
            row = rows[index]
            r = entries[row["key"]]
            identity = "Duplicate name" if row["duplicate_name"] else r.host
            draw(screen, height - 6, f"{row['key'][:10]}  {identity}  {r.name}")
            draw(
                screen,
                height - 5,
                f"Extra PRs {len(row['extra_prs'])}  private {len(r.private)}  shared {len(r.extra)}  Inspect before removal",
            )
            if "allocated_bytes" in row:
                draw(
                    screen,
                    height - 4,
                    f"MiB  Used {mib(row['allocated_bytes'])}  "
                    f"Cleanup ~{mib(row['cleanup_estimate_bytes'])}  Delete ~{mib(row['delete_estimate_bytes'])}",
                )
        else:
            draw(screen, 3, "No matching reviews")
        draw(
            screen,
            height - 3,
            note
            or f"{index + 1 if rows else 0}/{len(rows)}   Skipped {result['skipped_records']}   Age and PR state never authorize removal.",
        )
        draw(screen, height - 2, "Ctrl+P GitHub selected   Ctrl+D sizes   Ctrl+R reload")
        draw(screen, height - 1, "↑↓ PgUp/Dn   Enter actions   Ctrl+U clear   Esc back")
        ch = screen.get_wch()
        note = ""
        if ch == "\x1b":
            return
        if ch in (curses.KEY_DOWN, curses.KEY_UP, curses.KEY_NPAGE, curses.KEY_PPAGE):
            step = size if ch in (curses.KEY_NPAGE, curses.KEY_PPAGE) else 1
            index = max(0, index + (step if ch in (curses.KEY_DOWN, curses.KEY_NPAGE) else -step))
        elif ch == "\x10" and rows:
            require(registry.lookup(r.key) == r, "Review changed. Reload lifecycle.")
            draw(screen, height - 3, "Checking main PR…".ljust(width - 1))
            screen.refresh()
            state = main_pr(r, 3)
            require(registry.lookup(r.key) == r, "Review changed. Reload lifecycle.")
            row["main_pr"] = state
            note = f"Main PR: {row['main_pr']}. Extra PRs unchecked."
        elif ch == "\x04":
            draw(screen, height - 3, "Measuring review directories…".ljust(width - 1))
            screen.refresh()
            measure(entries, result)
            if not result["space_complete"]:
                note = "Incomplete scan. Use I in actions for one review."
        elif ch == "\x12" or (rows and ch in ("\n", "\r", curses.KEY_ENTER, "\x07")):
            if ch != "\x12":
                note = quick_tmux.manage(screen, r.key, expected=r)
            entries, result = inventory()
        elif ch in ("\b", "\x7f", curses.KEY_BACKSPACE, "\x15"):
            query = "" if ch == "\x15" else query[:-1]
            index = 0
        elif isinstance(ch, str) and ch.isprintable() and len(query) < 256:
            query += ch
            index = 0
