"""Attention popup and live targets. Never pass display text back to tmux."""

from __future__ import annotations

import curses
import re
import select
import subprocess
import time
from collections.abc import Mapping

from orcan import agent_signals
from orcan.attention import Item, clean, snapshot, timestamp

TARGET = re.compile(r"\$[0-9]+:@[0-9]+\.%[0-9]+")
IDENTITY = "#{session_id}:#{window_id}.#{pane_id}"
# Escape record separators in tmux, before splitting the machine-readable fields.
PANE_FORMAT = (
    IDENTITY + "\t#{pid}\t#{pane_pid}\t#{s/[\r\n\t]/?/:@orcan_attention}"
    "\t#{pane_dead}\t#{window_active}\t#{window_stack_index}"
    "\t#{s/[\r\n\t]/?/:ORCAN_WORKSPACE_NAME}\t#{s/[\r\n\t]/?/:ORCAN_WORKSPACE_ROOT}"
    "\t#{s/[\r\n\t]/?/:session_name}"
    "\t#{window_index}.#{pane_index} #{s/[\r\n\t]/?/:window_name}"
)
TMUX_ERRORS = (OSError, subprocess.SubprocessError)


def tmux(*args: str, timeout: float = 2) -> str:
    # list-panes can include arbitrarily long names. Bound the pipe itself.
    limit = 1024 * 1024
    output = bytearray()
    deadline = time.monotonic() + timeout
    with subprocess.Popen(
        ["tmux", "-N", *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as process:
        assert process.stdout is not None
        try:
            while len(output) <= limit:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([process.stdout], [], [], remaining)[0]:
                    raise TimeoutError
                block = process.stdout.read1(65536)
                if not block:
                    if process.wait(timeout=max(0, deadline - time.monotonic())):
                        raise OSError("tmux command failed")
                    return output.decode(errors="replace").removesuffix("\n")
                output.extend(block)
            raise OSError("tmux response too large")
        finally:
            if process.poll() is None:
                process.kill()


def live_panes(
    sessions: Mapping[tuple[str, str], str], warnings: set[str], *, signals_only: bool = False
) -> list[Item]:
    # Only the shared status refresh can omit ordinary panes before formatting.
    filters = ("-f", "#{@orcan_attention}") if signals_only else ()
    try:
        lines = tmux("list-panes", "-a", *filters, "-F", PANE_FORMAT).split("\n")
    except TMUX_ERRORS:
        warnings.add("Live tmux panes unavailable")
        return []
    if len(lines) > 512:
        warnings.add("Pane limit reached")
    panes = []
    for line in lines[:512]:
        fields = line.split("\t")
        if len(fields) != 11:
            continue
        target, server, owner, raw, dead, active, stack, name, root, session, window = fields
        if not TARGET.fullmatch(target) or dead != "0":
            continue
        signal = agent_signals.current(raw, server, target.split(".")[1], owner)
        workspace = sessions.get((name, root), f"[{clean(session)}]")
        rank = int(stack) if re.fullmatch(r"[0-9]{1,9}", stack) else 0
        # In tmux an unvisited window also has stack index zero.
        visit = 0 if active == "1" else rank or None
        label = "current" if visit == 0 else f"recent {visit}" if visit else "live"
        panes.append(
            Item(
                workspace,
                "tmux",
                label,
                clean(window),
                reference=target,
                target=target,
                visit_rank=visit,
                agent=signal.agent if signal else "",
                agent_state=signal.state if signal else "",
                signal_at=timestamp(signal.at) if signal else "",
                launch=signal.run if signal else "",
            )
        )
    return sorted(panes, key=lambda p: (p.workspace, p.visit_rank is None, p.visit_rank))


# Ordered by the marker priority for split windows.
MARKERS = ("permission_requested", "turn_error", "interrupted", "turn_ended", "working")
COUNTERS = ("working", "permission_requested", "turn_ended")


def summarize(panes: list[Item]) -> tuple[dict[str, int], dict[str, str]]:
    counts = dict.fromkeys(COUNTERS, 0)
    windows = {}
    seen = set()
    for item in panes:
        state = item.agent_state
        if state not in MARKERS or item.launch in seen:
            continue
        seen.add(item.launch)  # A linked window can appear in several sessions.
        if state in counts:
            counts[state] += 1
        window = item.target.split(":")[1].split(".")[0]
        windows.setdefault(window, set()).add(state)
    return counts, {
        window: next(state for state in MARKERS if state in states)
        for window, states in windows.items()
    }


def refresh_status() -> int:
    """One bounded read and one batch write, shared by every attached client."""
    warnings = set()
    counts, markers = summarize(live_panes({}, warnings, signals_only=True))
    now = int(time.time())
    values = {"due": str(now + 4), "valid": str(now + 15)}
    for state, count in counts.items():
        values[state] = "?" if warnings else str(count)
    # Store only validated window IDs, never titles or other display text.
    for state in MARKERS:
        values["tabs_" + state] = (
            "|" + "|".join(window for window, marker in markers.items() if marker == state) + "|"
        )
    args = []
    for key, value in values.items():
        args.extend(("set-option", "-g", "@orcan_" + key, value, ";"))
    try:
        tmux(*args[:-1])
    except TMUX_ERRORS:
        return 1
    return 0


def client_context(client: int, server: int) -> tuple[str, str, str]:
    lines = tmux(
        "list-clients", "-F", "#{pid} #{client_pid} #{client_name} #{session_id} #{pane_id}"
    )
    matches = [
        line.split() for line in lines.splitlines() if line.startswith(f"{server} {client} ")
    ]
    if len(matches) != 1 or len(matches[0]) != 5:
        raise OSError("Client unavailable")
    _, _, name, session, pane = matches[0]
    if not (
        re.fullmatch(r"/dev/pts/[0-9]+", name)
        and re.fullmatch(r"\$[0-9]+", session)
        and re.fullmatch(r"%[0-9]+", pane)
    ):
        raise OSError("Invalid client")
    return name, session, pane


def linked_targets(panes: list[Item], session: str) -> dict[int, Item]:
    """Stay in this client's session when a window has several links."""
    targets = {}
    for item in panes:
        pane = int(item.target.split("%")[1])
        if pane not in targets or item.target.startswith(session + ":"):
            targets[pane] = item
    return targets


def next_alert(client: int, server: int) -> int:
    try:
        name, session, current = client_context(client, server)
        warnings = set()
        alerts = [
            item for item in live_panes({}, warnings) if item.agent_state in agent_signals.ALERTS
        ]
        targets = linked_targets(alerts, session)
        here = int(current[1:])
        other = targets.keys() - {here}
        if warnings:
            message = "Agent list unavailable or incomplete."
        elif other:
            item = targets[min(other, key=lambda pid: (pid < here, pid))]
            if switch(client, server, item.target, item.launch, item.agent_state):
                return 0
            message = "Agent changed. Try again."
        else:
            message = "Already at the only alert." if targets else "No recent agent alerts."
        tmux("display-message", "-c", name, message)
        return 0
    except TMUX_ERRORS:
        return 1


def switch(
    client_pid: int, server_pid: int, target: str, launch: str = "", state: str = ""
) -> bool:
    if not TARGET.fullmatch(target):
        return False
    try:
        name, _, _ = client_context(client_pid, server_pid)
        actual = tmux("display-message", "-p", "-t", target, "#{pid} " + IDENTITY + " #{pane_dead}")
        if actual != f"{server_pid} {target} 0":
            return False
        if launch:
            value = tmux("display-message", "-p", "-t", target, "#{pane_pid} #{@orcan_attention}")
            owner, _, raw = value.partition(" ")
            signal = agent_signals.current(raw, str(server_pid), target.split(".")[1], owner)
            if not signal or signal.run != launch or (state and signal.state != state):
                return False
        tmux("switch-client", "-c", name, "-t", target)
        return True
    except TMUX_ERRORS:
        return False


def draw(screen, y: int, text: str, style: int = 0) -> None:
    height, width = screen.getmaxyx()
    if not 0 <= y < height or width < 2:
        return
    try:
        screen.addnstr(y, 0, text, width - 1, style)
    except curses.error:
        pass  # The client may have resized between getmaxyx and draw.


def resources_view(screen) -> None:
    from orcan import attention_resources

    offset = 0
    rows = []
    while True:
        if not rows:
            screen.erase()
            draw(screen, 0, "Sampling resources…")
            screen.refresh()
            rows = attention_resources.lines(attention_resources.sample())
        height, _ = screen.getmaxyx()
        page = max(1, height - 2)
        offset = min(max(offset, 0), max(0, len(rows) - page))
        screen.erase()
        draw(screen, 0, "Resources   ↑↓ scroll   Ctrl+R resample   Esc back", curses.A_BOLD)
        for index, row in enumerate(rows[offset : offset + page], 1):
            draw(screen, index, row)
        screen.refresh()
        key = screen.get_wch()
        if key in ("\x1b", "\x07"):
            return
        if key == "\x12":
            rows = []
        if key in (curses.KEY_UP, curses.KEY_DOWN):
            offset += 1 if key == curses.KEY_DOWN else -1


def usage_view(screen) -> None:
    from orcan import attention_usage as usage

    try:
        local = usage.timezone()
    except ValueError:
        local = usage.timezone("UTC")
    zones = (local, usage.timezone("UTC"))
    period = group = zone = offset = 0
    rows = []
    while True:
        if not rows:
            screen.erase()
            draw(screen, 0, "Reading Diagnostics…")
            screen.refresh()
            rows = list(
                usage.lines(usage.snapshot(usage.PERIODS[period], usage.GROUPS[group], zones[zone]))
            )
        height, width = screen.getmaxyx()
        page = max(1, height - 2)
        step = max(1, width - 2)
        wrapped = [row[i : i + step] for row in rows for i in range(0, len(row), step)]
        offset = min(max(offset, 0), max(0, len(wrapped) - page))
        screen.erase()
        draw(
            screen,
            0,
            "P period  G group  Z local/UTC  ↑↓ scroll  Ctrl+R reload  Esc back",
            curses.A_BOLD,
        )
        for index, row in enumerate(wrapped[offset : offset + page], 1):
            draw(screen, index, row)
        screen.refresh()
        key = screen.get_wch()
        if key in ("\x1b", "\x14"):
            return
        if key in (curses.KEY_UP, curses.KEY_DOWN, curses.KEY_PPAGE, curses.KEY_NPAGE):
            offset += {
                curses.KEY_UP: -1,
                curses.KEY_DOWN: 1,
                curses.KEY_PPAGE: -page,
                curses.KEY_NPAGE: page,
            }[key]
        if isinstance(key, str) and key.lower() in ("p", "g", "z", "\x12"):
            key = key.lower()
            period = (period + (key == "p")) % len(usage.PERIODS)
            group = (group + (key == "g")) % len(usage.GROUPS)
            zone = (zone + (key == "z")) % len(zones)
            offset, rows = 0, []


def picker(screen, client: int, server: int, state: str = "") -> None:
    curses.set_escdelay(40)
    screen.keypad(True)
    session = client_context(client, server)[1] if state else ""
    panes_only = bool(state)
    data = snapshot(panes_only=panes_only)
    view, index, query, notice = 3 if state else 0, 0, "", ""
    workspace = None
    history_loaded = False
    detail = 0
    while True:
        height, width = screen.getmaxyx()
        page = max(1, height - 7)
        if (view == 1 and not history_loaded) or (view == 0 and panes_only):
            history_loaded = view == 1
            panes_only = False
            data = snapshot(history=history_loaded)
        rows = data.rows(history=view != 0)
        if view == 2:
            rows = [
                row
                for row in rows
                if row.target and (workspace is None or row.workspace in workspace)
            ]
        if view == 3:
            rows = [row for row in rows if row.agent]
            if state:
                matches = [row for row in rows if row.agent_state == state]
                rows = list(linked_targets(matches, session).values())
        if query:
            rows = [row for row in rows if row.matches(query)]
        index = max(0, min(index, len(rows) - 1))
        offset = index // page * page
        screen.erase()

        tabs = ("Attention", "History", "Panes", "Agents")
        heading = "   ".join(f"[{tab}]" if i == view else tab for i, tab in enumerate(tabs))
        draw(screen, 0, f"{heading}    {index + 1 if rows else 0}/{len(rows)}   UTC", curses.A_BOLD)
        label = ", ".join(sorted(workspace)) if workspace else "all"
        prompt = f"Filter {state or label} > {query}"
        draw(screen, 1, prompt)
        if not rows:
            message = (
                "No tracked launches." if view == 3 and not query and not state else "No matches."
            )
            draw(screen, 3, message + " Tab changes view. Ctrl+U clears the filter.")
        for i, item in enumerate(rows[offset : offset + page], offset):
            draw(screen, 3 + i - offset, item.line(), curses.A_REVERSE if i == index else 0)
        if rows:
            item = rows[index]
            lines = [f"{item.source} {item.reference}  {item.title}", *item.git_lines(compact=True)]
            hint = f"←→ {detail % len(lines) + 1}/{len(lines)} " if item.git else ""
            draw(screen, height - 4, hint + lines[detail % len(lines)], curses.A_BOLD)
        draw(screen, height - 3, notice or " · ".join(sorted(data.warnings)))
        draw(screen, height - 2, "Type to filter   Tab view   ↑↓ move   Enter choose   Esc close")
        draw(
            screen,
            height - 1,
            "Ctrl+A agents  Ctrl+G resources  Ctrl+T usage  ^U clear  ^R reload",
        )
        screen.move(1 if height > 1 else 0, min(width - 1, len(prompt)))
        screen.refresh()
        key = screen.get_wch()
        notice = ""
        if key == "\x14":
            usage_view(screen)
            continue
        if key == "\x07":
            resources_view(screen)
            continue
        if key in (curses.KEY_LEFT, curses.KEY_RIGHT) and rows and rows[index].git:
            detail += 1 if key == curses.KEY_RIGHT else -1
            continue
        detail = 0
        if key == "\x1b":
            return
        if key in ("\t", "\x01", "\x15"):
            state = ""
        if key == "\t":
            view, workspace, index, query = (view + 1) % len(tabs), None, 0, ""
        elif key == "\x01":
            view, workspace, index, query = 3, None, 0, ""
        elif key == "\x12":
            session = client_context(client, server)[1] if state else ""
            history_loaded = view == 1
            panes_only = view in (2, 3)
            data, index = snapshot(history=history_loaded, panes_only=panes_only), 0
        elif key == "\x15":
            query, workspace, index = "", None, 0
        elif key in ("\r", "\n", curses.KEY_ENTER) and rows:
            selected = rows[index]
            if selected.target:
                if switch(client, server, selected.target, selected.launch, state):
                    return
                notice = "Target unavailable. Ctrl+R refreshes the list."
            elif any(row.target and row.workspace in selected.workspaces for row in data.items):
                view, workspace, index, query = 2, selected.workspaces, 0, ""
            else:
                notice = "No live pane for this workspace."
        elif key in (curses.KEY_UP, curses.KEY_DOWN, curses.KEY_PPAGE, curses.KEY_NPAGE):
            index += {
                curses.KEY_UP: -1,
                curses.KEY_DOWN: 1,
                curses.KEY_PPAGE: -page,
                curses.KEY_NPAGE: page,
            }[key]
        elif key in (curses.KEY_BACKSPACE, "\x7f", "\b"):
            query, index = query[:-1], 0
        elif isinstance(key, str) and key.isprintable() and len(query) < 80:
            query, index = query + key, 0


def popup(client: int, server: int, state: str = "") -> int:
    try:
        curses.wrapper(picker, client, server, state)
    except (KeyboardInterrupt, curses.error, *TMUX_ERRORS):
        return 1
    return 0
