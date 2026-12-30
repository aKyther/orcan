"""Workspace signals, read-only CLI and native tmux Attention navigation."""

from __future__ import annotations

import base64
import json
import os
import pty
import select
import shutil
import signal
import subprocess
import termios
import threading
import time
from pathlib import Path

import pyte
import pytest
from orcan import agent_inbox, attention, attention_tmux, memory, review

ROOT = Path(__file__).resolve().parents[2]
BIN = ROOT / "docker/rootfs/usr/local/bin"
CONF = ROOT / "docker/rootfs/etc/tmux"


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setattr(attention_tmux, "live_panes", lambda sessions, warnings: [])
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("ORCAN_NAMED_INSTANCE", "sample")
    monkeypatch.setenv("TMUX", f"{tmp_path}/absent,1,1")
    path = tmp_path / "config.json"
    monkeypatch.setenv("ORCAN_CONFIG", str(path))
    spaces = []
    for name in ("alpha", "beta", "closed", "disabled"):
        root = tmp_path / name
        root.mkdir()
        spaces.append(
            {
                "root": str(root),
                "name": name,
                "enabled": name != "disabled",
                "projects": [{"path": str(root / "repo")}],
            }
        )
    path.write_text(json.dumps({"workspaces": spaces}))
    return path


def test_inbox_and_brief_history_is_read_only(config, tmp_path):
    root = tmp_path / "alpha"
    agent_inbox.propose(root, {"title": "Check\x1b[2J\nrelease", "goal": "private body"})
    agent_inbox.propose(root, {"title": "Idea"}, policy="draft")
    agent_inbox.propose(tmp_path / "disabled", {"title": "Ignored"})
    for status in ("inbox", "processing", "review", "failed", "done"):
        path = agent_inbox.propose(root, {"title": status}, policy="auto")
        if status != "inbox":
            agent_inbox.claim(root, path.stem, "worker")
        if status not in ("inbox", "processing"):
            agent_inbox.complete(
                root, path.stem, outcome=status, result={"notes": "private result"}
            )
    brief = tmp_path / "closed/.orcan/session-brief.md"
    brief.parent.mkdir()
    brief.write_text("Project: demo\nNext: finish refactor\nprivate recap\n")
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    data = attention.snapshot()
    assert sorted(row.state for row in data.rows(False)) == ["failed", "proposals", "review"]
    assert sorted(row.state for row in data.rows(True)) == [
        "brief",
        "done",
        "draft",
        "failed",
        "inbox",
        "processing",
        "proposals",
        "review",
    ]
    assert "demo · finish refactor" in str(data.items)
    assert "private" not in str(data.items)
    assert all(item.at.endswith("Z") and item.line().isprintable() for item in data.items)
    assert before == {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}


@pytest.mark.parametrize(
    "status,expected",
    [
        ("awaiting_answer", True),
        ("changes_requested", True),
        ("failed", True),
        ("exhausted", True),
        ("approved", False),
        ("running", False),
        ("closed", False),
    ],
)
def test_review_signals_are_instance_scoped(config, tmp_path, status, expected):
    base = tmp_path / ".cache/orcan/review-runs"
    path = review.review_state_path(config, tmp_path / "alpha/repo", base, runtime=True)
    assert path.parent == base / "instances/sample"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"status": status, "last_head": "a" * 40, "last_answer": "private"}))
    (base / path.name).write_text('{"status":"failed"}')
    data = attention.snapshot()
    assert len(data.items) == 1
    assert data.items[0].state == status
    expected_head = "a" * 12 if status in {"changes_requested", "approved", "exhausted"} else ""
    assert data.items[0].reference == expected_head
    assert bool(data.rows(False)) == expected
    assert "private" not in str(data.items)


def test_next_review_does_not_attribute_failure_to_previous_verdict(config, tmp_path):
    base = tmp_path / ".cache/orcan/review-runs"
    path = review.review_state_path(config, tmp_path / "alpha/repo", base, runtime=True)
    path.parent.mkdir(parents=True)
    state = {"last_head": "a" * 40, "status": "changes_requested", "round": 1}
    path.write_text(json.dumps(state))
    assert attention.snapshot().rows(False)[0].reference == "a" * 12

    # Legacy next rounds only retain the previous verdict's SHA.
    for status in ("running", "failed"):
        state.update(status=status, round=2)
        path.write_text(json.dumps(state))
        assert attention.snapshot().items[0].reference == ""
    state.update(status="awaiting_answer", pending_head="b" * 40)
    path.write_text(json.dumps(state))
    assert attention.snapshot().rows(False)[0].reference == "b" * 12


