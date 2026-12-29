"""Quick Review picker and exact-client navigation."""

import curses
import os
import re

from orcan import quick_git as source
from orcan import tmux_layout
from orcan.quick_git import ERRORS, require
from orcan.tmux_popup import client_context, draw, tmux


def execute(*args, **kwargs):
    from orcan.quick_review import execute as run

    return run(*args, **kwargs)


def sessions():
    lines = tmux(
        "list-sessions",
        "-F",
        "#{session_id}\t#{s/[\r\n\t]/?/:session_name}\t#{s/[\r\n\t]/?/:ORCAN_QUICK_REVIEW}"
        "\t#{s/[\r\n\t]/?/:ORCAN_WORKSPACE_ROOT}",
    ).split("\n")
    rows = [line.split("\t") for line in lines]
    require(all(len(row) == 4 and re.fullmatch(r"\$[0-9]+", row[0]) for row in rows))
    return rows


def session(r):
    matches = []
    for sid, name, key, root in sessions():
        if key == r.key or root == str(r.root):
            require(key == r.key and root == str(r.root), "Session ownership conflict")
            matches.append(sid)
    require(len(matches) <= 1, "Ambiguous review session")
    return matches[0] if matches else None


def literal(value):
    value = value.replace("#", "##")
    return value[:-1] + r"\;" if value.endswith(";") else value


def enter(r, config, client):
    sid = session(r)
    if not sid:
        titles = tmux_layout.window_names(tmux_layout.resolve(config.get("tmux")))
        titles = [literal(s) for s in tmux_layout.validate_names(titles)]
        root = str(r.root)
        env = {
            "ORCAN_QUICK_REVIEW": r.key,
            "ORCAN_WORKSPACE_ROOT": root,
            "ORCAN_WORKSPACE_NAME": r.name,
            "ORCAN_PROJECT_NAME": r.name,
            "ORCAN_PROJECT_PATH": root,
            "HISTFILE": root + "/.history",
        }
        flags = [v for k, value in env.items() for v in ("-e", k + "=" + value)]
        sid = tmux(
            "new-session",
            "-d",
            "-P",
            "-F",
            "#{session_id}",
            "-s",
            r.name,
            "-c",
            literal(root),
            *flags,
            "-n",
            titles[0],
        )
        require(re.fullmatch(r"\$[0-9]+", sid))
        for title in titles[1:]:
            tmux("new-window", "-d", "-t", sid + ":", "-n", title, "-c", literal(root))
    require(sid == session(r), "Session changed")
    if client:
        pid, server, original = client
        require(client_context(pid, server) == original, "Client changed during review setup")
        tmux("switch-client", "-c", original[0], "-t", sid)


def rows(tab):
    if tab == 0:
        return [(name, name) for name in source.projects()]
    if tab == 3:
        return [(f"{repo} #{pr}", (repo, pr)) for repo, pr in source.inbox()]
    from orcan import quick_registry as registry

    return [
        (f"{r.name} {r.status} {r.changed} {r.head[:10]} {r.host}/{r.repo}", r.key)
        for r in registry.records()
        if tab == 2 or r.status == "active"
    ]


