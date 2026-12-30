"""Tab-role resolver, bare agent commands and tmux state in an isolated server."""
import fcntl
import json
import os
import pty
import select
import shlex
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import time
from pathlib import Path

import pytest
from orcan import role_launch, tab_roles

ROOT = Path(__file__).resolve().parents[2]
ROOTFS = ROOT / "docker/rootfs"
BIN = ROOTFS / "usr/local/bin"
ALIASES = ROOTFS / "etc/orcan/shell/aliases.sh"
TMUX_CONF = ROOTFS / "etc/tmux"


def test_full_role_precedes_one_numeric_suffix_and_rejects_other_names():
    custom = {"reviewer-2": "custom", "platform": "platform", "coder-2": None, "scratch": "reserved"}
    assert tab_roles.role_id("reviewer-2", custom) == "reviewer-2"
    assert tab_roles.role_id("reviewer-2-9", custom) == "reviewer-2"
    assert tab_roles.role_id("coder-12", custom) == "coder"
    assert tab_roles.role_id("assistant-1", custom) == "assistant"
    assert tab_roles.role_id("documenter-2", custom) == "documenter"
    assert tab_roles.role_id("senior-coder-12", custom) is None
    assert tab_roles.role_id("coder-2", custom) == "coder-2"
    assert tab_roles.role_id("platform-1", custom) == "platform"
    for name in ("Reviewer", "coder-2-1-3", "coder-2x", "scratch", "../reviewer", "reviewer\n"):
        assert tab_roles.role_id(name, custom) is None


def test_assistant_routes_implementation_without_a_named_recipient():
    role = " ".join(tab_roles.load_profile("assistant", {}).split())
    for rule in (
        "assign code, implementation, tests (including execution) and fixes to the coder",
        "“implementuj”, authorizes that handoff without naming the coder",
        "prompt request alone never triggers delivery",
        "orcan-review message --to TAB --text TEXT",
        "ambiguous, unavailable or delivery fails, report the blocker",
        "Never take over implementation or edit files yourself",
        "coder handoff grants no authority for review",
    ):
        assert rule in role


@pytest.mark.parametrize("role", ["assistant", "coder", "reviewer"])
def test_context_reuse_preserves_required_checks(role):
    profile = " ".join(tab_roles.load_profile(role, {}).split())
    for rule in (
        "source paths or symbols",
        "base and target SHA, working tree and related changes, including untracked inputs",
        "Reread affected sources after changes, for risk, missing evidence or uncertainty",
        "follow current instructions, read the full required diff and preserve independent verification",
    ):
        assert rule in profile


@pytest.mark.parametrize("role", ["assistant", "coder", "reviewer"])
def test_test_handoff_requires_independent_evidence(role):
    profile = " ".join(tab_roles.load_profile(role, {}).split()).lower()
    for rule in (
        "command, scope, environment, revision, checkout state",
        "secrets and passing logs",
        "never treat a prior pass as automatic",
        "rerun affected checks for changes, risks, requirements or gaps",
        "avoid duplicate full suites without cause",
        "decisive case",
    ):
        assert rule in profile
    if role == "assistant":
        assert "ask the coder to rerun" in profile
    if role == "reviewer":
        assert "independently verify the decisive case" in profile


@pytest.mark.parametrize("role", ["assistant", "coder", "reviewer"])
def test_tab_review_cycle_limits(role):
    profile = " ".join(tab_roles.load_profile(role, {}).split())
    assert "A single tab review stays single" in profile
    assert "authorized tab fix cycle has no default round limit" in profile
    assert "Stop on APPROVED, BLOCKED, no new diff, reaching the user’s limit" in profile
    assert "withdrawn authorization or repeated disagreement without progress" in profile
    assert "only confirmed blockers and regressions" in profile
    assert "PENDING_FINAL_REVIEW" in profile
    if role == "coder":
        assert "stop before editing and report the blocker" in profile
        assert "Send each ready revision to the reviewer" in profile
        assert "Wait for the verdict before further edits" in profile
        assert "Stop edits and publication" in profile
    elif role == "reviewer":
        assert "Independently check every new revision" in profile
        assert "Lead with verdict, SHA and round" not in profile
    else:
        assert "ensure another review is authorized and available" in profile
        assert "waits for the verdict before further edits" in profile