def test_brief_without_inbox_or_session(config, tmp_path):
    brief = tmp_path / "alpha/.orcan/session-brief.md"
    brief.parent.mkdir()
    brief.write_text("Project: demo\nNext: check build\nprivate recap\n")
    data = attention.snapshot()
    assert not data.rows(False)
    assert [item.title for item in data.rows(True)] == ["demo · check build"]
    assert not (brief.parent / "tasks").exists()


def test_partial_metadata_and_bounded_reads(config, tmp_path, monkeypatch):
    root = tmp_path / "alpha"
    first = agent_inbox.propose(root, {"title": "still usable"})
    directory = first.parent
    (directory / "partial.json").write_text("{")
    (directory / "oversize.json").write_bytes(b"x" * (attention.MAX_BYTES + 1))
    (directory / "wrong.json").write_text("[]")
    (directory / "link.json").symlink_to(first)
    os.mkfifo(directory / "pipe.json")
    (tmp_path / "beta/.orcan").symlink_to(root / ".orcan", target_is_directory=True)
    data = attention.snapshot()
    assert [row.title for row in data.items] == ["still usable"]
    assert data.warnings
    monkeypatch.setattr(attention, "MAX_ENTRIES", 2)
    assert "Task directory scan limited" in attention.snapshot().warnings
    config.write_text("{")
    assert "Workspace configuration unavailable" in attention.snapshot().warnings


def test_counter_priority_and_linked_panes():
    def row(state, pane, session=1):
        return attention.Item(
            "one",
            "tmux",
            "live",
            "tab",
            agent="codex",
            target=f"${session}:@1.%{pane}",
            agent_state=state,
            launch=str(pane),
        )

    panes = [row("unknown", 1), row("stale", 2)]
    assert attention_tmux.summarize(panes) == (
        {"permission_requested": 0, "working": 0, "turn_ended": 0},
        {},
    )
    for index, state in enumerate(reversed(attention_tmux.MARKERS), 3):
        panes.extend([row(state, index), row(state, index, 2)])
        counts, markers = attention_tmux.summarize(panes)
        assert markers == {"@1": state}
    assert counts == {"permission_requested": 1, "working": 1, "turn_ended": 1}


def test_agent_cli_skips_metadata_but_keeps_workspace_names(config, tmp_path, monkeypatch, capsys):
    def panes(sessions, warnings):
        assert sessions[("alpha", str(tmp_path / "alpha"))] == "alpha"
        assert len(sessions) == 3
        return [
            attention.Item("alpha", "tmux", "live", "coder", agent="codex"),
            attention.Item("beta", "tmux", "live", "shell"),
        ]

    monkeypatch.setattr(attention_tmux, "live_panes", panes)
    monkeypatch.setattr(attention.Snapshot, "workspace", lambda *a: pytest.fail("metadata scan"))
    monkeypatch.setattr("sys.argv", ["orcan-attention", "--agents", "--json"])
    assert attention.main() == 0
    result = json.loads(capsys.readouterr().out)
    assert not result["warnings"]
    assert [row["agent"] for row in result["items"]] == ["codex"]


@pytest.mark.integration
@pytest.mark.skipif(not shutil.which("tmux"), reason="needs tmux")
def test_status_filter_keeps_linked_signals_and_full_pane_list(tmp_path, monkeypatch):
    commands = []
    socket = str(tmp_path / "server")

    def private_tmux(*args):
        return subprocess.check_output(
            [shutil.which("tmux"), "-S", socket, "-f", "/dev/null", *args],
            env={"HOME": str(tmp_path), "LANG": "C.UTF-8", "TERM": "xterm"},
            text=True,
            timeout=5,
        ).removesuffix("\n")

    def capture(*args):
        result = private_tmux(*args)
        if args[0] == "list-panes":
            commands.append(result.splitlines())
        return result

    monkeypatch.setattr(attention_tmux, "tmux", capture)
    private_tmux("new-session", "-ds", "one", "sleep 30")
    try:
        private_tmux("new-session", "-ds", "two", "sleep 30")
        private_tmux("set", "-p", "-t", "one:", "@orcan_attention", "invalid")
        private_tmux("link-window", "-d", "-s", "one:", "-t", "two:")
        assert attention_tmux.refresh_status() == 0
        assert private_tmux("show", "-gv", "@orcan_working") == "0"
        assert len(attention_tmux.live_panes({}, set())) == 3
        filtered, all_rows = commands
        assert len(filtered) == 2
        assert filtered == [row for row in all_rows if row.split("\t")[3]]
    finally:
        private_tmux("kill-server")


