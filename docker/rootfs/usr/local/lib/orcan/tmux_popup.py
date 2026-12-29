"""Bounded tmux transport and popup primitives shared with Quick Review."""

import curses
import re
import select
import subprocess
import time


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


def client_context(client: int, server: int, run=tmux) -> tuple[str, str, str]:
    lines = run(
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


def draw(screen, y: int, text: str, style: int = 0) -> None:
    height, width = screen.getmaxyx()
    if not 0 <= y < height or width < 2:
        return
    try:
        screen.addnstr(y, 0, text, width - 1, style)
    except curses.error:
        pass  # The client may have resized between getmaxyx and draw.