def test_local_checks_in_builtin_roles_only():
    for role, duty in {
        "coder": "pass/fail/skip counts",
        "assistant": "Attribute results",
        "reviewer": "author's test summary",
        "documenter": "documentation build warnings",
    }.items():
        profile = tab_roles.load_profile(role, {})
        assert duty in profile
        assert tab_roles.load_profile(role, {role: "Custom role"}) == "Custom role"


def test_profile_loader_does_not_follow_links_or_publish_invalid_content(tmp_path):
    profiles = tmp_path / "roles"
    profiles.mkdir()
    (profiles / "reviewer.md").write_text("Private review instruction.\n")
    (profiles / "coder.md").write_text(" \n")
    (profiles / "too-big.md").write_bytes(b"x" * (tab_roles.MAX_BYTES + 1))
    (profiles / "bad.md").write_bytes(b"\xffhidden")
    (profiles / "mixed-CASE.md").write_text("ignored")
    (profiles / "scratch.md").write_text("reserved")
    (profiles / "alias.md").symlink_to(profiles / "reviewer.md")
    assert tab_roles.custom_profiles(profiles) == {
        "alias": None, "bad": None, "coder": None, "reviewer": "Private review instruction.\n",
        "too-big": None,
    }
    assert tab_roles.custom_profiles(tmp_path / "absent") == {}
    (tmp_path / "link").symlink_to(profiles, target_is_directory=True)
    with pytest.raises(ValueError, match="without symlinks"):
        tab_roles.custom_profiles(tmp_path / "link")
    builtin = tab_roles.load_profile("coder", {})
    assert "compatibility" in builtin
    assert tab_roles.load_profile("assistant", {}).startswith(
        "# Role: Principal Engineering Assistant & Prompt Architect\n"
    )
    assert tab_roles.load_profile("documenter", {}).startswith("# Role: Documentation Engineer\n")
    with pytest.raises(ValueError, match="unknown role"):
        tab_roles.load_profile("senior-coder", {})
    assert tab_roles.load_profile("senior-coder", {"senior-coder": "Custom role"}) == "Custom role"
    with pytest.raises(ValueError, match="invalid custom"):
        tab_roles.load_profile("coder", {"coder": None})


@pytest.mark.parametrize(("client", "args"), [
    ("claude", ["-p", "prompt"]), ("claude", ["--resume", "id"]), ("claude", ["--continue"]),
    ("claude", ["--append-system-prompt-file", "already.md"]), ("claude", ["mcp", "list"]),
    ("codex", ["exec", "prompt"]), ("codex", ["resume", "--last"]), ("codex", ["fork"]),
    ("codex", ["--remote", "ws://localhost"]), ("codex", ["-p", "profile"]),
    ("codex", ["--unknown", "arg"]), ("codex", ["-C", "folder", "login"]),
])
def test_non_fresh_or_unrecognized_invocations_pass_through(client, args):
    assert role_launch.launch_options(client, args) is None


def test_automatic_window_titles_do_not_assign_roles(monkeypatch):
    monkeypatch.setattr(tab_roles, "tmux", lambda *args, **kwargs: "1\tpython3")
    assert tab_roles.role_window_name("%7") == ""
    monkeypatch.setattr(tab_roles, "tmux", lambda *args, **kwargs: "0\tpython3")
    assert tab_roles.role_window_name("%7") == "python3"