def test_counter_refresh_skips_workspace_snapshot(monkeypatch):
    commands = []

    def tmux(*args):
        commands.append(args)
        if args[0] == "list-panes":
            raise TimeoutError
        return ""

    monkeypatch.setattr(attention_tmux, "tmux", tmux)
    monkeypatch.setattr(attention, "snapshot", lambda: pytest.fail("workspace scan"))
    assert attention_tmux.refresh_status() == 0
    assert len(commands) == 2 and commands[1].count("?") == 3


def test_switch_rejects_replaced_client_or_moved_pane(monkeypatch):
    calls = []

    def tmux(*args):
        calls.append(args[0])
        return "12 34 /dev/pts/9 $1 %0" if args[0] == "list-clients" else "12 $1:@4.%3 0"

    monkeypatch.setattr(attention_tmux, "tmux", tmux)
    assert not attention_tmux.switch(34, 12, "$1:@2.%3; run-shell bad")
    assert not attention_tmux.switch(45, 12, "$1:@2.%3")
    assert not attention_tmux.switch(34, 12, "$1:@2.%3")
    assert "switch-client" not in calls


@pytest.mark.integration
def test_cli_dispatch_and_json(config, tmp_path):
    agent_inbox.propose(tmp_path / "beta", {"title": "Please skip"})
    agent_inbox.propose(tmp_path / "alpha", {"title": "Please review", "goal": "private"})
    help_text = subprocess.check_output(["./bin/orcan", "attention", "--help"], cwd=ROOT, text=True)
    assert "--history" in help_text
    script = """
        set -eu
        source cli/commands/attention.sh
        orcan_require_docker() { :; }
        orcan_load_config() { :; }
        orcan_running_container_name() { echo example; }
        docker() {
            [[ "$1 $2 $3" == "exec example orcan-attention" ]] || return 42
            shift 2
            "$@"
        }
        orcan_cmd_attention --history --filter "ALPHA please" --json
    """
    raw = subprocess.check_output(
        ["bash", "-c", script],
        cwd=ROOT,
        text=True,
        env={**os.environ, "PATH": f"{BIN}:{os.environ['PATH']}"},
    )
    assert [row["title"] for row in json.loads(raw)["items"]] == ["Please review"]
    assert "private" not in raw


class Screen(pyte.Screen):
    def report_device_status(self, *args, **kwargs):
        pass  # tmux probes the outer terminal for cursor position.