def choose(screen, title, rows, *, search=False, details=None):
    query = ""
    index = 0
    while True:
        height, width = screen.getmaxyx()
        require(height >= 12 and width >= 54, "Enlarge popup for project selection")
        visible = [row for row in rows if query.casefold() in row[0].casefold()]
        index = min(index, max(0, len(visible) - 1))
        size = height - 7
        first = index // size * size
        screen.erase()
        draw(screen, 0, title, curses.A_BOLD)
        draw(
            screen,
            1,
            ("Filter: " + query[-(width - 10) :]) if search else "↑↓ select   Esc cancels",
        )
        for i, (label, _) in enumerate(visible[first : first + size], first):
            draw(screen, 3 + i - first, label, curses.A_REVERSE if index == i else 0)
        if not visible:
            draw(screen, 3, "No matching projects")
        elif details:
            for i, line in enumerate(details(visible[index][1])):
                draw(screen, height - 4 + i, line)
        draw(
            screen,
            height - 1,
            f"{index + 1 if visible else 0}/{len(visible)}  ↑↓ move   Enter select   Esc back",
        )
        ch = screen.get_wch()
        if ch == "\x1b":
            return None
        if ch in ("\r", "\n", curses.KEY_ENTER) and visible:
            return visible[index][1]
        if ch in (curses.KEY_DOWN, curses.KEY_UP, curses.KEY_NPAGE, curses.KEY_PPAGE):
            step = size if ch in (curses.KEY_NPAGE, curses.KEY_PPAGE) else 1
            index = max(0, index + (step if ch in (curses.KEY_DOWN, curses.KEY_NPAGE) else -step))
        elif search:
            if ch in ("\x7f", "\b", curses.KEY_BACKSPACE):
                query = query[:-1]
            elif ch == "\x15":
                query = ""
            elif isinstance(ch, str) and ch.isprintable() and len(query) < 512:
                query += ch
            index = 0


def add_project(screen, r):
    project = choose(
        screen, "Add sandbox project", rows(0), search=True, details=lambda path: [path]
    )
    if not project:
        return ""
    modes = [
        ("New worktree   private branch at local HEAD", "worktree"),
        ("Another PR     private source branch", "pr"),
        ("Mount as-is    SHARED original", "mount"),
    ]
    notices = {
        "mount": "Edits change the original for all users.",
        "worktree": "Committed files only. No upstream.",
        "pr": "Enter a PR number or matching URL next.",
    }
    mode = choose(screen, "Add " + project, modes, details=lambda value: [notices[value]])
    if not mode:
        return ""
    pr = ""
    if mode == "pr":
        while True:
            screen.erase()
            draw(screen, 0, "Another PR in " + project, curses.A_BOLD)
            draw(screen, 2, "PR number or URL: " + pr[-max(1, screen.getmaxyx()[1] - 20) :])
            draw(screen, 4, "Enter add   Esc cancel")
            ch = screen.get_wch()
            if ch == "\x1b":
                return ""
            if ch in ("\r", "\n", curses.KEY_ENTER) and pr.strip():
                break
            if ch in ("\x7f", "\b", curses.KEY_BACKSPACE):
                pr = pr[:-1]
            elif isinstance(ch, str) and ch.isprintable() and len(pr) < 512:
                pr += ch
    draw(screen, 7, "Preparing project…")
    screen.refresh()
    result = execute("add", r.key, project, expected=r, mode=mode, pr=pr.strip())
    return f"Added {result['added']}  " + ("SHARED" if mode == "mount" else "private")


def show_projects(screen, r):
    from orcan import quick_projects as projects

    labels = {
        "primary": "Main PR",
        "pr": "Another PR",
        "worktree": "New worktree",
        "mount": "SHARED mount",
    }
    items = []
    for p in projects.describe(r):
        pr = " #" + p["pr"] if p.get("pr") else ""
        items.append((f"{p['name']}  {labels[p['mode']]}{pr}  {p['branch'] or '?'}", p))
    choose(
        screen,
        "Review projects",
        items,
        search=True,
        details=lambda p: [
            p.get("project", p["name"]),
            p.get("head_repo") or labels[p["mode"]],
            "Branch " + (p["branch"] or "unknown"),
        ],
    )
    return ""


