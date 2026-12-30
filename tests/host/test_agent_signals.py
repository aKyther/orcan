"""Lifecycle transitions and isolation of tmux Attention state."""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import time
from dataclasses import replace
from pathlib import Path

import pytest
from orcan import agent_signals as signals

ROOT = Path(__file__).resolve().parents[2] / "docker/rootfs"
HOOK = ROOT / "usr/local/bin/orcan-attention-hook"


def launch(agent="codex"):
    return signals.Signal(agent, "a" * 32, 123, "test", 0, 0)


def event(name, **fields):
    return {"hook_event_name": name, "session_id": "test-session", **fields}


@pytest.mark.parametrize("agent", ["claude", "codex"])
def test_observed_transitions_and_late_events(agent):
    state = launch(agent)
    turn = {"turn_id": "test-turn"} if agent == "codex" else {}
    for i, (name, expected) in enumerate(
        [
            ("SessionStart", "unknown"),
            ("UserPromptSubmit", "working"),
            ("PermissionRequest", "permission_requested"),
            ("PostToolUse", "working"),
            ("Stop", "turn_ended"),
        ],
        1,
    ):
        state = state.transition(event(name, **turn), i, i)
        assert state.state == expected
        assert state.transition(event("Stop", **turn), i - 1, i) is None
        assert (
            state.transition(event("PermissionRequest", agent_id="nested", **turn), i + 1, i)
            is None
        )
    assert state.transition(event("PostToolUse", **turn), 10, 10) is None
    assert state.transition(event("Notification", notification_type="idle_prompt"), 10, 10) is None
    assert state.transition(event("SessionEnd"), 11, 11).state == "unknown"
    assert b"test-session" not in base64.urlsafe_b64decode(state.encode())


def test_codex_matches_turn_and_session():
    state = launch().transition(event("UserPromptSubmit", turn_id="one"), 1, 1)
    state = state.transition(event("UserPromptSubmit", turn_id="two"), 2, 2)
    for name in ("Stop", "PermissionRequest", "UserPromptSubmit"):
        assert state.transition(event(name, turn_id="one"), 3, 3) is None
    assert state.transition(event("Stop", session_id="other", turn_id="two"), 4, 4) is None
    assert state.transition(event("Stop"), 5, 5) is None
    assert state.transition(event("Interrupt", turn_id="two"), 6, 6).state == "interrupted"


def test_claude_failure_and_cancel():
    state = launch("claude").transition(event("UserPromptSubmit"), 1, 1)
    assert state.transition(event("StopFailure"), 2, 2).state == "turn_error"
    assert state.transition(event("Interrupt"), 2, 2).state == "interrupted"


def test_stale_replaced_and_malformed_signals(monkeypatch):
    monkeypatch.setattr(signals, "binding", lambda *_: "test")
    monkeypatch.setattr(signals, "executable", lambda _: "original")
    state = replace(launch(), image="original", state="working", observed=time.monotonic_ns())
    args = ("10", "%1", "11")
    assert signals.current(state.encode(), *args) == state
    old = replace(state, observed=state.observed - (signals.FRESH_SECONDS + 1) * 10**9)
    assert signals.current(old.encode(), *args).state == "stale"
    assert signals.current(replace(state, image="changed").encode(), *args) is None
    assert signals.current(replace(state, identity="another").encode(), *args) is None
    for raw in ("", "evil;run-shell", "a" * 2049, "e30="):
        assert signals.current(raw, *args) is None


def test_binding_checks_process_server_pane_and_instance(monkeypatch):
    table = {i: signals.Process(1, 3, 3, i) for i in (1, 2, 3)}
    monkeypatch.setattr(signals, "process", table.__getitem__)
    monkeypatch.setenv("ORCAN_NAMED_INSTANCE", "first")
    key = signals.binding(1, "%0", 2, 3)
    for i, proc in table.items():
        table[i] = replace(proc, start=999)
        assert signals.binding(1, "%0", 2, 3) != key
        table[i] = proc
    assert signals.binding(1, "%1", 2, 3) != key
    monkeypatch.setenv("ORCAN_NAMED_INSTANCE", "second")
    assert signals.binding(1, "%0", 2, 3) != key
    table[2] = replace(table[2], foreground=7)
    with pytest.raises(ValueError):
        signals.binding(1, "%0", 2, 3)