@pytest.mark.integration
@pytest.mark.skipif(
    not shutil.which("tmux") or not Path("/bin/zsh").exists(), reason="needs tmux and zsh"
)
@pytest.mark.parametrize("width,height", [(80, 24), (120, 30)])
def test_popup_exact_client_and_pane(config, tmp_path, width, height):
    memory.remember(
        tmp_path / "beta", "transport", "Adopt HTTPS", "Never display", ["decision"], []
    )
    archives = tmp_path / "closed/.orcan/brief-history"
    archives.mkdir(parents=True)
    (archives / "20251112T120000.000000Z-abcd1234.md").write_text(
        "Project: Mobile\nNext: Restore sync\nNever display"
    )
    agent_inbox.propose(tmp_path / "beta", {"title": "Check release"})
    checkout = tmp_path / "closed/repo"
    checkout.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "history-branch-" + "x" * 80, checkout], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            checkout,
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "fixture",
            "--allow-empty",
        ],
        check=True,
    )
    revision = subprocess.check_output(
        ["git", "-C", checkout, "rev-parse", "HEAD"], text=True
    ).strip()
    done = agent_inbox.propose(
        tmp_path / "closed", {"title": "Prior work", "project": "repo"}, policy="auto"
    )
    agent_inbox.claim(tmp_path / "closed", done.stem, "worker")
    agent_inbox.complete(tmp_path / "closed", done.stem, outcome="done")
    from .test_attention_usage import seed

    seed(tmp_path / "usage", time.time() - 1)
    env = {
        "TZ": "UTC",
        "ORCAN_DIAGNOSTICS_STATE": str(tmp_path / "usage"),
        "ORCAN_DIAGNOSTICS_ENABLED": "1",
        "ORCAN_DIAGNOSTICS_INTERACTIVE_USAGE": "1",
        "HOME": str(tmp_path),
        "ORCAN_CONFIG": str(config),
        "TERM": "xterm-256color",
        "PATH": f"{tmp_path}:{BIN}:/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    base = ["tmux", "-S", str(tmp_path / "t"), "-f", "/dev/null"]
    clients = []
    screen = Screen(width, height)
    stream = pyte.ByteStream(screen)

    def tmux(*args):
        return subprocess.check_output([*base, *args], env=env, text=True, timeout=5).strip()

    def attach():
        master, slave = pty.openpty()
        termios.tcsetwinsize(slave, (height, width))
        try:
            process = subprocess.Popen(
                [*base, "attach", "-t", "alpha"], env=env, stdin=slave, stdout=slave, stderr=slave
            )
        finally:
            os.close(slave)
        clients.append((process, master))
        return master

    def resize(columns):
        screen.resize(lines=height, columns=columns)
        termios.tcsetwinsize(fd, (height, columns))
        clients[0][0].send_signal(signal.SIGWINCH)

    def no_counts():
        assert not any(label in screen.display[-1] for label in ("Run:", "Ask:", "End:"))

    def click(label):
        x = screen.display[-1].index(label) + 2
        y = len(screen.display)
        return f"\x1b[<0;{x};{y}M\x1b[<0;{x};{y}m".encode()

    def expect(text, keys=b"", *, closed=False, row=""):
        if keys:
            os.write(fd, keys)
        end = time.monotonic() + 12
        while time.monotonic() < end:
            if select.select([fd], [], [], 0.1)[0]:
                stream.feed(os.read(fd, 65536))
                display = "\n".join(screen.display)
                if text in display and row in display and (not closed or "╭" not in display):
                    return
        details = tmux(
            "display",
            "-p",
            "#{@orcan_reader} #{@orcan_due} #{@orcan_valid} #{T:@orcan_clock} #{@orcan_turn_ended}",
        )
        pytest.fail(
            f"Missing {text!r} {details} status={screen.display[-1]!r} in {screen.display!r}"
        )

    conf = []
    for name in ("options", "keybindings", "theme", "status"):
        conf.extend(("source-file", str(CONF / f"{name}.conf"), ";"))
    tmux(*conf, "new-session", "-d", "-s", "alpha", "-n", "Home", "sleep 60")
    try:
        tmux(
            "new-session",
            "-d",
            "-s",
            "other",
            "-n",
            "Build",
            "-e",
            "ORCAN_WORKSPACE_NAME=beta",
            "-e",
            f"ORCAN_WORKSPACE_ROOT={tmp_path}/beta",
            "sleep 60",
        )
        target = tmux("split-window", "-dP", "-F", "#{pane_id}", "-t", "other:", "sleep 60")
        tmux("new-window", "-t", "other:", "-n", "Previous", "sleep 60")
        tmux("select-window", "-t", "other:1")
        fd = attach()
        expect("Home" if width < 120 else "Run:0")
        if width < 120:
            no_counts()
        expect("No recent agent alerts", b"\0N")
        expect("Home", b"\x1b", closed=True)
        if width == 120:
            # Put a native tab under the former right-hand click ranges.
            old_run = screen.display[-1].index("Run:")
            resize(119)
            extra = tmux(
                "new-window",
                "-dP",
                "-F",
                "#{window_id}",
                "-n",
                "x" * 80 + "Target",
                "echo Selected; sleep 60",
            )
            expect("Target")
            no_counts()
            assert screen.display[-1].index("Target") >= old_run
            expect("Selected", click("Target"))
            tmux("kill-window", "-t", extra)
            resize(80)
            expect("Home")
            no_counts()
            resize(120)
            expect("Run:0", row="End:0")

        def drain(master):
            # A real terminal consumes output even while another client navigates.
            try:
                while os.read(master, 65536):
                    pass
            except OSError:
                pass  # The PTY closed.

        reader = threading.Thread(target=drain, args=(attach(),), daemon=True)
        reader.start()
        tmux("set", "-gu", "@orcan_reader")
        tmux("source-file", str(CONF / "status.conf"))
        assert tmux("show", "-gv", "@orcan_reader") in {str(proc.pid) for proc, _ in clients}
        from .test_attention_resources import process as stat_fixture

        proc = tmp_path / "fake-proc"
        proc.mkdir()
        owner = int(tmux("display", "-p", "-t", target, "#{pane_pid}"))
        stat_fixture(proc, owner, 1, 100)
        observer = tmp_path / "orcan-attention"
        observer.symlink_to(ROOT / "tests/host/fixtures/attention-resources-client")
        expect("[Attention]", b"\0A")
        assert (tmp_path / "using-fixtures").exists()
        expect("Visible processes: 1", b"\x07", row="beta")
        stat_fixture(proc, owner + 10000, owner, 101)
        expect("Visible processes: 2", b"\x12")
        expect("[Attention]", b"\x1b")
        expect("Usage   today", b"\x14")
        expect("yesterday", b"p")
        expect("7d", b"p", row="payments")
        expect("payments/coder", b"g", row="Read 60")
        expect("session", b"g")
        expect("day   UTC", b"g")
        expect("[Attention]", b"\x1b")
        observer.unlink()
        expect("[History]", b"\t")
        expect("Restore sync", b"mobile restore")
        assert "Never display" not in str(screen.display)
        expect("No live pane", b"\r")
        expect("Adopt HTTPS", b"\x15transport")
        assert "Never display" not in str(screen.display)
        expect("[Panes]", b"\r")
        expect("[History]", b"\t\t\t")
        expect("Prior work", b"history-branch")
        expect("worktree repo", b"\x1bOC")
        expect(f"created HEAD {revision[:12]} history-branch", b"\x1bOC")
        expect("No live pane", b"\r")
        expect("Home", b"\x1b", closed=True)
        expect("Check release", b"\0A")
        expect("recent 1", b"\r")
        expect("1/1", target.encode())
        os.write(fd, b"\r")
        expect("Build", closed=True)
        state = tmux("list-clients", "-F", "#{client_pid} #{session_name} #{pane_id}").splitlines()
        assert f"{clients[0][0].pid} other {target}" in state
        assert f"{clients[1][0].pid} alpha %0" in state
        stale = tmux(
            "new-window", "-dP", "-F", "#{pane_id}", "-t", "other:", "-n", "Old", "sleep 60"
        )
        expect("[Attention]", b"\0A")
        expect("[Panes]", b"\t\t")
        expect("1/1", stale.encode())
        tmux("kill-pane", "-t", stale)
        tmux("new-window", "-d", "-t", "other:", "-n", "Old", "sleep 60")
        expect("Target unavailable", b"\r")
        expect("No matches", b"\x12")
        expect("Old", b"\x15")
        assert tmux("display", "-p", "-t", "other:", "#{pane_id}") == target
        expect("Build", b"\x1b", closed=True)

        for name in ("tab\there", "line\nhere", "return\rhere"):
            tmux("new-window", "-d", "-t", "other:", "-n", name, "sleep 60")
        socket = f"{tmp_path}/t,{tmux('display', '-p', '#{pid}')},0"
        raw = subprocess.check_output(
            [BIN / "orcan-attention", "--history", "--json"], env={**env, "TMUX": socket}, timeout=5
        )
        panes = [row for row in json.loads(raw)["items"] if row["source"] == "tmux"]
        actual = tmux("list-panes", "-a", "-F", attention_tmux.IDENTITY).splitlines()
        assert sorted(row["target"] for row in panes) == sorted(actual)
        assert sum(row["title"].endswith("?here") for row in panes) == 3

        # Fake agents run concurrently through the real interactive adapter.
        for agent in ("claude", "codex"):
            (tmp_path / agent).symlink_to(ROOT / "tests/host/fixtures/attention-client")
        (tmp_path / "tmux").symlink_to(shutil.which("tmux"))
        fake_path = f"PATH={tmp_path}:{BIN}:/usr/bin:/bin"
        claude = tmux(
            "new-window",
            "-dP",
            "-F",
            "#{pane_id}",
            "-t",
            "other:",
            "-n",
            "Writer",
            "-e",
            fake_path,
            "orcan-role-launch",
            "claude",
            "--settings",
            '{"hooks":{}}',
        )
        codex = tmux(
            "new-window",
            "-dP",
            "-F",
            "#{pane_id}",
            "-t",
            "alpha:",
            "-n",
            "Builder",
            "-e",
            fake_path,
            "orcan-role-launch",
            "codex",
            *(["resume"] if width == 80 else []),
            "--yolo",
        )
        tmux("wait-for", "ready-codex")
        tmux("wait-for", "ready-claude")

        def agents():
            raw = subprocess.check_output(
                [BIN / "orcan-attention", "--agents", "--json"],
                env={**env, "TMUX": socket},
                timeout=5,
            )
            assert b"private-" not in raw and b"launch" not in raw
            return {row["agent"]: row["agent_state"] for row in json.loads(raw)["items"]}

        assert agents() == {"codex": "permission_requested", "claude": "working"}
        if width < 120:
            # Keep the agent tab visible ahead of the long test window names.
            tmux("swap-window", "-d", "-s", "other:Writer", "-t", "other:Previous")
            expect("R ", row="Writer")
            no_counts()
            resize(120)
        expect("Ask:1")
        if "Run:1" not in screen.display[-1]:
            expect("Run:1")
        assert "Ask:1" in screen.display[-1]

        def check_link(pane):
            deadline = time.monotonic() + 5
            while True:
                state = tmux(
                    "list-clients", "-F", "#{client_pid} #{session_name} #{pane_id}"
                ).splitlines()
                if f"{clients[0][0].pid} other {pane}" in state or time.monotonic() >= deadline:
                    break
                time.sleep(0.05)
            assert f"{clients[0][0].pid} other {pane}" in state
            assert f"{clients[1][0].pid} alpha %0" in state

        tmux("link-window", "-d", "-s", "other:Writer", "-t", "alpha:")
        expect("Filter working", click("Run:1"), row="claude  working")
        assert "claude" in str(screen.display) and "codex" not in str(screen.display)
        expect("Writer", b"\r", closed=True)
        check_link(claude)
        tmux("unlink-window", "-t", "alpha:Writer")
        expect("Filter permission_requested", click("Ask:1"), row="codex  permission_requested")
        assert "codex" in str(screen.display) and "claude" not in str(screen.display)
        expect("Run:1", b"\x1b", closed=True)
        for pane in (codex, claude):
            encoded = tmux("display", "-p", "-t", pane, "#{@orcan_attention}")
            assert b"private-" not in base64.urlsafe_b64decode(encoded)

        tmux("select-window", "-t", "other:Build")
        tmux("link-window", "-d", "-s", "alpha:Builder", "-t", "other:")
        expect("Builder", b"\0N", closed=True)
        check_link(codex)
        tmux("unlink-window", "-t", "other:Builder")
        expect("permission_requested", b"\0A")
        expect("[Agents]", b"\x01")
        expect("1/1", b"claude")
        tmux(
            "respawn-pane",
            "-k",
            "-t",
            claude,
            "-e",
            fake_path,
            "-e",
            "TURN_END=1",
            "orcan-role-launch",
            "claude",
            "--settings",
            '{"hooks":{}}',
        )
        tmux("wait-for", "ready-claude")
        assert agents()["claude"] == "turn_ended"
        expect("Target unavailable", b"\r")
        expect("turn_ended", b"\x12")
        expect("permission_requested", b"\x15")
        expect("1/1", b"codex")
        expect("Builder", b"\r", closed=True)
        state = tmux("list-clients", "-F", "#{client_pid} #{session_name} #{pane_id}").splitlines()
        assert f"{clients[0][0].pid} alpha {codex}" in state
        if "End:1" not in screen.display[-1]:
            expect("End:1")
        expect("Writer", b"\0N", closed=True)
        assert "E " in screen.display[-1]
        assert (
            f"{clients[0][0].pid} other {claude}"
            in tmux("list-clients", "-F", "#{client_pid} #{session_name} #{pane_id}").splitlines()
        )
        expect("Builder", b"\0N", closed=True)
        assert "? " in screen.display[-1]
        expect("Filter turn_ended", click("End:1"), row="claude  turn_ended")
        expect("End:1", b"\x1b", closed=True)
        expect("Filter permission_requested", click("Ask:1"), row="codex  permission_requested")
        clients[1][0].terminate()
        clients[1][0].wait(timeout=5)
        reader.join(timeout=2)
        tmux("respawn-pane", "-k", "-t", codex, "sleep 30")
        expect("Target unavailable", b"\r")
        expect("No matches", b"\x12")
        os.write(fd, b"\x1b")
        assert agents() == {"claude": "turn_ended"}
        expect("Ask:0", closed=True)
        expect("Writer", b"\0N", closed=True)
        expect("Already at the only alert", b"\0N")
    finally:
        subprocess.run([*base, "kill-server"], env=env, check=False)
        for process, master in clients:
            os.close(master)
            process.wait(timeout=5)