@pytest.mark.parametrize(
    ("renamed", "expected"),
    [
        ("coder-2", "PENDING_FINAL_REVIEW"),
        ("reviewer-2", "BLOCKED"),
        ("assistant", "approved SHA"),
        ("documenter", "reviewed SHA"),
        ("scratch", None),
    ],
)
def test_codex_resolves_again_after_config_probe(monkeypatch, renamed, expected):
    names = iter(("reviewer-2", renamed))
    launched = []
    monkeypatch.setenv("TMUX", "private socket")
    monkeypatch.setenv("TMUX_PANE", "%0")
    monkeypatch.setattr(role_launch.shutil, "which", lambda client: "/unused/codex")
    monkeypatch.setattr(role_launch.os, "isatty", lambda fd: True)
    monkeypatch.setattr(role_launch, "role_window_name", lambda _target: next(names))
    monkeypatch.setattr(role_launch, "runtime_profiles", dict)
    monkeypatch.setattr(role_launch, "codex_instructions", lambda *args: "Original developer instructions")
    monkeypatch.setattr(role_launch.os, "execv", lambda program, args: launched.extend(args))

    role_launch.main("codex", ["-m", "demo"])

    assert launched[:3] == ["/unused/codex", "-m", "demo"]
    if expected is None:
        assert len(launched) == 3
    else:
        instructions = json.loads(launched[-1].split("=", 1)[1])
        assert expected in instructions
        assert "Original developer instructions" in instructions
        assert "Assess whether the change is justified" not in instructions


def test_profile_removal_cannot_be_undone_by_an_inflight_hook(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    socket = str(tmp_path / "server")
    config = tmp_path / "runtime.json"
    config.write_text('{"tab_roles":{"platform":"Old role"}}')
    old_has_snapshot, release_old = Event(), Event()
    observed = []

    def update_window(window, profiles, server):
        assert (window, server) == ("@1", socket)
        if "platform" in profiles:
            old_has_snapshot.set()
            assert release_old.wait(5)
        observed.append(tab_roles.role_id("platform", profiles))

    monkeypatch.setattr(tab_roles, "update_window", update_window)
    with ThreadPoolExecutor(max_workers=2) as workers:
        older = workers.submit(tab_roles.refresh_window_roles, "@1", socket, str(config))
        try:
            assert old_has_snapshot.wait(5)
            config.write_text('{"tab_roles":{}}')
            newer = workers.submit(tab_roles.refresh_window_roles, "@1", socket, str(config))
            assert not newer.done()
        finally:
            release_old.set()
        older.result(timeout=5)
        newer.result(timeout=5)

    assert observed == ["platform", None]


@pytest.mark.integration
def test_sync_publishes_only_active_home_roles_and_keeps_source_files(tmp_path):
    homes = [tmp_path / name for name in ("one", "two")]
    for home in homes:
        (home / "roles").mkdir(parents=True)
        (home / "roles/reviewer.md").write_text(f"Profile from {home.name}\n")
        (home / "roles/bad.md").write_bytes(b"\xffSECRET")
        config = home / "orcan.config.json"
        config.write_text('{"workspaces": []}')
        for _ in range(2):
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts/repository/apply-config.py"),
                 "--root", str(home), "--config", str(config)],
                env=os.environ | {
                    "ORCAN_HOME": str(home), "ORCAN_RUNTIME_DIR": str(home / "mounts"),
                    "ORCAN_WORKSPACES_DIR": str(home / "workspaces"), "ORCAN_DATA": str(home / "data"),
                },
                text=True, capture_output=True, check=True, timeout=15,
            )
            assert "bad" in result.stderr
            assert "SECRET" not in result.stderr
        runtime = json.loads((home / "mounts/runtime-config.json").read_text())
        assert runtime["tab_roles"] == {"reviewer": f"Profile from {home.name}\n", "bad": None}
        assert (home / "roles/reviewer.md").read_text() == f"Profile from {home.name}\n"
        profiles = tab_roles.profiles_from_runtime(runtime)
        assert tab_roles.load_profile("reviewer", profiles) == f"Profile from {home.name}\n"
        assert tab_roles.load_profile("coder", profiles) == tab_roles.load_profile("coder", {})
        with pytest.raises(ValueError, match="invalid custom"):
            tab_roles.load_profile("bad", profiles)