def test_late_writer_cannot_overwrite_new_launch(monkeypatch):
    state = replace(launch(), pid=os.getppid(), expected="client")
    monkeypatch.setenv("ORCAN_ATTENTION_RUN", state.run)
    monkeypatch.setattr(signals, "binding", lambda *_: state.identity)
    monkeypatch.setattr(signals, "executable", lambda _: "client")
    before = state.encode()
    snapshots = iter([before, replace(state, run="b" * 32).encode()])
    monkeypatch.setattr(
        signals, "pane_context", lambda: ("1", "%0", "2", "/dev/pts/1", next(snapshots))
    )
    calls = []

    def lost_race(*args):
        calls.append(args)
        return "changed"

    monkeypatch.setattr(signals, "tmux", lost_race)
    signals.handle("codex", json.dumps(event("UserPromptSubmit", turn_id="one")).encode(), 1)
    assert len(calls) == 1
    assert calls[0][0] == "if-shell" and before in calls[0][4]


@pytest.mark.integration
def test_hook_failures_are_silent_and_bounded(tmp_path):
    env = {"TMUX": f"{tmp_path}/absent,1,0", "TMUX_PANE": "%4", "ORCAN_ATTENTION_RUN": "x"}
    for raw in (b"{}", b"bad", b"x" * (2 * 1024 * 1024), b'{"hook_event_name":"Stop"}'):
        result = subprocess.run(
            [HOOK, "codex"], input=raw, env=env, capture_output=True, timeout=3, check=False
        )
        assert (result.returncode, result.stdout, result.stderr) == (0, b"", b"")
    assert not list(tmp_path.iterdir())


def test_hook_manifests_use_silent_bounded_observers():
    for agent, manifest in (
        ("codex", ROOT / "etc/codex/hooks.json"),
        ("claude", signals.PLUGIN / "hooks/hooks.json"),
    ):
        hooks = json.loads(manifest.read_text())["hooks"]
        assert {
            "SessionStart",
            "Stop",
            "Interrupt",
            "PermissionRequest",
            "UserPromptSubmit",
        } <= hooks.keys()
        for groups in hooks.values():
            command = groups[0]["hooks"][0]
            assert command["timeout"] <= 2
            assert command["command"].startswith("/usr/local/bin/orcan-attention-hook " + agent)


@pytest.mark.integration
@pytest.mark.skipif(not shutil.which("tmux"), reason="requires tmux")
def test_exec_before_first_hook_invalidates_unknown(tmp_path):
    """Use bash as the selected native client. Its PID survives exec of sleep."""
    config = tmp_path / "config.json"
    config.write_text("{}")
    socket = str(tmp_path / "server")
    env = {
        "HOME": str(tmp_path),
        "ORCAN_CONFIG": str(config),
        "PATH": os.environ["PATH"],
        "PYTHONPATH": str(ROOT / "usr/local/lib"),
        "PYTHONDONTWRITEBYTECODE": "1",
    }

    def tmux(*args):
        return subprocess.check_output(
            ["tmux", "-S", socket, "-f", "/dev/null", *args], env=env, text=True, timeout=6
        ).strip()

    def agents():
        return json.loads(
            subprocess.check_output(
                [ROOT / "usr/local/bin/orcan-attention", "--agents", "--json"],
                env=env,
                timeout=6,
            )
        )["items"]

    env["HOOK"] = str(HOOK)
    env["EVENT"] = json.dumps(event("UserPromptSubmit", turn_id="late"))
    command = """
import os
from orcan import agent_signals
agent_signals.register("codex", "/bin/bash")
os.execl("/bin/bash", "bash", "--noprofile", "--norc", "-c",
         '''
         (tmux wait-for delayed </dev/null
          "$HOOK" codex
          tmux wait-for -S finished) <<< "$EVENT" &
         tmux wait-for -S ready
         tmux wait-for resume
         exec /bin/sleep 30
         ''')
"""
    tmux("new-session", "-d", "-s", "test", "/usr/bin/python3", "-c", command)
    try:
        tmux("wait-for", "ready")
        env["TMUX"] = f"{socket},{tmux('display', '-p', '#{pid}')},0"
        pid = tmux("display", "-p", "#{pane_pid}")
        assert [row["agent_state"] for row in agents()] == ["unknown"]
        tmux("wait-for", "-S", "resume")
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and signals.executable(int(pid)) != signals.file_id(
            "/bin/sleep"
        ):
            time.sleep(0.02)
        assert signals.executable(int(pid)) == signals.file_id("/bin/sleep")
        assert tmux("display", "-p", "#{pane_pid}") == pid
        assert agents() == []
        tmux("wait-for", "-S", "delayed")
        tmux("wait-for", "finished")
        assert agents() == []
    finally:
        tmux("kill-server")


