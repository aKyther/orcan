"""One volatile, content-free lifecycle record per interactive tmux pane."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import time
import uuid
from dataclasses import asdict, dataclass, replace
from pathlib import Path

OPTION = "@orcan_attention"
PLUGIN = Path(__file__).resolve().parents[4] / "opt/orcan/attention-claude"
CONTEXT = "#{pid} #{pane_id} #{pane_pid} #{pane_dead} #{pane_tty}"
TOKEN = re.compile(r"[A-Za-z0-9_=-]{1,2048}")
FRESH_SECONDS = 15 * 60
END_EVENTS = {"Stop": "turn_ended", "Interrupt": "interrupted", "StopFailure": "turn_error"}
ALERTS = frozenset({"permission_requested", *END_EVENTS.values()})
ACTIVE = {"working", "permission_requested"}


def digest(*values: str) -> str:
    return hashlib.sha256("\0".join(values).encode()).hexdigest()[:24]


@dataclass(frozen=True)
class Process:
    parent: int
    group: int
    foreground: int
    start: int


def process(pid: int) -> Process:
    # Linux stat fields 4, 5, 8 and 22. Never read argv or the environment.
    fields = Path(f"/proc/{pid}/stat").read_bytes().rsplit(b")", 1)[1].split()
    if fields[0] in (b"Z", b"X"):
        raise ValueError("Exited process")
    return Process(*(int(fields[i]) for i in (1, 2, 5, 19)))


def binding(server: int, pane: str, owner: int, pid: int) -> str:
    leader = process(owner)
    client = process(pid)
    if leader.foreground <= 0 or client.group != leader.foreground:
        raise ValueError("Launch is no longer in the foreground")
    return digest(
        os.environ.get("ORCAN_NAMED_INSTANCE", ""),
        f"{server}:{process(server).start}",
        f"{pane}:{owner}:{leader.start}",
        f"{pid}:{client.start}",
    )


def file_id(path: str) -> str:
    info = os.stat(path)
    return f"{info.st_dev}:{info.st_ino}"


def executable(pid: int) -> str:
    return file_id(f"/proc/{pid}/exe")


def launch_images(agent: str, program: str) -> tuple[str, str]:
    """Return the initial executable and an optional first-hook interpreter or handoff."""
    path = Path(program).resolve()
    if agent == "codex" and str(path).endswith("/@openai/codex/bin/codex.js"):
        node = shutil.which("node")
        initial = file_id(node) if node else ""
        # Codex npm either spawns the native client or execs it in place.
        root = path.parents[1]
        machine = os.uname().machine
        arch = {"x86_64": "x64", "aarch64": "arm64"}.get(machine)
        if arch:
            package = f"codex-linux-{arch}"
            for base in (root / "node_modules/@openai" / package, root.parent / package, root):
                binary = base / "vendor" / f"{machine}-unknown-linux-musl/bin/codex"
                if binary.is_file():
                    return initial, file_id(binary)
        return initial, ""
    if not path.is_file():
        return "", ""
    with path.open("rb", buffering=0) as stream:
        if stream.read(2) == b"#!":
            parts = stream.readline(254).split()
            if parts and parts[0].startswith(b"/"):
                return "", file_id(os.fsdecode(parts[0]))
            return "", ""
        info = os.fstat(stream.fileno())
        return f"{info.st_dev}:{info.st_ino}", ""


@dataclass(frozen=True)
class Signal:
    agent: str
    run: str
    pid: int
    identity: str
    observed: int
    at: int
    state: str = "unknown"
    expected: str = ""
    alternate: str = ""
    image: str = ""
    session: str = ""
    turn: str = ""
    previous: str = ""
    applied_role: str | None = None

    def encode(self) -> str:
        data = json.dumps(asdict(self), separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(data).decode()

    def transition(self, event: dict, started: int, now: int) -> Signal | None:
        if started <= self.observed or event.get("agent_id"):
            return None
        name = event.get("hook_event_name")
        session_id = event.get("session_id")
        if not isinstance(session_id, str) or not session_id:
            return None
        session = digest(self.run, session_id)
        update = replace(self, observed=started, at=now)
        if name == "SessionStart":
            if self.session or event.get("source") == "compact":
                return None
            return replace(update, session=session)
        if name == "SessionEnd":
            if session != self.session:
                return None
            return replace(update, state="unknown", session="", turn="", previous=self.turn)
        turn_id = event.get("turn_id")
        if self.agent == "codex" and (not isinstance(turn_id, str) or not turn_id):
            return None
        turn = digest(self.run, session, turn_id) if isinstance(turn_id, str) and turn_id else ""
        if name == "UserPromptSubmit":
            if self.session and self.session != session:
                return None
            if turn and turn in {self.previous, self.turn}:
                return None
            return replace(update, state="working", session=session, turn=turn, previous=self.turn)
        if session != self.session or turn != self.turn or self.state not in ACTIVE:
            return None
        if name == "PermissionRequest":
            return replace(update, state="permission_requested")
        if name == "PostToolUse" or (self.agent == "claude" and name == "PostToolUseFailure"):
            return replace(update, state="working")
        if name in END_EVENTS and (name != "StopFailure" or self.agent == "claude"):
            return replace(update, state=END_EVENTS[name])
        return None


def current(raw: str, server: str, pane: str, owner: str, *, display: bool = True) -> Signal | None:
    if not TOKEN.fullmatch(raw):
        return None
    try:
        signal = Signal(**json.loads(base64.b64decode(raw, altchars=b"-_", validate=True)))
        if (
            signal.agent not in ("codex", "claude")
            or signal.state not in ACTIVE | ALERTS | {"unknown"}
            or type(signal.pid) is not int
            or type(signal.at) is not int
            or type(signal.observed) is not int
            or not re.fullmatch(r"[a-f0-9]{32}", signal.run)
            or signal.identity != binding(int(server), pane, int(owner), signal.pid)
        ):
            return None
        image = executable(signal.pid)
        if signal.image:
            if image != signal.image:
                return None
        elif image != signal.expected:
            # npm can exec the packaged binary before any hook (including
            # while the resume picker is open). A script interpreter alone
            # still needs a hook. Neither observation starts a turn.
            npm = signal.agent == "codex" and bool(signal.expected and signal.alternate)
            if image != signal.alternate or (display and not npm):
                return None
        if not display:
            # Pin exactly the image checked above, even if exec races the write.
            return replace(signal, expected="", alternate="", image=image)
        age = time.monotonic_ns() - signal.observed
        if not 0 <= age < FRESH_SECONDS * 1_000_000_000:
            return replace(signal, state="stale")
        return signal
    except (OSError, ValueError, TypeError, IndexError, RecursionError):
        return None


def tmux(*args: str) -> str:
    return subprocess.check_output(
        ["tmux", "-N", *args], stderr=subprocess.DEVNULL, timeout=0.4, text=True
    ).removesuffix("\n")


def pane_context() -> tuple[str, str, str, str, str]:
    pane = os.environ["TMUX_PANE"]
    if not re.fullmatch(r"%[0-9]+", pane):
        raise ValueError("Invalid pane")
    socket, expected, _ = os.environ["TMUX"].rsplit(",", 2)
    info = Path(socket).lstat()
    if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid():
        raise ValueError("Invalid tmux socket")
    result = tmux("display-message", "-p", "-t", pane, CONTEXT + " #{" + OPTION + "}")
    server, actual, owner, dead, tty, raw = result.split(" ", 5)
    if server != expected or actual != pane or dead != "0":
        raise ValueError("Replaced tmux server or pane")
    return server, pane, owner, tty, raw


def register(agent: str, program: str, *, applied_role: str | None = None) -> None:
    server, pane, owner, tty, _ = pane_context()
    if os.ttyname(0) != tty:
        return
    pid = os.getpid()
    identity = binding(int(server), pane, int(owner), pid)
    expected, alternate = launch_images(agent, program)
    signal = Signal(
        agent,
        uuid.uuid4().hex,
        pid,
        identity,
        time.monotonic_ns(),
        int(time.time()),
        expected=expected,
        alternate=alternate,
        applied_role=applied_role,
    )
    # A previous status snapshot must not mark a replacement in this pane.
    tmux(
        "set-option", "-p", "-t", pane, OPTION, signal.encode(), ";",
        "set-option", "-p", "-t", pane, "@orcan_role_run", "-",
    )
    os.environ["ORCAN_ATTENTION_RUN"] = signal.run


def handle(agent: str, raw: bytes, started: int) -> None:
    event = json.loads(raw)
    if not isinstance(event, dict):
        return
    for _ in range(2):
        server, pane, owner, _, before = pane_context()
        signal = current(before, server, pane, owner, display=False)
        if not signal or signal.agent != agent or signal.run != os.environ["ORCAN_ATTENTION_RUN"]:
            return
        parent = os.getppid()
        for _ in range(10):
            if parent == signal.pid:
                break
            parent = process(parent).parent
        else:
            return
        update = signal.transition(event, started, int(time.time()))
        if not update:
            return
        value = update.encode()
        role_run = update.run if update.session and update.applied_role else "-"
        # Compare inside tmux so a delayed writer cannot replace another launch.
        if not tmux(
            "if-shell",
            "-F",
            "-t",
            pane,
            f"#{{==:#{{{OPTION}}},{before}}}",
            f"set-option -p -t {pane} {OPTION} {value} ; "
            f"set-option -p -t {pane} @orcan_role_run {role_run} ; "
            f"set-option -g @orcan_until {update.at + FRESH_SECONDS + 15}",
            "display-message -p changed",
        ):
            return