@pytest.mark.integration
def test_interactive_aliases_and_role_hooks_in_private_tmux(tmp_path):
    tmux_binary = shutil.which("tmux")
    if tmux_binary is None:
        pytest.skip("tmux is unavailable")
    socket = tmp_path / "s"
    endpoint = [tmux_binary, "-S", str(socket)]
    config = tmp_path / "runtime.json"
    config.write_text(json.dumps({"tab_roles": {"reviewer-2": "Exact custom review", "bad": None}}))
    hook = tmp_path / "roles.conf"
    source = (TMUX_CONF / "tmux.conf").read_text()
    hook.write_text("\n".join(
        line.replace("/usr/local/bin/orcan-tmux-role", str(BIN / "orcan-tmux-role"))
        for line in source.splitlines() if "orcan-tmux-role" in line
    ))
    commands = tmp_path / "aliases.sh"
    commands.write_text(ALIASES.read_text().replace("/usr/local/bin/orcan-role-launch", str(BIN / "orcan-role-launch")))
    capture = tmp_path / "captures.jsonl"

    def tmux(*args):
        return subprocess.check_output([*endpoint, *args], env=env, text=True, timeout=10).rstrip("\n")

    def wait_for(read, expected):
        for _ in range(400):
            value = read()
            if value == expected:
                return
            time.sleep(0.02)
        pytest.fail(f"Expected {expected!r}, got {value!r}")

    def wait_on_terminal(master, marker):
        output = bytearray()
        deadline = time.monotonic() + 10
        while marker not in output and time.monotonic() < deadline:
            if select.select([master], [], [], 0.1)[0]:
                output.extend(os.read(master, 8192))
        assert marker in output, output[-500:]

    def role(window):
        return tmux("display-message", "-p", "-t", window, "#{@orcan_role}")

    def captures():
        return [json.loads(line) for line in capture.read_text().splitlines()] if capture.exists() else []

    with tempfile.TemporaryDirectory(prefix=".orcan-role-test-", dir=ROOT) as binary:
        for client in ("claude", "codex"):
            fake = Path(binary) / client
            fake.write_text(
                f"#!{sys.executable}\n"
                "import json, os, sys\n"
                "from pathlib import Path\n"
                "args = sys.argv[1:]\n"
                "if 'app-server' in args:\n"
                "    for line in sys.stdin:\n"
                "        request = json.loads(line)\n"
                "        if request.get('id') == 1:\n"
                "            print(json.dumps({'id': 1, 'result': {'config': {'developer_instructions': 'Keep me'}}}), flush=True)\n"
                "    sys.exit(0)\n"
                "role = ''\n"
                "if '--append-system-prompt-file' in args:\n"
                "    role = Path(args[args.index('--append-system-prompt-file') + 1]).read_text()\n"
                "for arg in args:\n"
                "    if arg.startswith('developer_instructions='):\n"
                "        role = json.loads(arg.split('=', 1)[1])\n"
                "with open(os.environ['FAKE_CAPTURE'], 'a') as log:\n"
                "    print(json.dumps({'name': Path(sys.argv[0]).name, 'args': args, 'role': role, 'tty': os.isatty(0), 'cwd': os.getcwd()}), file=log)\n"
                "if os.environ.get('ROLE_PROBE'):\n"
                "    import subprocess\n"
                "    input()\n"
                "    event = {'hook_event_name': 'UserPromptSubmit', 'session_id': 'fixture', 'turn_id': 'one'}\n"
                f"    subprocess.run([{str(BIN / 'orcan-attention-hook')!r}, Path(sys.argv[0]).name], "
                "input=json.dumps(event).encode(), check=True)\n"
                "    subprocess.run(['tmux', 'wait-for', '-S', 'hook-ready'], check=True)\n"
                "    input()\n"
                "sys.exit(19)\n"
            )
            fake.chmod(0o700)
            assert os.access(fake, os.X_OK)
        env = os.environ | {
            "HOME": str(tmp_path), "SHELL": "/bin/bash",
            "ORCAN_CONFIG": str(config), "FAKE_CAPTURE": str(capture),
            "PATH": os.pathsep.join((binary, str(Path(tmux_binary).parent), "/usr/bin", "/bin")),
        }
        terminal = "env PS1='orcantest> ' bash --noprofile --norc -i"
        try:
            subprocess.run(
                [*endpoint, "-f", "/dev/null", "new-session", "-d", "-s", "roles", "-n", "scratch",
                 "-c", str(tmp_path), terminal],
                env=env, check=True,
            )
            scratch = tmux("display-message", "-p", "-t", "roles:0", "#{window_id}")
            tmux("source-file", str(hook))
            tmux("new-session", "-d", "-s", "later", "-n", "coder")
            later = tmux("display-message", "-p", "-t", "later:0", "#{window_id}")
            wait_for(lambda: role(later), "coder")
            tmux("new-window", "-d", "-t", "roles:1", "-n", "reviewer-2",
                 "-c", str(tmp_path), terminal)
            new = tmux("display-message", "-p", "-t", "roles:1", "#{window_id}")
            wait_for(lambda: role(new), "reviewer-2")

            # Drive the default Prefix+, rename prompt in a real attached client.
            pid, master = pty.fork()
            if pid == 0:
                client_env = env.copy()
                client_env.pop("TMUX", None)
                client_env.pop("TMUX_PANE", None)
                client_env["TERM"] = "xterm-256color"
                os.execvpe(tmux_binary, [*endpoint, "attach-session", "-t", "roles"], client_env)
            try:
                fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 120, 0, 0))
                wait_on_terminal(master, b"scratch")
                os.write(master, b"\x02,")
                wait_on_terminal(master, b"(rename-window)")
                os.write(master, b"\x15reviewer-2\r")
                wait_for(lambda: role(scratch), "reviewer-2")
                assert tmux("display-message", "-p", "-t", scratch, "#{automatic-rename}") == "0"
            finally:
                os.close(master)
                try:
                    os.kill(pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                os.waitpid(pid, 0)
            shell = (
                f"export PATH={shlex.quote(env['PATH'])} ORCAN_CONFIG={shlex.quote(str(config))} "
                f"FAKE_CAPTURE={shlex.quote(str(capture))}; . {shlex.quote(str(commands))}"
            )
            tmux("send-keys", "-t", scratch, "-l", shell)
            tmux("send-keys", "-t", scratch, "Enter")
            for text in (
                "claude --dangerous --model demo 'a prompt'; echo ROLE-EXIT:$?",
                "codex --yolo -m demo 'b prompt'; echo ROLE-EXIT:$?",
            ):
                tmux("send-keys", "-t", scratch, "-l", text)
                tmux("send-keys", "-t", scratch, "Enter")
            wait_for(lambda: len(captures()), 2)
            claude, codex = captures()
            assert all("Never add your own AI attribution" in item["role"] for item in captures())
            assert "Exact custom review" in claude["role"]
            assert "Keep me" in codex["role"] and "Exact custom review" in codex["role"]
            plugin = ["--plugin-dir", str(ROOTFS / "opt/orcan/attention-claude")]
            assert claude["args"][:2] == plugin
            assert claude["args"][4:] == ["--dangerously-skip-permissions", "--model", "demo", "a prompt"]
            assert codex["args"][:4] == ["--yolo", "-m", "demo", "b prompt"]
            assert all(item["tty"] and item["cwd"] == str(tmp_path) for item in captures())
            wait_for(lambda: tmux("capture-pane", "-p", "-t", scratch).count("ROLE-EXIT:19"), 2)
            assert tmux("capture-pane", "-p", "-t", scratch).count("Orcan role: reviewer-2") == 2

            for name in ("coder-2", "reviewer-2", "scratch", "coder-2"):
                tmux("rename-window", "-t", new, name)
            wait_for(lambda: role(new), "coder")
            tmux("rename-window", "-t", new, "assistant-1")
            wait_for(lambda: role(new), "assistant")
            tmux("rename-window", "-t", new, "senior-coder-2")
            wait_for(lambda: role(new), "")
            tmux("rename-window", "-t", new, "coder-2")
            wait_for(lambda: role(new), "coder")
            tmux("rename-window", "-t", new, "scratch")
            wait_for(lambda: role(new), "")
            tmux("set-option", "-w", "-t", scratch, "@orcan_role", "stale")
            tmux("source-file", str(hook))
            wait_for(lambda: role(scratch), "reviewer-2")

            tmux("rename-window", "-t", scratch, "bad")
            wait_for(lambda: role(scratch), "")
            tmux("send-keys", "-t", scratch, "-l",
                 f"claude; codex resume; env -u TMUX {shlex.quote(str(BIN / 'orcan-role-launch'))} codex")
            tmux("send-keys", "-t", scratch, "Enter")
            wait_for(lambda: len(captures()), 5)
            assert all(not item["role"] for item in captures()[2:])
            assert "Orcan could not load" in tmux("capture-pane", "-p", "-t", scratch)

            # Replace the private server, then resume while in a role tab.
            # Resume adds no role and preserves the original client arguments.
            tmux("kill-server")
            # A separate socket prevents the outgoing server's unlink from
            # racing the replacement in this fixture.
            endpoint[2] = str(tmp_path / "restart")
            subprocess.run(
                [*endpoint, "-f", str(hook), "new-session", "-d", "-s", "resumed", "-n", "coder-2",
                 "-c", str(tmp_path), terminal],
                env=env, check=True,
            )
            resumed = tmux("display-message", "-p", "-t", "resumed:0", "#{window_id}")
            wait_for(lambda: role(resumed), "coder")
            tmux("send-keys", "-t", resumed, "-l", shell)
            tmux("send-keys", "-t", resumed, "Enter")
            tmux("send-keys", "-t", resumed, "-l", "claude --resume example; claude --continue; codex resume --last")
            tmux("send-keys", "-t", resumed, "Enter")
            wait_for(lambda: len(captures()), 8)
            assert [item["args"] for item in captures()[5:]] == [
                ["--resume", "example"], [*plugin, "--continue"], ["resume", "--last"],
            ]
            assert all(not item["role"] for item in captures()[5:])

            tmux("source-file", str(TMUX_CONF / "status.conf"))
            for name, profile in (("coder-2", "coder"), ("coder", "coder"), ("reviewer-2", "reviewer-2")):
                tmux("rename-window", "-t", resumed, name)
                wait_for(lambda: role(resumed), profile)
                wait_for(lambda: tmux("display-message", "-p", "-t", resumed, "#{@orcan_role_window}"), name)
                for fmt in ("window-status-format", "window-status-current-format"):
                    label = tmux("display-message", "-p", "-t", resumed, "#{E:" + fmt + "}")
                    assert label.endswith(name)

            tmux("new-window", "-d", "-n", "reviewer-2", "-c", str(tmp_path), terminal)
            background = tmux("display-message", "-p", "-t", "resumed:1", "#{window_id}")
            pane = tmux(
                "split-window", "-d", "-P", "-F", "#{pane_id}", "-t", background,
                "-c", str(tmp_path), terminal,
            )
            wait_for(lambda: "orcantest>" in tmux("capture-pane", "-p", "-t", pane), True)
            tmux("send-keys", "-t", pane, "-l", shell)
            tmux("send-keys", "-t", pane, "Enter")
            tmux("rename-window", "-t", background, "coder-2")
            tmux("send-keys", "-t", pane, "-l", "claude")
            tmux("send-keys", "-t", pane, "Enter")
            try:
                wait_for(lambda: len(captures()), 9)
            except pytest.fail.Exception:
                pytest.fail(tmux("capture-pane", "-p", "-t", pane))
            assert "PENDING_FINAL_REVIEW" in captures()[8]["role"]
            assert "Use quiet test output" in captures()[8]["role"]
            assert "Never treat a prior pass as automatic" in captures()[8]["role"]
            assert "smallest complete" in captures()[8]["role"]
            assert tmux("display-message", "-p", "-t", "resumed", "#{window_id}") == resumed

            def refresh():
                subprocess.run([BIN / "orcan-attention", "--status"],
                               env=env | {"TMUX": str(endpoint[2])}, check=True, timeout=5)

            def bar():
                return tmux("display", "-p", "-t", "resumed", "#{T:status-format[0]}")

            for index, (window, command, expected) in enumerate((
                (resumed, "codex --yolo", "reviewer-2 [♣]"),
                (pane, "claude", "coder-2 [♣]"),
                (resumed, "codex resume --yolo", ""),
                (resumed, "claude --resume", ""),
                (resumed, "claude-yolo --resume", ""),
                (resumed, "claude -r --dangerously-skip-permissions", ""),
            ), start=10):
                tmux("send-keys", "-t", window, "-l", f"ROLE_PROBE=1 {command}; tmux wait-for -S probe-done")
                tmux("send-keys", "-t", window, "Enter")
                wait_for(lambda: len(captures()), index)
                refresh()
                assert "[♣]" not in bar()
                tmux("send-keys", "-t", window, "Enter")
                tmux("wait-for", "hook-ready")
                refresh()
                if window == pane:
                    assert "[♣]" not in bar()  # The other split is selected.
                    tmux("select-pane", "-t", pane)
                if command.startswith("claude") and not expected:
                    args = command.replace("claude-yolo", "claude --dangerously-skip-permissions").split()
                    assert captures()[-1]["args"] == [*plugin, *args[1:]]
                    assert captures()[-1]["role"] == ""
                    assert "R #[fg=" in bar()
                if expected:
                    assert expected in bar()
                    assert "R #[fg=" in bar().split(expected)[0]
                    raw = subprocess.check_output(
                        [BIN / "orcan-attention", "--agents", "--json"],
                        env=env | {"TMUX": str(endpoint[2])}, timeout=5,
                    )
                    assert b"applied_role" not in raw and b"Exact custom review" not in raw
                else:
                    assert "[♣]" not in bar()
                if window == pane:
                    tmux("rename-window", "-t", background, "coder")
                    wait_for(lambda: "coder [♣]" in bar(), True)
                    tmux("rename-window", "-t", background, "assistant")
                    wait_for(lambda: role(background), "assistant")
                    assert "[♣]" not in bar()
                tmux("send-keys", "-t", window, "Enter")
                tmux("wait-for", "probe-done")
                refresh()
                assert "[♣]" not in bar()

            config.write_text(json.dumps({"tab_roles": {"python3": "No automatic assignment"}}))
            tmux("new-window", "-d", "-c", str(tmp_path), terminal)
            automatic = tmux("display-message", "-p", "-t", "resumed:2", "#{window_id}")
            tmux("set-option", "-w", "-t", automatic, "automatic-rename", "on")
            wait_for(lambda: "orcantest>" in tmux("capture-pane", "-p", "-t", automatic), True)
            tmux("send-keys", "-t", automatic, "-l", shell)
            tmux("send-keys", "-t", automatic, "Enter")
            tmux("send-keys", "-t", automatic, "-l", "claude")
            tmux("send-keys", "-t", automatic, "Enter")
            wait_for(lambda: len(captures()), 16)
            assert captures()[15]["role"] == ""
        finally:
            subprocess.run([*endpoint, "kill-server"], check=False)


def test_quick_review_guidance_is_builtin_only(tmp_path):
    from orcan import workspaces

    custom = {role: f"Existing {role}" for role in tab_roles.BUILTINS}
    config = tmp_path / "runtime.json"
    cfg = {
        "tab_roles": custom,
        "workspaces": [{"name": "old", "root": str(tmp_path / "old"), "projects": []}],
        "performance_profile": "balanced",
        "tmux": {"initial_window_names": ["coder", "reviewer"]},
    }
    config.write_text(json.dumps(cfg))
    before = config.read_bytes()
    assert workspaces.load_config(config) == cfg
    for role, detail in {
        "assistant": "project, host, repository and PR",
        "coder": "shared mounts and private checkouts",
        "reviewer": "pinned author head",
        "documenter": "safe recovery after interruption",
    }.items():
        builtin = " ".join(tab_roles.load_profile(role, {}).split())
        assert "Quick Review" in builtin and detail in builtin
        if role in ("assistant","reviewer"):
            assert "orcan-quick-review context" in builtin and "brief" in builtin
        if role == "reviewer":
            assert "--remote` only when the user requests retrieval" in builtin
        assert "Never add your own AI attribution" in builtin
        assert tab_roles.load_profile(role, tab_roles.runtime_profiles(config)) == custom[role]
    assert config.read_bytes() == before