def test_codex_npm_uses_node_before_first_hook(tmp_path, monkeypatch):
    command = str(tmp_path / "@openai/codex/bin/codex.js")
    monkeypatch.setattr(shutil, "which", lambda name: "/bin/sh" if name == "node" else None)
    assert signals.launch_images("codex", command)[0] == signals.file_id("/bin/sh")
    monkeypatch.setattr(shutil, "which", lambda _: None)
    assert not signals.launch_images("codex", command)[0]
    monkeypatch.setattr(signals, "binding", lambda *_: "test")
    assert signals.current(launch().encode(), "10", "%1", "11") is None


@pytest.mark.skipif(os.uname().machine not in ("x86_64", "aarch64"), reason="npm Linux targets")
def test_npm_handoff_pins_only_packaged_native_client(tmp_path, monkeypatch):
    root = tmp_path / "@openai/codex"
    machine = os.uname().machine
    binary = root / "vendor" / f"{machine}-unknown-linux-musl/bin/codex"
    binary.parent.mkdir(parents=True)
    binary.touch()
    monkeypatch.setattr(shutil, "which", lambda _: "/bin/sh")
    expected, alternate = signals.launch_images("codex", str(root / "bin/codex.js"))
    assert alternate == signals.file_id(binary)
    monkeypatch.setattr(signals, "binding", lambda *_: "test")
    images = iter(["replacement", alternate, alternate, alternate, expected])
    monkeypatch.setattr(signals, "executable", lambda _: next(images))
    raw = replace(
        launch(), expected=expected, alternate=alternate, observed=time.monotonic_ns()
    ).encode()
    args = ("10", "%1", "11")
    assert signals.current(raw, *args, display=False) is None
    assert signals.current(replace(launch(), alternate=alternate).encode(), *args) is None
    assert signals.current(raw, *args).state == "unknown"
    pinned = signals.current(raw, *args, display=False)
    assert pinned.image == alternate
    assert signals.current(pinned.encode(), *args, display=False) is None


@pytest.mark.parametrize(
    ("client", "args", "registered"),
    [
        ("codex", ["resume"], True),
        ("codex", ["resume", "--yolo"], True),
        ("codex", ["resume", "--help"], False),
        ("codex", ["exec", "--yolo"], False),
        ("codex", ["--version"], False),
        ("claude", ["--resume"], True),
        ("claude", ["-r"], True),
        ("claude", ["--resume", "--dangerously-skip-permissions"], True),
        ("claude", ["--dangerously-skip-permissions", "--resume"], True),
        ("claude", ["-r", "--dangerously-skip-permissions"], True),
        ("claude", ["--dangerously-skip-permissions", "-r"], True),
        ("claude", ["--resume", "--dangerous"], False),
        ("claude", ["--dangerous", "-r"], False),
        ("claude", ["--resume", "--dangerus"], False),
        ("claude", ["--resume", "--unknown"], False),
        ("claude", ["--resume", "--help"], False),
        ("claude", ["--resume", "--bare"], False),
        ("claude", ["--dangerously-skip-permissions", "--resume", "-p", "prompt"], False),
        ("claude", ["--bare"], False),
        ("claude", ["-p", "prompt"], False),
    ],
)
def test_attention_launch_keeps_picker_out_of_roles_and_usage(
    monkeypatch, client, args, registered
):
    from orcan import role_launch, usage_launch

    launches = []
    calls = []
    monkeypatch.setenv("TMUX", "fixture")
    monkeypatch.setenv("TMUX_PANE", "%1")
    monkeypatch.setenv("ORCAN_DIAGNOSTICS_INTERACTIVE_USAGE", "1")
    monkeypatch.setattr(shutil, "which", lambda name: "/fixture/" + name)
    monkeypatch.setattr(os, "isatty", lambda fd: True)
    monkeypatch.setattr(os, "execv", lambda exe, argv: launches.append(argv))
    monkeypatch.setattr(role_launch, "role_window_name", lambda pane: "scratch")
    monkeypatch.setattr(role_launch, "runtime_profiles", dict)
    monkeypatch.setattr(signals, "register", lambda name, exe, *, applied_role: calls.append((name, applied_role)))
    monkeypatch.setattr(usage_launch, "register", lambda *a, **k: pytest.fail("unexpected usage"))
    if client == "codex" or registered:
        monkeypatch.setattr(role_launch, "role_window_name", lambda pane: pytest.fail("role"))
        assert usage_launch.interactive_options(client, args, None) is None
    else:
        monkeypatch.delenv("ORCAN_DIAGNOSTICS_INTERACTIVE_USAGE")
    role_launch.main(client, args)
    assert launches == [["/fixture/" + client, *args]]
    assert calls == ([(client, None)] if registered else [])