def manage(screen, key, *, expected=None):
    from orcan import quick_branch as branch
    from orcan import quick_registry as registry

    r = registry.lookup(key)
    require(r, "Review unavailable")
    require(expected is None or expected == r, "Review changed. Reload the list.")
    screen.erase()
    draw(screen, 0, r.name + "  " + r.status, curses.A_BOLD)
    draw(screen, 1, f"{r.host}/{r.repo} #{r.pr}")
    draw(screen, 2, "Base " + r.base)
    draw(screen, 3, "PR head " + r.head)
    draw(screen, 4, "Prev " + r.previous)
    if r.changed == "updated":
        draw(screen, 5, f"Remote base {r.latest_base[:12]}  head {r.latest_head[:12]}")
    draw(screen, 6, "C check   D compare   R refresh   + add project")
    draw(screen, 7, "S suspend   A archive   X clean archived tree   Esc back")
    draw(screen, 8, "P projects   I disk space   Z permanent Delete (all generations)")
    draw(screen, 9, "V resume context / incremental review   Ctrl+Space L last session")
    if r.private or r.extra:
        draw(
            screen,
            16,
            f"P: inspect {len(r.private)} private and {len(r.extra)} shared extras before removal.",
        )
    if r.checked_base_branch and r.checked_base_branch != r.base_branch:
        draw(screen, 15, "New base (Refresh accepts): " + r.checked_base_branch, curses.A_BOLD)
    state = branch.status(r)
    dirt = {None: "unknown", True: "dirty", False: "clean"}[state["dirty"]]
    draw(screen, 10, "Source " + (r.head_repo or "legacy detached"))
    draw(screen, 11, "Branch " + (state["branch"] or "unverified"))
    draw(screen, 12, f"Local HEAD {state['local_head'] or '?'}  {dirt}")
    remote = (state["remote_head"] or "?")[:12]
    depth = "shallow" if state["shallow"] else ""
    draw(screen, 13, f"Remote {remote}  {state['remote_state']}  {state['relation']}  {depth}")
    if os.path.lexists(r.folder / "adding.json"):
        draw(screen, 14, "Interrupted Add. Retry + with the same project and mode.", curses.A_BOLD)
    elif os.path.lexists(r.folder / "refresh.json"):
        draw(
            screen,
            14,
            "Interrupted Refresh. R retries. Inspect orcan-quick-review space.",
            curses.A_BOLD,
        )
    else:
        draw(screen, 14, "C verifies remote. R fast-forwards this checkout in place.")
    action = {
        "v": "context",
        "i": "space",
        "c": "check",
        "d": "compare",
        "s": "suspend",
        "a": "archive",
        "r": "refresh",
        "x": "cleanup",
        "z": "delete",
        "+": "add",
        "p": "projects",
    }.get(str(screen.get_wch()).lower())
    if not action:
        return ""
    if action == "context":
        from orcan.quick_context import view

        return view(screen, r)
    if action == "space":
        from orcan.quick_space import space

        screen.erase()
        draw(screen, 0, "Measuring this review only…")
        screen.refresh()
        report = space(r.key)
        require(
            report["items"] and registry.lookup(r.key) == r, "Review changed. Open the list again."
        )
        row = report["items"][0]
        screen.erase()
        draw(screen, 0, "Disk space   " + r.name, curses.A_BOLD)
        draw(
            screen,
            2,
            f"Allocated file bytes: {row['allocated_bytes']}"
            + ("" if report["complete"] else " (partial)"),
        )
        draw(
            screen,
            3,
            f"Unreferenced bytes: {row['unreferenced_bytes'] if row['unreferenced_bytes'] is not None else 'unknown'}",
        )
        cleanup = row["cleanup_estimate_bytes"]
        draw(screen, 5, f"Cleanup estimate: {cleanup if cleanup is not None else 'unknown'} bytes")
        estimate = row["delete_estimate_bytes"]
        draw(
            screen,
            4,
            f"Whole Delete estimate: {estimate if estimate is not None else 'unknown'} bytes",
        )
        draw(
            screen,
            6,
            "Pending: "
            + (", ".join(row["interrupted"]) or ("none" if report["complete"] else "unknown")),
        )
        draw(screen, 8, "Older checkouts may hold work. Inspect orcan-quick-review space.")
        draw(screen, 10, "Press any key to return to the list.")
        screen.get_wch()
        return ""
    if action == "add":
        return add_project(screen, r)
    if action == "projects":
        return show_projects(screen, r)
    value = ""
    confirm = action in ("refresh", "cleanup", "archive")
    if action == "refresh" and r.checked_base_branch and r.checked_base_branch != r.base_branch:
        screen.erase()
        width = screen.getmaxyx()[1] - 1
        require(width >= 55 and screen.getmaxyx()[0] >= 13, "Enlarge popup to verify new base.")
        draw(screen, 0, "Refresh accepts this new base branch:", curses.A_BOLD)
        for i in range(0, len(r.checked_base_branch), width):
            draw(screen, 1 + i // width, r.checked_base_branch[i : i + width])
        draw(screen, 7, "Esc cancels. Review the new diff before publishing.")
    if action in ("archive", "cleanup"):
        screen.erase()
        height, width = screen.getmaxyx()
        require(width >= 60 and height >= 12, "Enlarge popup to preview scope")
        title = action.upper() + "  " + r.name
        draw(screen, 0, title[: width - 1], curses.A_BOLD)
        draw(screen, 1, title[width - 1 :], curses.A_BOLD)
        draw(screen, 2, f"{r.host}/{r.repo} #{r.pr}")
        draw(screen, 3, "Head " + r.head)
        draw(
            screen,
            4,
            "Remove only this clean archived checkout."
            if action == "cleanup"
            else "Move to History. All files and checkouts stay.",
        )
        draw(screen, 5, "Keep Git pins, previous generations, workspace and caches.")
        draw(screen, 6, "No sessions or processes will be stopped.")
        draw(screen, 7, "Esc cancels. Shared projects are untouched.")
    if action == "delete":
        from orcan.quick_delete import WARNING

        preview = execute("delete", key, expected=r)
        phrase = "DELETE " + r.name
        height, width = screen.getmaxyx()
        require(width >= 60 and height >= 13, "Enlarge popup to preview permanent deletion")
        screen.erase()
        draw(screen, 0, "PERMANENT DELETE   Esc cancels", curses.A_BOLD)
        for i, line in enumerate(WARNING, 1):
            draw(screen, i, line)
        draw(screen, 5, "Type this exact phrase to force deletion:")
        draw(screen, 6, phrase[: width - 1], curses.A_BOLD)
        draw(screen, 7, phrase[width - 1 :], curses.A_BOLD)
    if confirm or action == "delete":
        prompt = "> " if action == "delete" else f"Type {action} to confirm: "
        while True:
            width = screen.getmaxyx()[1]
            draw(screen, 9, (prompt + value)[-max(1, width - 1) :].ljust(width - 1))
            ch = screen.get_wch()
            if ch == "\x1b":
                return ""
            if ch in ("\r", "\n", curses.KEY_ENTER):
                break
            if ch in ("\x7f", "\b", curses.KEY_BACKSPACE):
                value = value[:-1]
            elif isinstance(ch, str) and ch.isprintable() and len(value) < 512:
                value += ch
        if action == "delete":
            if value != phrase:
                return "Cancelled"
            value = preview["confirmation"]
        if confirm and value != action:
            return "Cancelled"
    draw(screen, 11, "Working…")
    screen.refresh()
    result = execute(action, key, value, confirm, expected=r)
    if action == "delete":
        return "Deleted " + result["deleted"]
    if result.get("notice"):
        return result["notice"]
    if result.get("remote_state") == "rewritten":
        return "Remote history changed. Inspect commits before publishing."
    if action == "check" and result["checked_base_branch"] != r.base_branch:
        return "Base changed. Inspect Ctrl+G before confirming Refresh."
    if action in ("check", "refresh"):
        return f"{action}  PR {result['changed']}  local {result['relation']}  {result['remote_state']}"
    if action == "compare":
        return f"Commits +{result['added_commits']} -{result['removed_commits']} since {r.previous[:12]}"
    return f"{action}  {result['status']}  {result['changed']}  {result['head'][:12]}"


def picker(screen, pid, server):
    original = client_context(pid, server)
    client = (pid, server, original)
    tab = index = 0
    data = None
    query = note = ""
    selected = None
    modes = ("New", "Active", "History", "Inbox")
    curses.set_escdelay(40)
    while True:
        try:
            if data is None:
                draw(screen, 2, "Loading " + modes[tab] + "…")
                screen.refresh()
                data = (
                    rows(tab) if tab != 3 else [("Enter to load review requests from GitHub", None)]
                )
            filtered = [pair for pair in data if query.lower() in pair[0].lower()]
            index = min(index, max(0, len(filtered) - 1))
            screen.erase()
            draw(
                screen,
                0,
                "Quick Review   "
                + "  ".join(f"[{title}]" if i == tab else title for i, title in enumerate(modes)),
                curses.A_BOLD,
            )
            prompt = (
                f"{selected}  PR number or URL: "
                if selected
                else ("Project or PR URL: " if tab == 0 else "Filter: ")
            )
            draw(screen, 1, prompt + query[-max(1, screen.getmaxyx()[1] - len(prompt) - 2) :])
            size = max(1, screen.getmaxyx()[0] - 5)
            start = max(0, index - size + 1)
            if not selected:
                for i, (label, _) in enumerate(filtered[start : start + size], start):
                    draw(screen, 3 + i - start, label, curses.A_REVERSE if i == index else 0)
                if not filtered:
                    draw(screen, 3, "No matches")
            draw(
                screen,
                size + 3,
                note
                or (
                    ""
                    if selected
                    else "Ctrl+L lifecycle   Ctrl+G then V: context before resume"
                    if tab in (1, 2)
                    else "Ctrl+L lifecycle"
                ),
                curses.A_BOLD,
            )
            draw(
                screen,
                size + 4,
                "Enter open   Esc back"
                if selected
                else "Tab view   ↑↓ select   Enter resume   Ctrl+G actions   Esc close"
                if tab in (1, 2)
                else "Tab view  ↑↓ select  Enter choose  Ctrl+U clear  Esc close  Prefix L back",
            )
            screen.refresh()
            key = screen.get_wch()
            note = ""
            if key == "\x1b":
                if not selected:
                    return
                selected = None
                query = ""
            elif key == "\x0c" and not selected:
                from orcan.quick_lifecycle import menu

                menu(screen)
                data = None
            elif key == "\t" and not selected:
                tab = (tab + 1) % len(modes)
                index = 0
                query = ""
                data = None
            elif key == "\x07" and tab in (1, 2) and filtered:
                note = manage(screen, filtered[index][1])
                data = None
            elif key in (curses.KEY_DOWN, curses.KEY_UP) and not selected:
                index = max(0, index + (1 if key == curses.KEY_DOWN else -1))
            elif key in ("\n", "\r", curses.KEY_ENTER):
                if tab == 0 and not selected and query.strip().lower().startswith("https://"):
                    url = query.strip()
                    execute("open", source.matching_project(url), url, client=client)
                    return
                if not selected and not filtered:
                    continue
                draw(screen, size + 3, "Verifying and opening…")
                screen.refresh()
                if selected:
                    execute("open", selected, query.strip(), client=client)
                elif tab == 0:
                    selected = filtered[index][1]
                    query = ""
                    continue
                elif tab == 3:
                    if filtered[index][1] is None:
                        data = rows(tab)
                        continue
                    repo, pr = filtered[index][1]
                    url = f"https://{source.host()}/{repo}/pull/{pr}"
                    execute("open", source.matching_project(url), url, client=client)
                else:
                    execute("resume", filtered[index][1], client=client)
                return
            elif key in ("\b", "\x7f", curses.KEY_BACKSPACE, "\x15"):
                query = "" if key == "\x15" else query[:-1]
                index = 0
            elif isinstance(key, str) and key.isprintable() and len(query) < 512:
                query += key
                index = 0
        except ERRORS as error:
            from orcan.quick_review import message

            note = message(error)
            if data is None:
                data = []


def popup_args(args):
    if len(args) != 2 or not all(arg.isdecimal() and len(arg) <= 10 for arg in args):
        return 2
    return popup(int(args[0]), int(args[1]))


def popup(pid, server):
    try:
        curses.wrapper(picker, pid, server)
    except (KeyboardInterrupt, curses.error, *ERRORS):
        return 1
    return 0
