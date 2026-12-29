"""Synthetic Git/gh transport and a private tmux server. No user state."""

import json
import os
import pty
import select
import shutil
import subprocess
import tempfile
import termios
import time
from pathlib import Path

import pyte
import pytest
from orcan import attention, attention_resources, project_runtime, quick_tmux
from orcan import quick_git as source
from orcan import quick_registry as registry
from orcan import quick_review as quick
from orcan.publication import PUBLICATION

ROOT = Path(__file__).resolve().parents[2]
BIN = ROOT / "docker/rootfs/usr/local/bin"
CONF = ROOT / "docker/rootfs/etc/tmux"
CLI = BIN / "orcan-quick-review"
pytestmark = pytest.mark.integration


@pytest.fixture
def fixture(tmp_path, monkeypatch, request):
    temp = tempfile.TemporaryDirectory(prefix=".orcan-test.", dir=ROOT)
    request.addfinalizer(temp.cleanup)
    tools = Path(temp.name)
    sandbox = tmp_path / "sandbox"
    repo = sandbox / "group" / "payments"
    repo.mkdir(parents=True)
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "workspaces": [{"name": "home"}],
                "tmux": {"initial_window_names": ["assistant", "coder", "reviewer"]},
            }
        )
    )
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    monkeypatch.setattr(quick, "RUNTIME_ROOT", runtime)
    proc = tmp_path / "proc"
    proc.mkdir()
    scan = quick.idle_tree
    monkeypatch.setattr(quick, "idle_tree", lambda tree: scan(tree, proc))
    env = {
        "HOME": str(tmp_path),
        "LANG": "C.UTF-8",
        "TERM": "xterm-256color",
        "SHELL": "/bin/bash",
        "ORCAN_PROJECTS_ROOT": str(sandbox),
        "ORCAN_CONFIG": str(config),
        "ORCAN_NAMED_INSTANCE": "alpha",
        "GH_HOST": "git.example.test",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "TMUX": f"{tmp_path}/absent,1,1",
        "PATH": f"{tools}:{BIN}:/usr/local/bin:/usr/bin:/bin",
    }
    for key in list(os.environ):
        if key not in env:
            monkeypatch.delenv(key)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    for name in ("git", "gh"):
        path = tools / name
        path.write_text("""#!/bin/bash
set -eu
if [[ $0 == */gh ]]; then
    [[ "$1 $2 $3" == "api --hostname git.example.test" ]] || exit 1
    if [[ ${6-} == *".title"* ]]; then
        echo request >> "$HOME/context-queries"
        cat "$HOME/context-api"
    elif [[ ${6-} == *".merged"* ]]; then
        [[ $4 == repos/team/payments-api/pulls/1842 ]] || exit 1
        echo request >> "$HOME/queries"
        cat "$HOME/lifecycle"
    elif [[ $4 == search/* ]]; then
        echo '["https://git.example.test/team/payments-api/pull/1842","https://other.invalid/i/r/pull/1"]'
    elif [[ $4 == repos/team/tools/pulls/1842 ]]; then
        cat "$HOME/tools-api"
    elif [[ $4 == repos/team/payments-api/pulls/1843 ]]; then
        cat "$HOME/other"
    else
        [[ $4 == repos/team/payments-api/pulls/1842 ]] || exit 1
        cat "$HOME/api"
    fi
    exit
fi
if [[ " $* " == *' ls-remote '* ]]; then
    case "${@: -2:1}" in
        https://git.example.test/team/payments-api.git) target=base.git ;;
        https://git.example.test/author/tools-fork.git) target=second.git ;;
        https://git.example.test/author/fork.git) target=fork.git ;;
        *) exit 2 ;;
    esac
    if [[ -d "$HOME/$target" ]]; then
        exec /usr/bin/git ls-remote --refs "$HOME/$target" "${!#}"
    fi
    api=api
    if [[ $target == second.git ]]; then api=tools-api; fi
    exec /usr/bin/python3 -IBS -c 'import json,sys; row=json.load(open(sys.argv[1])); print(row[4]+"\\trefs/heads/"+row[6])' "$HOME/$api"
fi
if [[ " $* " == *' fetch '* && " $* " == *' --update-shallow '* ]]; then
    [[ " $* " == *" file://$ORCAN_PROJECTS_ROOT/.reviews/"* && " $* " == *' protocol.https.allow=never '* ]] || exit 1
elif [[ " $* " == *' fetch '* ]]; then
    case " $* " in
        *' https://git.example.test/team/payments-api.git '*) repo=payments ;;
        *' https://git.example.test/team/tools.git '*) repo=tools ;;
        *) exit 1 ;;
    esac
    depth=""
    for arg in "$@"; do [[ $arg != --depth=* ]] || depth="$arg"; done
    [[ -n $depth ]] || exit 1
    echo "$depth" >> "$HOME/depths"
    exec /usr/bin/git -c protocol.allow=never -c protocol.file.allow=always fetch --no-tags --no-write-fetch-head "$depth" "file://$ORCAN_PROJECTS_ROOT/group/$repo" "${@: -2}"
fi
exec /usr/bin/git "$@"
""")
        path.chmod(0o700)
        assert shutil.which(name) == str(path)
        subprocess.run([path, "--version"], check=False, env=env, capture_output=True, timeout=2)

    def git(*args):
        return subprocess.check_output(
            ["/usr/bin/git", "-c", "user.name=Test", "-c", "user.email=t@example.test", *args],
            env=env,
            cwd=repo,
            text=True,
        ).strip()

    git("init", "-q", "--template=")
    git("remote", "add", "origin", "git@git.example.test:Team/payments-api.git")
    (repo / "pyproject.toml").write_text("")
    (repo / ".gitignore").write_text("ignored\n")
    git("add", ".")
    git("commit", "-qm", "base")
    base = git("rev-parse", "HEAD")

    def update():
        git("commit", "-qm", "fixture", "--allow-empty")
        head = git("rev-parse", "HEAD")
        git("update-ref", "refs/pull/1842/head", head)
        (tmp_path / "api").write_text(
            json.dumps(
                [
                    1842,
                    "https://git.example.test/team/payments-api/pull/1842",
                    "team/payments-api",
                    base,
                    head,
                    "release/v2",
                    "feature/payment",
                    "team/payments-api",
                    "https://git.example.test/team/payments-api",
                    10,
                    10,
                    "open",
                ]
            )
        )
        return head

    update()
    monkeypatch.setattr(quick_tmux, "sessions", list)
    monkeypatch.setattr(quick_tmux, "enter", lambda *a: None)
    return env, git, update


def opened():
    quick.execute("open", "group/payments", "1842")
    return registry.records()[0]


def test_transport_identity_refresh_and_history(fixture, tmp_path, monkeypatch):
    _, git, update = fixture
    assert source.projects() == ["group/payments"]
    assert list(source.inbox()) == [("team/payments-api", "1842")]
    assert not (source.sandbox() / ".reviews").exists()
    before = git("show-ref")
    r = opened()
    assert r.name == "1842-payments-api" and r.head == git("rev-parse", "HEAD")
    assert before == git("show-ref") and not git("status", "--porcelain")
    assert (r.root / "payments-api").resolve() == r.tree
    assert r.head in (r.root / "AGENTS.md").read_text()
    for file in ("AGENTS.md", "CLAUDE.md"):
        assert PUBLICATION in (r.root / file).read_text()
    assert json.loads((r.root / ".manifest.json").read_text())["quick_review"]["base"] == r.base
    assert source.git(r.tree, "rev-parse", "--abbrev-ref", "HEAD") == r.head_branch
    assert opened().root == r.root
    monkeypatch.setenv("ORCAN_NAMED_INSTANCE", "other")
    assert registry.records() == [] and opened().root != r.root
    monkeypatch.setenv("ORCAN_NAMED_INSTANCE", "alpha")
    extra = source.sandbox() / "extra"
    extra.mkdir()
    source.git(extra, "init", "--template=")
    quick.execute("add", r.name, "extra")
    assert (r.root / "extra").resolve() == extra
    (r.tree / "keep").write_text("private")
    new = update()
    result = quick.execute("check", r.name)
    assert (
        result["changed"] == "updated" and result["latest_head"] == new and result["head"] == r.head
    )
    assert any(
        i.source == "quick_review" and i.reference == r.head
        for i in attention.snapshot().rows(False)
    )
    with pytest.raises(source.Refused):
        quick.execute("refresh", r.name)
    with pytest.raises(source.Refused, match="Local changes"):
        quick.execute("refresh", r.name, confirm=True)
    assert (r.tree / "keep").read_text() == "private"
    (r.tree / "keep").unlink()
    quick.execute("refresh", r.name, confirm=True)
    current = registry.records()[0]
    assert current.tree == r.tree and current.root == r.root and r.tree.is_dir()
    assert current.previous == r.head and current.head == new
    assert quick.execute("compare", r.name)["added_commits"] == 1
    assert (current.root / "extra").resolve() == extra
    assert any(i.reference == new for i in attention.snapshot(history=True).rows(True))
    monkeypatch.setenv("ORCAN_WORKSPACE_ROOT", str(current.root))
    cfg = registry.with_reviews({}, current.key)
    assert project_runtime.resolve_project(cfg, current.tree).workspace == r.name
    monkeypatch.setattr(
        attention_resources.attention_tmux,
        "tmux",
        lambda *a, **kw: f"1\t%1\t42\t0\t{r.name}\t{current.root}",
    )
    assert attention_resources.assignments(set())[42][2:] == (r.name, str(current.root))


def test_archive_guards_and_restore(fixture, tmp_path, monkeypatch):
    r = opened()
    with pytest.raises(source.Refused, match="confirm"):
        quick.execute("archive", r.name)
    quick.execute("suspend", r.name)
    monkeypatch.setattr(quick_tmux, "sessions", lambda: [("$1", "renamed", r.key, str(r.root))])
    with pytest.raises(source.Refused):
        quick.execute("archive", r.name, confirm=True)
    monkeypatch.setattr(quick_tmux, "sessions", list)
    quick.execute("archive", r.name, confirm=True)
    with pytest.raises(source.Refused):
        quick.execute("cleanup", r.name)
    for name in ("ignored", "untracked"):
        path = r.tree / name
        path.write_text("work")
        with pytest.raises(source.Refused):
            quick.execute("cleanup", r.name, confirm=True)
        assert path.is_file()
        path.unlink()
    with (
        project_runtime.workspace_lease(
            quick.RUNTIME_ROOT / "quick-reviews", project_runtime.workspace_id(r.name)
        ),
        pytest.raises(BlockingIOError),
    ):
        quick.execute("cleanup", r.name, confirm=True)
    job = tmp_path / "proc/123"
    (job / "fd").mkdir(parents=True)
    (job / "cwd").symlink_to(r.tree)
    with pytest.raises(source.Refused, match="in use"):
        quick.execute("cleanup", r.name, confirm=True)
    (job / "cwd").unlink()
    quick.execute("cleanup", r.name, confirm=True)
    assert not r.tree.exists() and r.root.exists()
    (tmp_path / "api").unlink()
    quick.execute("resume", r.name)
    assert registry.records()[0].head == r.head
    assert not project_runtime.clean_removed_workspaces({}, quick.RUNTIME_ROOT)


def test_refuse_modified_head(fixture):
    r = opened()
    source.git(
        r.tree,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=t@example.test",
        "commit",
        "-qm",
        "local",
        "--allow-empty",
    )
    quick.execute("archive", r.name, confirm=True)
    with pytest.raises(source.Refused, match="Local HEAD"):
        quick.execute("cleanup", r.name, confirm=True)
    assert r.tree.exists()


def test_refuse_unsafe_data_and_changed_ref(fixture, tmp_path):
    env, git, _ = fixture
    for value in (
        "0",
        "../../x",
        "1;echo",
        "https://other.invalid/team/payments-api/pull/1842",
        "https://git.example.test/team/wrong/pull/1842",
    ):
        with pytest.raises(source.Refused):
            quick.execute("open", "group/payments", value)
    git("update-ref", "refs/pull/1842/head", "HEAD~1")
    with pytest.raises(source.Refused, match="changed"):
        opened()
    assert not registry.records()
    git("remote", "set-url", "origin", "https://sentinel@git.example.test/team/payments-api")
    result = subprocess.run(
        [CLI, "open", "group/payments", "1842"], capture_output=True, env=env, check=False
    )
    assert result.returncode and b"sentinel" not in result.stdout + result.stderr
    (source.sandbox() / "link").symlink_to(tmp_path)
    assert "link" not in source.projects()
    with pytest.raises(source.Refused):
        source.project("link")
    with pytest.raises(source.Refused):
        source.project("../sandbox")


@pytest.mark.skipif(not shutil.which("tmux"), reason="needs tmux")
@pytest.mark.parametrize("width,height", [(80, 24), (120, 30)])
def test_private_popup(fixture, tmp_path, width, height):
    env, _, _ = fixture
    del env["TMUX"]
    if width == 80:
        api = tmp_path / "api"
        metadata = json.loads(api.read_text())
        metadata[7:10] = ["author/fork", "https://git.example.test/author/fork", 11]
        api.write_text(json.dumps(metadata))
    clients = []
    with tempfile.TemporaryDirectory(dir="/tmp") as sockets:
        sock = sockets + "/t"
        cmd = ["tmux", "-S", sock, "-f", "/dev/null"]

        def tmux(*args):
            return subprocess.check_output([*cmd, *args], text=True, env=env, timeout=5).strip()

        def attach(name):
            master, slave = pty.openpty()
            termios.tcsetwinsize(slave, (height, width))
            proc = subprocess.Popen(
                [*cmd, "attach", "-t", name], env=env, stdin=slave, stdout=slave, stderr=slave
            )
            os.close(slave)
            clients.append((proc, master))
            return master

        class Screen(pyte.Screen):
            def report_device_status(self, *args, **kwargs):
                pass

        screen = Screen(width, height)
        stream = pyte.ByteStream(screen)

        def expect(text, keys=b"", *, absent=""):
            if keys:
                os.write(fd, keys)
            end = time.monotonic() + 7
            while time.monotonic() < end:
                if select.select([fd], [], [], 0.1)[0]:
                    stream.feed(os.read(fd, 65536))
                    display = "\n".join(screen.display)
                    if text in display and (not absent or absent not in display):
                        return
            pytest.fail(f"{text!r} missing on private PTY {screen.display!r}")

        tmux(
            "source-file",
            str(CONF / "options.conf"),
            ";",
            "source-file",
            str(CONF / "keybindings.conf"),
            ";",
            "new-session",
            "-ds",
            "home",
            "-c",
            str(tmp_path),
            "echo Ready; sleep 60",
        )
        try:
            tmux("new-session", "-ds", "second", "-c", str(tmp_path), "sleep 60")
            attach("second")
            tmux("set-option", "-g", "default-command", "echo ReviewReady; sleep 60")
            fd = attach("home")
            expect("Ready")
            tools = Path(env["PATH"].split(":")[0])
            stub = tools / "orcan-workspaces"
            stub.write_text(
                (BIN / "orcan-workspaces")
                .read_text()
                .replace('"/usr/local/lib"', repr(str(BIN.parent / "lib")))
            )
            config = Path(env["ORCAN_CONFIG"])
            initial = json.loads(config.read_text())

            def configure(*names):
                config.write_text(
                    json.dumps(
                        {
                            **initial,
                            "workspaces": [{"name": n, "root": str(tmp_path / n)} for n in names],
                        }
                    )
                )

            configure("second", "home", "planned")
            for name in ("home", "second"):
                tmux("set-environment", "-t", name, "ORCAN_WORKSPACE_NAME", name)
                tmux("set-environment", "-t", name, "ORCAN_WORKSPACE_ROOT", str(tmp_path / name))
            stub.chmod(0o700)
            assert shutil.which("orcan-workspaces", path=env["PATH"]) == str(stub)
            menu = tools / "session-switch.sh"
            menu.write_text(
                (CONF / "scripts/session-switch.sh")
                .read_text()
                .replace("/etc/tmux/scripts/session-switch.sh", str(menu))
            )
            menu.chmod(0o700)
            tmux("set-option", "-g", "popup-border-lines", "rounded")
            tmux("bind-key", "w", "run-shell", f"{menu} #{{q:client_name}}")
            home_id = tmux("display", "-p", "-t", "home:", "#{window_id}")
            tmux("set", "-g", "@orcan_valid", str(int(time.time()) + 120))
            tmux("set", "-g", "@orcan_tabs_working", f"|{home_id}|")
            expect("second  (live)", b"\x00w")
            listing = "\n".join(screen.display)
            assert (
                listing.index("planned  (new)")
                < listing.index("> home  (current)")
                < listing.index("second  (live)")
            )
            assert "Reviews" not in listing
            assert "> home  (current) [Run]" in listing and listing.count("[Run]") == 1
            expect("Enter apply", b"/")
            expect("Ready", b"cancel\x1b", absent="╭")
            expect("Search names", b"\x00w")
            expect("Enter apply", b"/")
            expect("No matches", b"'; $(touch BAD) #{session_name} [*]\r")
            expect("Enter apply", b"/")
            expect("planned  (new)", b"LANn\r")
            assert "second  (live)" not in str(screen.display)
            brief = tmp_path / "planned/.orcan/session-brief.md"
            brief.parent.mkdir(parents=True)
            brief.write_text("Project: Planned\nNext: #{session_name} $(touch BAD)\nPRIVATE_BODY")
            expect("Preview only", b"i")
            expect("Next: #{session_name} $(touch BAD)", b"1")
            assert "PRIVATE_BODY" not in str(screen.display) and not (tmp_path / "BAD").exists()
            assert not (tmp_path / "selected").exists()
            expect("Ready", b"\x1b", absent="╭")
            expect("Preview Project / Next", b"\x00w")
            expect("Preview only", b"i")
            brief.parent.parent.rename(tmp_path / "original")
            brief.parent.mkdir(parents=True)
            brief.write_text("Project: REPLACED")
            expect("Target unavailable", b"1")
            assert "REPLACED" not in str(screen.display)
            expect("Ready", b"\r", absent="╭")
            home = tmp_path / "home"
            home.mkdir(exist_ok=True)
            home.chmod(0o775)
            expect("Preview Project / Next", b"\x00w")
            expect("Preview only", b"i")
            expect("No safe current brief", b"2")
            expect("Ready", b"\r", absent="╭")
            (home / ".orcan").mkdir()
            (home / ".orcan/session-brief.md").write_text("Project: Live\nNext: Stay here")
            expect("Preview Project / Next", b"\x00w")
            expect("Preview only", b"i")
            expect("Next: Stay here", b"2")
            expect("Ready", b"\r", absent="╭")
            expect("Preview Project / Next", b"\x00w")
            opener = tools / "cursor-tmux-workspace-attach"
            opener.write_text(
                '#!/bin/sh\nprintf "%s\\n" "$ORCAN_TMUX_SWITCH_CLIENT" "$@" > "$HOME/selected"\n'
            )
            opener.chmod(0o700)
            os.write(fd, b"1")
            expect("Ready", absent="Workspace sessions")
            for _ in range(60):
                if (tmp_path / "selected").exists():
                    break
                time.sleep(0.05)
            assert (tmp_path / "selected").read_text().splitlines() == [
                tmux("list-clients", "-t", "home", "-F", "#{client_name}"),
                "planned",
                str(tmp_path / "planned"),
                "planned",
            ]
            expect("group/payments", b"\x00R")
            if width == 120:
                expect("PR number", b"pay\r")
            os.write(fd, b"https://git.example.test/team/payments-api/pull/1842\r")

            def switched(name):
                for _ in range(100):
                    actual = set(
                        tmux("list-clients", "-F", "#{client_pid} #{session_name}").splitlines()
                    )
                    if actual == {f"{clients[0][0].pid} second", f"{clients[1][0].pid} {name}"}:
                        return
                    time.sleep(0.04)
                pytest.fail(f"client mismatch {actual}")

            switched("1842-payments-api")
            expect("ReviewReady")
            r = registry.records()[0]
            assert tmux("list-windows", "-t", r.name, "-F", "#{window_name}").splitlines() == [
                "assistant",
                "coder",
                "reviewer",
            ]
            os.write(fd, b"\x00L")
            switched("home")
            assert tmux("has-session", "-t", r.name) == ""
            os.write(fd, b"\x00L")
            switched(r.name)
            tmux("rename-session", "-t", r.name, "moved")
            tmux(
                "switch-client",
                "-c",
                tmux("list-clients", "-t", "moved", "-F", "#{client_name}"),
                "-t",
                "home",
            )
            switched("home")
            expect("Ready")
            # Reopen an older review last. Session age and name both disagree
            # with reservation order, even after the newer session was renamed.
            older = "a" * 64
            folder = registry.registry() / older
            folder.mkdir(mode=0o700)
            registry.write(folder / "name", "100-older")
            os.utime(folder / "name", (100, 100))
            tmux(
                "new-session",
                "-ds",
                "aaa",
                "-e",
                "ORCAN_QUICK_REVIEW=" + older,
                "-e",
                "ORCAN_WORKSPACE_NAME=100-older",
                "sleep 60",
            )
            review_ids = tmux("list-windows", "-t", "moved", "-F", "#{window_id}").splitlines()
            tmux("set", "-g", "@orcan_tabs_permission_requested", f"|{review_ids[1]}|")
            tmux("set", "-g", "@orcan_tabs_turn_ended", f"|{review_ids[0]}|")
            expect("100-older  (live)", b"\x00w")
            listing = "\n".join(screen.display)
            assert (
                listing.index("planned  (new)")
                < listing.index("Reviews")
                < listing.index(r.name)
                < listing.index("100-older")
            )
            assert r.name + "  (live) [Ask]" in listing
            expect("Enter apply", b"/")
            expect("Reviews", b"PayMENts\r")
            assert "100-older" not in str(screen.display)
            review_info = r.root / ".orcan"
            review_info.mkdir(exist_ok=True)
            (review_info / "session-brief.md").write_text(
                "Project: Review\nNext: Verify pins\nSECRET"
            )
            expect("Preview only", b"i")
            expect("Next: Verify pins", b"1")
            assert "SECRET" not in str(screen.display)
            switched("home")
            expect("Ready", b"\x1b", absent="╭")
            expect("Reviews", b"\x00w")
            if width == 80:
                os.write(fd, b"4")
            else:
                os.write(fd, b"\x1b")
                expect("Ready", absent="Workspace sessions")
                configure("second", "home", *(f"planned{n}" for n in range(height - 10)))
                expect("Next page", b"\x00w")
                expect("Preview only", b"i")
                expect("Reviews", b"n")
                expect("Return to switching", b"p")
                expect("Workspace sessions", b"i")
                expect("Reviews", b"n")
                assert "Previous page" in "\n".join(screen.display)
                os.write(fd, b"1")
            switched("moved")
            expect("ReviewReady")
            tmux("kill-session", "-t", "aaa")
            (folder / "name").unlink()
            folder.rmdir()
            configure("second", "home", "planned")
            expect("(current)", b"\x00w")
            assert "> " + r.name + "  (current)" in "\n".join(screen.display)
            os.write(fd, b"\x1b")
            expect("ReviewReady")
            tmux(
                "switch-client",
                "-c",
                tmux("list-clients", "-t", "moved", "-F", "#{client_name}"),
                "-t",
                "home",
            )
            switched("home")
            expect("Ready")
            expect("Quick Review", b"\x00R")
            (tmp_path / "lifecycle").write_text(json.dumps(pr_metadata(r)))
            expect("Lifecycle", b"\x0c")
            expect("live", b"payments")
            assert not (tmp_path / "queries").exists()
            expect("Main PR: merged", b"\x10")
            expect("Cleanup ~", b"\x04")
            expect("Branch feature/payment", b"\r")
            expect("Esc cancels", b"a")
            expect("Lifecycle", b"\x1b")
            assert registry.lookup(r.key) == r
            expect("Quick Review", b"\x1b")
            switched("home")
            expect("context before resume", b"\t")
            expect("Filter: payments", b"payments")
            expect("V resume context", b"\x07")
            info = r.root / ".orcan"
            info.mkdir(exist_ok=True)
            (info / "session-brief.md").write_text(
                "Project: Checkout\nNext: " + "é" * 175 + "\nBODY_SECRET"
            )
            expect("Brief Project: Checkout", b"v")
            if width == 80:
                expect("Local snapshot only", b"\x1b[6~")
                expect("Full review: no reviewed pair", b"\x1b[5~")
            marker = r.folder / "reviewed.json"
            requests = tmp_path / "context-queries"
            assert not marker.exists() and not requests.exists()
            expect("PR unavailable", b"g")
            (tmp_path / "context-api").write_text(
                json.dumps(
                    [
                        int(r.pr),
                        f"https://{r.host}/{r.repo}/pull/{r.pr}",
                        r.base_repo_id,
                        r.base,
                        r.base_branch,
                        r.head_repo_id,
                        r.head,
                        r.head_branch,
                        "Synthetic title",
                        "description " * 55,
                    ]
                )
            )
            expect("Synthetic title", b"g")
            if "Esc local" not in "\n".join(screen.display):
                expect("Esc local")
            assert requests.read_text().splitlines() == ["request", "request"]
            expect("Resume context", b"\x1b")
            expect("Mark reviewed locally?", b"m")
            if "Esc cancels" not in "\n".join(screen.display):
                expect("Esc cancels")
            assert "Base branch release/v2" in "\n".join(screen.display)
            assert r.base in "\n".join(screen.display) and r.head in "\n".join(screen.display)
            expect("Resume context", b"\x1b")
            assert not marker.exists()
            expect("Mark reviewed locally?", b"m")
            record = r.folder / "review.json"
            original = record.read_text()
            changed = {"head": r.base} if width == 80 else {"base_branch": "another-base"}
            registry.write(record, json.dumps({**json.loads(original), **changed}))
            expect("Review changed", b"Y")
            registry.write(record, original)
            assert not marker.exists()
            expect("V resume context", b"\x07")
            expect("Resume context", b"v")
            expect("Mark reviewed locally?", b"m")
            pin = "refs/quick/pins/" + r.head
            source.git(r.store, "update-ref", pin, r.base, r.head)
            expect("Missing or mismatched Git pins", b"Y")
            assert not marker.exists()
            expect("V resume context", b"\x07")
            expect("Full review: missing or mismatched Git pins", b"v")
            source.git(r.store, "update-ref", pin, r.head, r.base)
            expect("Full review: no reviewed pair", b"r")
            expect("Mark reviewed locally?", b"m")
            expect("Marked locally", b"Y")
            assert json.loads(marker.read_text())["head"] == r.head
            expect("Incremental review", b"r")
            expect("Filter: payments", b"\x1b")
            switched("home")
            expect("[History]", b"\t")
            expect("load review requests", b"\t")
            expect("team/payments-api #1842", b"\r")
            expect("group/payments", b"\t")
            expect("active", b"\t")
            expect("Branch feature/payment", b"\x07")
            expect("Disk space", b"i")
            expect("active", b"\x1b")
            expect("Branch feature/payment", b"\x07")
            other_pr = second_project(tmp_path)
            expect("Add sandbox project", b"+")
            expect("Committed files only", b"tools\r")
            expect("Enter a PR number", b"\x1bOB")
            expect("PR number or URL:", b"\r")
            expect("active", b"\x1b")
            assert not registry.lookup(r.key).private
            expect("Prev", b"\x07")
            expect("Add sandbox project", b"+")
            expect("Committed files only", b"tools\r")
            if width == 80:
                expect("Enter a PR number", b"\x1bOB")
                expect("PR number or URL:", b"\r")
                expect("Added tools-pr-1842", other_pr[1].encode() + b"\r")
            else:
                expect("Added tools-wt", b"\r")
            expect("Prev", b"\x07")
            expect("Add sandbox project", b"+")
            expect("Committed files only", b"tools\r")
            expect("Edits change the original", b"\x1bOB\x1bOB")
            expect("Added tools  SHARED", b"\r")
            expect("Prev", b"\x07")
            expect("SHARED mount", b"p")
            expect("Another PR" if width == 80 else "New worktree", b"tools-")
            expect("active", b"\x1b")
            switched("home")
            expect("Prev", b"\x07")
            expect("Esc cancels", b"a")
            expect("active", b"\x1b")
            assert registry.lookup(r.key).status == "active"
            expect("Prev", b"\x07")
            expect("Esc cancels", b"x")
            expect("active", b"\x1b")
            assert r.tree.is_dir()
            expect("Prev", b"\x07")
            expect("PERMANENT DELETE", b"z")
            expect("active", b"\x1b")
            assert r.tree.exists()
            expect("Prev", b"\x07")
            expect("current", b"c")
            os.write(fd, b"\r")
            switched("moved")
            expect("ReviewReady")
            assert len(registry.records()) == 1
            for name in ("home", "second"):
                tmux("set-environment", "-ut", name, "ORCAN_WORKSPACE_NAME")
                tmux("set-environment", "-ut", name, "ORCAN_WORKSPACE_ROOT")
            # Reconcile may prune unconfigured workspaces, but never a renamed review.
            stub = Path(env["PATH"].split(":")[0]) / "orcan-workspaces"
            stub.write_text("#!/bin/sh\nexit 0\n")
            stub.chmod(0o700)
            assert shutil.which("orcan-workspaces", path=env["PATH"]) == str(stub)
            transport = dict(env, TMUX=sock + ",1,1", TMUX_CONF="/dev/null")
            subprocess.run(
                [BIN / "orcan-tmux-reconcile-sessions", "--prune-orphans"],
                cwd=tmp_path,
                env=transport,
                check=True,
                timeout=8,
                capture_output=True,
            )
            switched("moved")
            tmux(
                "switch-client",
                "-c",
                tmux("list-clients", "-t", "moved", "-F", "#{client_name}"),
                "-t",
                "home",
            )
            switched("home")
            expect("Ready")
            run = private_push_transport(env, tmp_path)
            remote = tmp_path / ("fork.git" if width == 80 else "base.git")
            run(remote, "update-ref", "refs/heads/feature/payment", r.head)
            link = r.root / "payments-api"
            (link / "fix").write_text("private change")
            run(link, "add", "fix")
            run(link, "commit", "-qm", "test edit")
            tip = run(link, "rev-parse", "HEAD")
            tmux("kill-session", "-t", "moved")
            private = dict(env, TMUX=sock + ",1,1")
            with subprocess.Popen(
                [CLI, "resume", r.name], env=private, stdout=subprocess.PIPE
            ) as a:
                subprocess.run(
                    [CLI, "resume", r.name], env=private, check=True, capture_output=True, timeout=8
                )
                assert a.wait(8) == 0
            assert tmux("list-sessions", "-F", "#{session_name}").splitlines().count(r.name) == 1
            assert registry.records()[0].tree == r.tree
            run(link, "push")
            assert run(remote, "rev-parse", "refs/heads/feature/payment") == tip
            switched("home")
            tmux("kill-session", "-t", r.name)
            # Redirect the runtime lease and process inventory only in this test client.
            driver = tmp_path / "delete.py"
            driver.write_text(f"""import sys
from pathlib import Path
sys.path.insert(0,{str(BIN.parent / "lib")!r})
from orcan import quick_review as q
q.RUNTIME_ROOT=Path({str(quick.RUNTIME_ROOT)!r})
scan=q.idle_tree
q.idle_tree=lambda folder:scan(folder, Path({str(tmp_path / "proc")!r}))
sys.exit(q.main())
""")
            binding = next(
                line
                for line in (CONF / "keybindings.conf").read_text().splitlines()
                if line.startswith("bind R ")
            )
            assert "orcan-quick-review --popup" in binding
            local = tmp_path / "delete.conf"
            local.write_text(
                binding.replace("orcan-quick-review", f"/usr/bin/python3 -IBS {driver}") + "\n"
            )
            tmux("source-file", str(local))
            (r.tree / "ignored").write_text("dirty")
            phrase = "DELETE " + r.name
            expect("Quick Review", b"\x00R")
            expect("active", b"\t")
            expect("Prev", b"\x07")
            expect(phrase, b"z")
            expect("Deleted " + r.name, phrase.encode() + b"\r")
            assert not r.folder.exists()
            switched("home")
        finally:
            tmux("kill-server")
            for proc, master in clients:
                os.close(master)
                proc.wait(5)


def test_wrapper_and_retained_runtime(fixture, monkeypatch):
    import sys

    env, _, _ = fixture
    r = opened()
    binary = Path(env["PATH"].split(":")[0]) / "uv"
    binary.write_text('#!/bin/bash\necho "$UV_PROJECT_ENVIRONMENT"\n')
    binary.chmod(0o700)
    driver = """
import sys,runpy
from pathlib import Path
from orcan import project_runtime
project_runtime.RUNTIME_ROOT=Path(sys.argv[2])
main=runpy.run_path(sys.argv[1])["main"]
sys.argv=["uv","--version"]
sys.exit(main())
"""
    result = subprocess.check_output(
        [sys.executable, "-c", driver, BIN / "orcan-python-tool", quick.RUNTIME_ROOT],
        text=True,
        cwd=r.tree,
        timeout=10,
        env={
            **env,
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONPATH": str(BIN.parent / "lib"),
            "ORCAN_QUICK_REVIEW": r.key,
            "ORCAN_WORKSPACE_NAME": r.name,
            "ORCAN_WORKSPACE_ROOT": str(r.root),
        },
    )
    target = (
        quick.RUNTIME_ROOT
        / "quick-reviews"
        / project_runtime.Project(r.name, r.tree, r.tree).runtime_path
    )
    assert result.strip() == str(target / "python/venv")
    assert project_runtime.clean_removed_workspaces({}, quick.RUNTIME_ROOT) == []
    assert target.exists()


def test_default_instance_collision_rename_and_tamper(fixture, monkeypatch):
    monkeypatch.delenv("ORCAN_NAMED_INSTANCE")
    monkeypatch.setattr(quick_tmux, "sessions", lambda: [("$7", "1842-payments-api", "", "")])
    r = opened()
    assert r.name.startswith("1842-payments-api-") and r.folder.parent.name == "default"
    source.project("group/payments").rename(source.sandbox() / "renamed")
    assert quick.execute("open", "renamed", "1842")["name"] == r.name
    link = r.root / "payments-api"
    link.unlink()
    link.symlink_to(source.sandbox())
    with pytest.raises(source.Refused, match="link"):
        quick.execute("resume", r.name)
    (r.folder / "review.json").unlink()
    (r.folder / "review.json").symlink_to(r.root / "AGENTS.md")
    with pytest.raises(OSError):
        registry.lookup(r.key)


def test_api_wrong_identity_and_rollback(fixture, tmp_path, monkeypatch):
    _, _, update = fixture
    r = opened()
    update()
    from orcan import quick_refresh

    monkeypatch.setattr(quick_refresh, "advance", lambda *args: (_ for _ in ()).throw(OSError()))
    with pytest.raises(OSError):
        quick.execute("refresh", r.name, confirm=True)
    assert registry.records() == [r]
    (tmp_path / "api").write_text(
        json.dumps(
            [1842, "https://other.invalid/team/payments-api/pull/1842", r.repo, r.base, r.head]
        )
    )
    with pytest.raises(source.Refused):
        quick.execute("check", r.name)
    assert registry.records()[0].unavailable


def test_storage_audit_scopes_reviews(fixture, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "plugins/redis/src"))
    from orcan_executor import storage_audit, storage_plan

    monkeypatch.setattr(storage_audit, "RUNTIME", quick.RUNTIME_ROOT)
    monkeypatch.setattr(project_runtime, "tmux_workspace_ids", lambda **kwargs: set())
    r = opened()
    folder = (
        quick.RUNTIME_ROOT
        / "quick-reviews"
        / project_runtime.Project(r.name, r.tree, r.tree).runtime_path
    )
    folder.mkdir(parents=True)
    (folder / "artifact").write_bytes(b"x" * 8192)
    assert storage_audit.audit(category="quick_reviews")["unique_bytes"] > 0
    assert (
        storage_audit.audit(category="project_runtime")["largest_runtimes"][0]["workspace"]
        == r.name
    )
    assert storage_plan.plan()["potential_bytes"] == 0
    monkeypatch.setenv("ORCAN_NAMED_INSTANCE", "other")
    assert "quick_reviews" not in storage_audit.roots()


def test_linked_source_and_github_host(fixture, monkeypatch):
    _, git, _ = fixture
    monkeypatch.delenv("GH_HOST")
    git("remote", "set-url", "origin", "https://github.com/Team/payments-api.git")
    linked = source.sandbox() / "payments-linked"
    git("worktree", "add", "--detach", str(linked), "HEAD")
    assert source.origin(linked.name) == "team/payments-api"
    assert (
        source.number("team/payments-api", "https://github.com/Team/payments-api/pull/42/") == "42"
    )
    monkeypatch.setenv("GH_HOST", "git.example.test")
    with pytest.raises(source.Refused):
        source.origin(linked.name)


def test_cleanup_rejects_hidden_local_changes(fixture):
    r = opened()
    quick.execute("archive", r.name, confirm=True)
    source.git(r.tree, "update-index", "--assume-unchanged", "pyproject.toml")
    (r.tree / "pyproject.toml").write_text("local")
    with pytest.raises(source.Refused):
        quick.execute("cleanup", r.name, confirm=True)
    assert (r.tree / "pyproject.toml").read_text() == "local"


def history(fixture, tmp_path, *, side):
    env, git, _ = fixture
    # Build many commits cheaply without relying on any preexisting branch.
    lines = []

    def add(ref, mark, parent=0, merge=0):
        lines.extend(
            [
                f"commit refs/heads/{ref}",
                f"mark :{mark}",
                f"committer Test <test@example.test> {1710000000 + mark} +0000",
                "data 3",
                "msg",
            ]
        )
        if parent:
            lines.append(f"from :{parent}")
        if merge:
            lines.append(f"merge :{merge}")
        lines.append("")

    for n in range(1, 501):
        add("release/v2", n, n - 1)
    for n in range(501, 546):
        add("feature", n, 498 if n == 501 and side else n - 1 if n != 501 else 461)
    if side:
        # The short first-parent route already reaches a common ancestor at
        # depth 8. The long second parent must still force deepening.
        add("feature", 546, 499, 545)
    subprocess.run(
        ["/usr/bin/git", "fast-import", "--quiet"],
        input="\n".join(lines) + "\n",
        env=env,
        cwd=source.project("group/payments"),
        text=True,
        check=True,
    )
    base = git("rev-parse", "release/v2")
    head = git("rev-parse", "feature")
    git("update-ref", "refs/pull/1842/head", head)
    api = tmp_path / "api"
    row = json.loads(api.read_text())
    row[3:5] = [base, head]
    api.write_text(json.dumps(row))
    return base, head


@pytest.mark.parametrize("side", [True, False])
def test_bounded_git_history(fixture, tmp_path, side):
    _, git, _ = fixture
    base, head = history(fixture, tmp_path, side=side)
    original = git("show-ref")
    r = opened()
    assert (r.base, r.head) == (base, head)
    assert git("show-ref") == original
    assert (tmp_path / "depths").read_text().splitlines() == [
        "--depth=8",
        "--depth=32",
        "--depth=128",
    ]
    assert source.git(r.store, "merge-base", base, head) == git("merge-base", base, head)
    for interval in (f"{base}..{head}", f"{head}..{base}"):
        assert set(source.git(r.store, "rev-list", interval).splitlines()) == set(
            git("rev-list", interval).splitlines()
        )
    assert int(source.git(r.store, "rev-list", "--all", "--count")) < 250
    assert set(source.git(r.store, "for-each-ref", "--format=%(refname)").splitlines()) == {
        f"refs/quick/pins/{sha}" for sha in (base, head)
    } | {"refs/heads/feature/payment", "refs/remotes/origin/feature/payment"}
    assert not (r.store / "objects/info/alternates").exists()
    assert r.base_branch == "release/v2" and r.head_branch == "feature/payment"
    old = git("rev-parse", "release/v2~400")
    with pytest.raises(source.Refused):
        source.git(r.store, "cat-file", "-t", old)
    git("switch", "-q", "feature")
    git("commit", "-qm", "next", "--allow-empty")
    new = git("rev-parse", "feature")
    git("update-ref", "refs/pull/1842/head", new)
    row = json.loads((tmp_path / "api").read_text())
    row[4] = new
    (tmp_path / "api").write_text(json.dumps(row))
    quick.execute("refresh", r.name, confirm=True)
    assert quick.execute("compare", r.name)["added_commits"] == 1
    assert source.git(r.tree, "rev-parse", "HEAD") == new
    assert set(source.git(r.store, "rev-list", f"{base}..{new}").splitlines()) == set(
        git("rev-list", f"{base}..{new}").splitlines()
    )


def test_history_limit_refuses_partial_merge(fixture, tmp_path, monkeypatch):
    history(fixture, tmp_path, side=True)
    monkeypatch.setattr(source, "DEPTHS", (8,))
    with pytest.raises(source.Refused, match="complete PR history"):
        opened()
    assert not registry.records()
    assert (tmp_path / "depths").read_text() == "--depth=8\n"


def snapshot_files(folder):
    def metadata(path):
        st = path.lstat()
        return st.st_ino, st.st_size, st.st_mtime_ns, st.st_mode

    return {path: metadata(path) for path in [folder, *folder.rglob("*")]}


real_sessions = quick_tmux.sessions
real_enter = quick_tmux.enter


@pytest.mark.skipif(not shutil.which("tmux"), reason="needs tmux")
def test_only_selected_review_changes(fixture, tmp_path, monkeypatch):
    env, git, update = fixture
    monkeypatch.setattr(quick_tmux, "sessions", real_sessions)
    monkeypatch.setattr(quick_tmux, "enter", real_enter)
    normal = tmp_path / "normal"
    normal.mkdir()
    (normal / ".manifest.json").write_text("{}")
    config = Path(env["ORCAN_CONFIG"])
    config.write_text(json.dumps({"workspaces": [{"name": "normal", "root": str(normal)}]}))
    row = json.loads((tmp_path / "api").read_text())
    row[:2] = [1843, "https://git.example.test/team/payments-api/pull/1843"]
    (tmp_path / "other").write_text(json.dumps(row))
    git("update-ref", "refs/pull/1843/head", row[4])
    with tempfile.TemporaryDirectory(dir="/tmp") as sockets:
        sock = sockets + "/t"
        monkeypatch.setenv("TMUX", sock + ",1,1")

        def tmux(*args):
            return subprocess.check_output(
                ["tmux", "-S", sock, "-f", "/dev/null", *args],
                text=True,
                cwd=tmp_path,
                env=env,
                timeout=5,
            ).strip()

        def sessions():
            rows = tmux(
                "list-panes",
                "-a",
                "-F",
                "#{session_name} #{session_id} #{window_id} #{pane_id} #{pane_pid} #{pane_current_path}",
            )
            return sorted(x for x in rows.splitlines() if not x.startswith("1842-"))

        tmux(
            "new-session",
            "-ds",
            "normal",
            "-c",
            str(normal),
            "-e",
            "ORCAN_WORKSPACE_NAME=normal",
            "-e",
            f"ORCAN_WORKSPACE_ROOT={normal}",
            "sleep 90",
        )
        try:
            tmux("set-option", "-g", "default-command", "sleep 90")
            ordinary = snapshot_files(normal)
            quick.execute("open", "group/payments", "1843")
            other = registry.records()[0]
            other_before = snapshot_files(other.folder)
            panes = sessions()
            assert len(panes) == 2
            with registry.locked(other.folder):
                quick.execute("open", "group/payments", "1842")
                r = registry.find("1842-payments-api")
                quick.execute("resume", r.name)
                with pytest.raises(source.Refused, match="Close"):
                    quick.execute("archive", r.key, confirm=True)
                assert snapshot_files(other.folder) == other_before
                assert sessions() == panes
                # A corrupt neighbor must not block opening, refreshing or cleanup.
                (other.folder / "review.json").write_text("{")
                damaged = snapshot_files(other.folder)
                assert registry.records() == [registry.lookup(r.key)]
                quick.execute("resume", r.name)
                quick.execute("open", "group/payments", "1842")
                tmux("kill-session", "-t", r.name)
                update()
                quick.execute("refresh", r.name, confirm=True)
                current = registry.lookup(r.key)
                with pytest.raises(source.Refused, match="changed"):
                    quick.execute("archive", r.key, confirm=True, expected=r)
                quick.execute("archive", r.key, confirm=True)
                quick.execute("cleanup", r.key, confirm=True)
                assert not current.tree.exists() and current.tree == r.tree
                assert sessions() == panes
                assert snapshot_files(other.folder) == damaged
                assert snapshot_files(normal) == ordinary
            with pytest.raises(ValueError):
                quick.execute("open", "group/payments", "1843")
            assert snapshot_files(other.folder) == damaged
        finally:
            tmux("kill-server")


def test_ambiguous_remote_or_untrusted_branch(fixture, tmp_path):
    _, git, _ = fixture
    git("worktree", "add", "--detach", str(source.sandbox() / "duplicate"), "HEAD")
    with pytest.raises(source.Refused, match="Multiple"):
        source.matching_project("https://git.example.test/team/payments-api/pull/1842")
    row = json.loads((tmp_path / "api").read_text())
    row[6] = "bad\nbranch"
    (tmp_path / "api").write_text(json.dumps(row))
    with pytest.raises(source.Refused):
        opened()
    row[6] = "topic/$(touch>marker)"
    (tmp_path / "api").write_text(json.dumps(row))
    with pytest.raises(source.Refused):
        opened()


def test_rebased_short_pr_keeps_old_generation(fixture, tmp_path):
    _, git, _ = fixture
    base, head = history(fixture, tmp_path, side=False)
    r = opened()
    git("switch", "-q", "release/v2")
    git("commit", "-qm", "rebased", "--allow-empty")
    new = git("rev-parse", "HEAD")
    git("update-ref", "refs/pull/1842/head", new)
    row = json.loads((tmp_path / "api").read_text())
    row[4] = new
    (tmp_path / "api").write_text(json.dumps(row))
    assert quick.execute("check", r.name)["relation"] in ("unknown", "diverged")
    with pytest.raises(source.Refused):
        quick.execute("refresh", r.name, confirm=True)
    assert source.git(r.tree, "merge-base", base, head) == git("merge-base", base, head)
    assert source.git(r.tree, "rev-parse", "HEAD") == head


def test_refresh_across_previous_cut(fixture, tmp_path):
    _, git, _ = fixture
    base, head = history(fixture, tmp_path, side=False)
    git("switch", "-q", "release/v2")
    git("commit", "-qm", "short", "--allow-empty")
    first = git("rev-parse", "HEAD")
    row = json.loads((tmp_path / "api").read_text())
    for sha in (first, head):
        git("update-ref", "refs/pull/1842/head", sha)
        row[4] = sha
        (tmp_path / "api").write_text(json.dumps(row))
        if sha == first:
            r = opened()
        else:
            with pytest.raises(source.Refused):
                quick.execute("refresh", r.name, confirm=True)
    assert source.git(r.store, "merge-base", base, head) == git("merge-base", base, head)


def test_action_previews_and_confirmation(fixture):
    r = opened()

    class Screen:
        def __init__(self, keys):
            self.keys = iter(keys)
            self.lines = {}

        def getmaxyx(self):
            return 20, 74

        def get_wch(self):
            return next(self.keys)

        def refresh(self):
            pass

        def erase(self):
            self.lines.clear()

        def addnstr(self, y, x, text, n, style):
            self.lines[y] = text[:n]

    for keys in ("a\x1b", "ayes\r", "x\x1b", "xarchive\r"):
        screen = Screen(keys)
        quick_tmux.manage(screen, r.key)
        assert r.name in screen.lines[0] and "previous generations" in screen.lines[5]
        assert "No sessions" in screen.lines[6] and "Esc" in screen.lines[7]
        assert registry.lookup(r.key) == r
    quick_tmux.manage(Screen("aarchive\r"), r.key)
    assert registry.lookup(r.key).status == "archived" and r.tree.exists()
    screen = Screen("xcleanup\r")
    quick_tmux.manage(screen, r.key)
    assert "only this clean archived checkout" in screen.lines[4]
    assert not r.tree.exists() and r.store.exists() and r.root.exists()
    phrase = "DELETE " + r.name
    cancelled = Screen("zwrong\r")
    assert quick_tmux.manage(cancelled, r.key) == "Cancelled"
    assert cancelled.lines[6] == phrase and not cancelled.lines[7]

    class Changed(Screen):
        def get_wch(self):
            key = super().get_wch()
            if key == "\r":
                (r.root / "work").write_text("new work")
            return key

    with pytest.raises(source.Refused, match="changed"):
        quick_tmux.manage(Changed("z" + phrase + "\r"), r.key)
    assert (r.root / "work").read_text() == "new work"
    assert quick_tmux.manage(Screen("z" + phrase + "\r"), r.key) == "Deleted " + r.name
    assert not r.folder.exists()


def test_delete_with_all_generations_and_uncommitted_work(fixture, tmp_path, monkeypatch):
    env, git, update = fixture
    row = json.loads((tmp_path / "api").read_text())
    row[:2] = [1843, "https://git.example.test/team/payments-api/pull/1843"]
    (tmp_path / "other").write_text(json.dumps(row))
    git("update-ref", "refs/pull/1843/head", row[4])
    quick.execute("open", "group/payments", "1843")
    other = registry.records()[0]
    before = snapshot_files(other.folder)
    quick.execute("open", "group/payments", "1842")
    old = registry.find("1842-payments-api")
    extra = source.sandbox() / "extra"
    extra.mkdir()
    source.git(extra, "init", "--template=")
    (extra / "keep").write_text("ok")
    quick.execute("add", old.name, "extra")
    update()
    quick.execute("refresh", old.name, confirm=True)
    # Recreate an older retained generation from the pre-in-place layout.
    from dataclasses import replace

    old = replace(old, generation="e" * 16)
    source.git(old.store, "worktree", "add", "--detach", str(old.tree), old.head)
    old.prepare()
    (old.tree / "keep").write_text("old")
    r = registry.lookup(old.key)
    assert old.tree != r.tree
    source.git(
        r.tree,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=t@example.test",
        "commit",
        "-qm",
        "local",
        "--allow-empty",
    )
    for name in ("pyproject.toml", "untracked", "ignored"):
        (r.tree / name).write_text("work")
    os.link(r.tree / "ignored", old.tree / "link")
    outside = tmp_path / "external-link"
    os.link(r.tree / "ignored", outside)
    inode = outside.stat().st_ino
    assert outside.stat().st_nlink == 3
    (r.tree / "outside").symlink_to(other.folder)
    (r.root / ".history").write_text("fixture")
    external = snapshot_files(extra)
    checkout = snapshot_files(source.project("group/payments"))
    content = snapshot_files(r.folder)
    preview = json.loads(subprocess.check_output([CLI, "delete", r.name], env=env, timeout=5))
    assert "Permanent loss" in preview["warning"] and r.name in preview["confirmation"]
    assert snapshot_files(r.folder) == content
    phrase = preview["confirmation"]
    with pytest.raises(source.Refused, match="confirmation"):
        quick.execute("delete", other.key, phrase)
    with pytest.raises(source.Refused, match="confirmation"):
        quick.execute("delete", r.name, "yes")
    monkeypatch.setattr(quick_tmux, "sessions", lambda: [("$9", "renamed", r.key, str(r.root))])
    with pytest.raises(source.Refused, match="Close"):
        quick.execute("delete", r.name, phrase)
    monkeypatch.setattr(quick_tmux, "sessions", list)
    with (
        project_runtime.workspace_lease(
            quick.RUNTIME_ROOT / "quick-reviews", project_runtime.workspace_id(r.name)
        ),
        pytest.raises(BlockingIOError),
    ):
        quick.execute("delete", r.key, phrase)
    job = tmp_path / "proc/456"
    (job / "fd").mkdir(parents=True)
    (job / "cwd").symlink_to(old.tree)
    with pytest.raises(source.Refused, match="in use"):
        quick.execute("delete", r.name, phrase)
    (job / "cwd").unlink()
    assert snapshot_files(r.folder) == content
    (old.tree / "keep").write_text("newer")
    with pytest.raises(source.Refused, match="changed"):
        quick.execute("delete", r.name, phrase)
    phrase = quick.execute("delete", r.name)["confirmation"]
    assert quick.execute("delete", r.key, phrase) == {"deleted": r.name}
    assert not r.folder.exists() and registry.records() == [other]
    assert outside.stat().st_ino == inode and outside.stat().st_nlink == 1
    assert outside.read_text() == "work"
    assert snapshot_files(other.folder) == before and snapshot_files(extra) == external
    assert snapshot_files(source.project("group/payments")) == checkout


def test_delete_replaced_root_and_symlink(fixture):
    r = opened()
    folder = r.folder
    phrase = quick.execute("delete", r.name)["confirmation"]
    keep = folder.with_name("kept")
    folder.rename(keep)
    folder.symlink_to(keep)
    with pytest.raises(source.Refused):
        quick.execute("delete", r.key, phrase)
    folder.unlink()
    shutil.copytree(keep, folder, symlinks=True)
    with pytest.raises(source.Refused, match="changed"):
        quick.execute("delete", r.key, phrase)
    assert (keep / "review.json").exists() and folder.exists()


def private_push_transport(env, tmp_path):
    """Use Git's helper protocol with no installed HTTPS helper on PATH."""
    tools = Path(env["PATH"].split(":")[0])
    helper = tools / "git-remote-https"
    helper.write_text(r"""#!/bin/bash
set -eu
case "$2" in
    https://git.example.test/team/payments-api.git) target=base.git ;;
    https://git.example.test/author/fork.git) target=fork.git ;;
    https://git.example.test/author/tools-fork.git) target=second.git ;;
    *) exit 2 ;;
esac
while read -r line; do
    case "$line" in
        capabilities) printf 'connect\n\n' ;;
        "connect git-receive-pack")
            printf '\n'
            unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_INDEX_FILE
            exec /usr/bin/git receive-pack "$HOME/$target" ;;
        *) exit 3 ;;
    esac
done
""")
    helper.chmod(0o700)
    (tools / "cat").symlink_to("/usr/bin/cat")
    isolated = {
        **env,
        "PATH": str(tools),
        "GIT_EXEC_PATH": str(tools),
        "GIT_ALLOW_PROTOCOL": "https",
        "GIT_AUTHOR_NAME": "Tester",
        "GIT_COMMITTER_NAME": "Tester",
        "GIT_AUTHOR_EMAIL": "test@example.test",
        "GIT_COMMITTER_EMAIL": "test@example.test",
    }
    assert shutil.which("git-remote-https", path=isolated["PATH"]) == str(helper)
    assert subprocess.check_output(
        ["/usr/bin/git", "--exec-path"], env=isolated, text=True
    ).strip() == str(tools)
    assert (
        subprocess.check_output(
            [helper, "origin", "https://git.example.test/author/fork.git"],
            input=b"capabilities\n",
            env=isolated,
        )
        == b"connect\n\n"
    )

    def run(path, *args, ok=True):
        proc = subprocess.run(
            ["/usr/bin/git", *args],
            cwd=path,
            env=isolated,
            capture_output=True,
            timeout=12,
            check=False,
            text=True,
        )
        assert (proc.returncode == 0) == ok, proc.stderr
        return proc.stdout.strip() if ok else proc.stderr

    targets = {"base.git": "payments", "fork.git": "payments"}
    if (tmp_path / "tools-api").exists():
        targets["second.git"] = "tools"
    for target, project_name in targets.items():
        subprocess.run(
            [
                "/usr/bin/git",
                "clone",
                "-q",
                "--bare",
                "--no-local",
                "--template=",
                source.project("group/" + project_name),
                tmp_path / target,
            ],
            cwd=tmp_path,
            env=env,
            check=True,
        )
    return run


@pytest.mark.parametrize("fork", [True, False])
def test_plain_push_after_resume(fixture, tmp_path, fork):
    env, _, _ = fixture
    api = tmp_path / "api"
    row = json.loads(api.read_text())
    if fork:
        row[7:10] = ["author/fork", "https://git.example.test/author/fork", 11]
        api.write_text(json.dumps(row))
    r = opened()
    if fork:
        # Keep the fork identity while advancing the synthetic PR ref.
        _, git, _ = fixture
        git("commit", "-qm", "next", "--allow-empty")
        row[4] = git("rev-parse", "HEAD")
        git("update-ref", "refs/pull/1842/head", row[4])
        api.write_text(json.dumps(row))
        quick.execute("refresh", r.key, confirm=True)
        assert registry.lookup(r.key).tree == r.tree
        r = registry.lookup(r.key)
    base = tmp_path / "base.git"
    remote = tmp_path / ("fork.git" if fork else "base.git")
    run = private_push_transport(env, tmp_path)
    ref = "refs/heads/" + r.head_branch
    run(base, "update-ref", "refs/heads/release/v2", r.base)
    run(remote, "update-ref", ref, r.head)
    original = snapshot_files(source.project("group/payments"))

    def refs():
        return {
            (name, line.split()[1]): line.split()[0]
            for name in ("base.git", "fork.git")
            for line in run(tmp_path / name, "show-ref").splitlines()
        }

    before = refs()
    link = r.root / "payments-api"
    assert run(link, "remote", "get-url", "--push", "origin") == row[8] + ".git"
    assert run(link, "rev-parse", "--abbrev-ref", "@{upstream}") == "origin/feature/payment"
    assert run(link, "config", "push.default") == "simple"
    assert (
        run(link, "config", "credential.https://git.example.test.helper")
        == "!gh auth git-credential"
    )
    (link / "fix").write_text("fix")
    run(link, "add", "fix")
    run(link, "commit", "-qm", "local fix")
    local = run(link, "rev-parse", "HEAD")
    (link / "ignored").write_text("keep")
    (link / "untracked").write_text("keep")
    quick.execute("suspend", r.name)
    quick.execute("resume", r.name)
    assert opened().head == r.head
    status = json.loads(subprocess.check_output([CLI, "status", r.name], env=env))
    assert status["relation"] == "ahead" and status["dirty"] is True
    assert status["local_head"] == local and status["branch"] == r.head_branch
    assert refs() == before
    # Another repository under the very same URL must fail the push guard.
    changed = row.copy()
    changed[9] += 100
    if not fork:
        changed[10] += 100
    api.write_text(json.dumps(changed))
    assert "refused push" in run(link, "push", ok=False)
    assert refs() == before
    api.write_text(json.dumps(row))
    # Simulate a server-side authorization denial without touching another ref.
    guard = remote / "hooks/pre-receive"
    guard.parent.mkdir(exist_ok=True)
    guard.symlink_to("/usr/bin/false")
    assert os.access(guard, os.X_OK)
    run(link, "push", ok=False)
    assert refs() == before
    guard.unlink()
    run(link, "push")
    assert refs() == {**before, (remote.name, ref): local}
    assert quick.execute("status", r.name)["relation"] == "current"
    assert snapshot_files(source.project("group/payments")) == original
    assert (link / "ignored").read_text() == (link / "untracked").read_text() == "keep"
    # Both sides advance after publishing the first correction.
    run(link, "commit", "--allow-empty", "-qm", "another correction")
    tree = run(remote, "rev-parse", "HEAD^{tree}")
    other = run(remote, "commit-tree", tree, "-p", local, "-m", "author update")
    run(remote, "update-ref", ref, other)
    row[4] = other
    api.write_text(json.dumps(row))
    run(link, "push", ok=False)
    assert refs() == {**before, (remote.name, ref): other}


def test_local_status_divergence_and_offline(fixture, tmp_path):
    _, _, update = fixture
    r = opened()

    def state():
        return quick.execute("status", r.key)

    assert state()["relation"] == "current" and state()["remote_state"] == "cached"
    new = update()
    before = snapshot_files(r.tree)
    result = quick.execute("check", r.key)
    assert result["relation"] == "behind" and result["remote_state"] == "verified"
    assert result["remote_head"] == new and result["head"] == r.head
    assert snapshot_files(r.tree) == before
    (r.tree / "pyproject.toml").write_text("edit")
    assert state()["dirty"]
    source.git(r.tree, "add", "pyproject.toml")
    source.git(
        r.tree, "-c", "user.name=Test", "-c", "user.email=t@example.test", "commit", "-qm", "local"
    )
    info = state()
    assert info["relation"] == "diverged" and not info["dirty"]
    with pytest.raises(source.Refused, match="fast-forward"):
        quick.execute("refresh", r.key, confirm=True)
    assert state()["local_head"] == info["local_head"]
    assert registry.lookup(r.key).tree == r.tree
    (tmp_path / "api").unlink()
    with pytest.raises(source.Refused):
        quick.execute("check", r.key)
    assert state()["remote_state"] == "unavailable" and state()["relation"] == "unknown"
    assert quick.execute("resume", r.key)["local_head"] == info["local_head"]
    assert (r.tree / "pyproject.toml").read_text() == "edit"


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        (6, "../side"),
        (6, "main:other"),
        (6, "release/v2"),
        (6, "name.lock"),
        (6, "-bad"),
        (7, None),
        (7, "other/project"),
        (8, "https://other.invalid/team/payments-api"),
        (9, False),
        (10, 22),
        (11, "closed"),
    ],
)
def test_bad_pr_destination(fixture, tmp_path, field, bad):
    api = tmp_path / "api"
    row = json.loads(api.read_text())
    row[field] = bad
    api.write_text(json.dumps(row))
    with pytest.raises(source.Refused):
        opened()
    assert not registry.records()


def test_ref_conflict_and_config_tamper(fixture):
    r = opened()
    source.git(r.tree, "switch", "-c", "other")
    with pytest.raises(source.Refused, match="branch"):
        quick.execute("resume", r.name)
    source.git(r.tree, "switch", r.head_branch)
    source.git(r.store, "config", "remote.origin.pushurl", "https://other.invalid/x/y.git")
    with pytest.raises(source.Refused, match="configuration"):
        quick.execute("resume", r.name)


def test_legacy_detached_stays_offline(fixture):
    r = opened()
    source.git(r.tree, "switch", "--detach", r.head)
    source.git(r.store, "remote", "remove", "origin")
    registry.write(r.folder / "config.sha256", registry.digest(registry.read(r.store / "config")))
    r.head_repo = ""
    r.head_repo_id = r.base_repo_id = 0
    registry.write(r.root / ".manifest.json", r.manifest())
    r.save()
    (r.folder / "name").unlink()
    info = quick.execute("resume", r.key)
    assert info["remote_state"] == "legacy" and info["branch"] is None
    with pytest.raises(source.Refused, match="Legacy"):
        quick.execute("refresh", r.key, confirm=True)
    assert source.git(r.tree, "remote") == "" and source.git(r.tree, "rev-parse", "HEAD") == r.head
    phrase = quick.execute("delete", r.name)["confirmation"]
    assert not (r.folder / "name").exists()
    assert quick.execute("delete", r.key, phrase) == {"deleted": r.name}
    assert not r.folder.exists()


def test_tracking_alias_cannot_move_checked_out_branch(fixture):
    _, _, update = fixture
    r = opened()
    update()
    source.git(
        r.store,
        "symbolic-ref",
        "refs/remotes/origin/" + r.head_branch,
        "refs/heads/" + r.head_branch,
    )
    with pytest.raises(source.Refused, match="Symbolic"):
        quick.execute("check", r.name)
    assert source.git(r.tree, "rev-parse", "HEAD") == r.head


def test_source_branch_must_exist_at_exact_head(fixture, tmp_path):
    env, _, _ = fixture
    api = tmp_path / "api"
    row = json.loads(api.read_text())
    run = private_push_transport(env, tmp_path)
    with pytest.raises(source.Refused, match="branch missing"):
        opened()
    run(tmp_path / "base.git", "update-ref", "refs/heads/" + row[6], row[3])
    with pytest.raises(source.Refused, match="branch missing"):
        opened()
    assert not registry.records()


def test_source_branch_conflict_and_rewind(fixture, tmp_path):
    env, _, _ = fixture
    r = opened()
    run = private_push_transport(env, tmp_path)
    remote = tmp_path / "base.git"
    source_ref = "refs/heads/" + r.head_branch
    run(remote, "update-ref", source_ref, r.head)
    api = tmp_path / "api"
    row = json.loads(api.read_text())
    row[6] = "other/feature"
    run(remote, "update-ref", "refs/heads/" + row[6], r.head)
    api.write_text(json.dumps(row))
    run(r.tree, "commit", "--allow-empty", "-qm", "local")
    with pytest.raises(source.Refused, match="identity"):
        quick.execute("check", r.key)
    assert "refused push" in run(r.tree, "push", ok=False)
    assert run(remote, "rev-parse", source_ref) == r.head
    # Even though the old base is a local ancestor, don't republish a discarded tip.
    row[6] = r.head_branch
    row[4] = r.base
    api.write_text(json.dumps(row))
    run(remote, "update-ref", source_ref, r.base)
    assert "refused push" in run(r.tree, "push", ok=False)
    assert run(remote, "rev-parse", source_ref) == r.base


def test_private_local_project_and_mount(fixture, tmp_path):
    env, git, update = fixture
    r = opened()
    origin = source.project("group/payments")
    (origin / "pyproject.toml").write_text("dirty")
    git("add", "pyproject.toml")
    (origin / "untracked").write_text("local")
    (origin / "ignored").write_text("local")
    snapshot = snapshot_files(origin)

    def cli(*args):
        return json.loads(
            subprocess.check_output(
                [CLI, "add", r.name, "group/payments", *args], env=env, timeout=12
            )
        )

    assert cli()["added"] == "payments"
    assert (r.root / "payments").resolve() == origin
    info = cli("--worktree")
    assert snapshot_files(origin) == snapshot
    assert [p["mode"] for p in info["projects"]] == ["primary", "mount", "worktree"]
    link = r.root / info["added"]
    item = registry.lookup(r.key).attachments()[0]
    assert link.resolve() == item.tree
    assert source.git(link, "rev-parse", "HEAD") == r.head
    assert source.git(link, "branch", "--show-current") == item.head_branch
    assert source.git(link, "rev-list", "--count", "HEAD") == "1"
    assert not (link / "ignored").exists() and not (link / "untracked").exists()
    assert (link / "pyproject.toml").read_text() == ""
    assert not (item.store / "objects/info/alternates").exists()
    assert source.git(link, "remote") == ""
    (link / "change").write_text("private")
    source.git(link, "add", "change")
    source.git(
        link, "-c", "user.name=Test", "-c", "user.email=t@example.test", "commit", "-qm", "fix"
    )
    commit = source.git(link, "rev-parse", "HEAD")
    assert snapshot_files(origin) == snapshot
    (link / "ignored").write_text("keep")
    update()
    quick.execute("refresh", r.name, confirm=True)
    current = registry.lookup(r.key)
    assert (current.root / info["added"]).resolve() == link.resolve()
    assert source.git(link, "rev-parse", "HEAD") == commit
    assert (link / "ignored").read_text() == "keep"
    quick.execute("archive", r.key, confirm=True)
    with pytest.raises(source.Refused, match="Additional"):
        quick.execute("cleanup", r.key, confirm=True)
    snapshot = snapshot_files(origin)
    phrase = quick.execute("delete", r.key)["confirmation"]
    quick.execute("delete", r.key, phrase)
    assert not item.folder.exists() and snapshot_files(origin) == snapshot


def second_project(tmp_path):
    path = source.sandbox() / "group/tools"
    path.mkdir()
    source.git(path, "init", "--template=")
    source.git(path, "remote", "add", "origin", "https://git.example.test/team/tools.git")
    for line in ("base", "head"):
        (path / "file").write_text(line)
        source.git(path, "add", "file")
        source.git(
            path, "-c", "user.name=Test", "-c", "user.email=t@example.test", "commit", "-qm", line
        )
    head = source.git(path, "rev-parse", "HEAD")
    source.git(path, "update-ref", "refs/pull/1842/head", head)
    row = [
        1842,
        "https://git.example.test/team/tools/pull/1842",
        "team/tools",
        source.git(path, "rev-parse", "HEAD~1"),
        head,
        "release/v3",
        "feature/payment",
        "author/tools-fork",
        "https://git.example.test/author/tools-fork",
        21,
        20,
        "open",
    ]
    (tmp_path / "tools-api").write_text(json.dumps(row))
    return row


def test_two_pr_destinations(fixture, tmp_path):
    env, _, _ = fixture
    r = opened()
    row = second_project(tmp_path)
    run = private_push_transport(env, tmp_path)
    main = tmp_path / "base.git"
    fork = tmp_path / "second.git"
    ref = "refs/heads/feature/payment"
    run(main, "update-ref", ref, r.head)
    run(fork, "update-ref", ref, row[4])
    origin = source.project("group/tools")
    original = snapshot_files(origin)
    info = json.loads(
        subprocess.check_output(
            [CLI, "add", r.name, "group/tools", "--pr", row[1]], env=env, timeout=12
        )
    )
    assert info["added"] == "tools-pr-1842"
    assert info["projects"][-1]["head_repo"] == "author/tools-fork"
    item = registry.lookup(r.key).attachments()[0]
    assert item.pr == r.pr and item.head_branch == r.head_branch and item.head != r.head
    assert len(registry.records()) == 1
    assert run(item.tree, "remote", "get-url", "origin") == row[8] + ".git"
    assert run(item.tree, "rev-parse", "--abbrev-ref", "@{upstream}") == "origin/feature/payment"
    with pytest.raises(source.Refused, match="already"):
        quick.execute("add", r.key, "group/tools", mode="pr", pr="1842")
    link = r.root / item.label
    (link / "file").write_text("secondary")
    run(link, "add", "file")
    run(link, "commit", "-qm", "fix second")
    tip = run(link, "rev-parse", "HEAD")
    (link / "local").write_text("keep")
    private_api = tmp_path / "tools-api"
    private_api.unlink()
    quick.execute("suspend", r.key)
    quick.execute("resume", r.key)
    assert "refused push" in run(link, "push", ok=False)
    assert run(fork, "rev-parse", ref) == row[4]
    private_api.write_text(json.dumps(row))
    before = run(main, "show-ref")
    run(link, "push")
    assert run(main, "show-ref") == before
    assert run(fork, "rev-parse", ref) == tip
    unchanged = run(fork, "show-ref")
    run(r.tree, "commit", "--allow-empty", "-qm", "fix primary")
    run(r.tree, "push")
    assert run(main, "rev-parse", ref) == run(r.tree, "rev-parse", "HEAD")
    assert run(fork, "show-ref") == unchanged
    assert snapshot_files(origin) == original
    assert (link / "local").read_text() == "keep"
    assert not (r.store / "objects/info/alternates").exists()
    assert not (item.store / "objects/info/alternates").exists()
    phrase = quick.execute("delete", r.key)["confirmation"]
    quick.execute("delete", r.key, phrase)
    assert not item.tree.exists() and snapshot_files(origin) == original
    assert run(fork, "show-ref") == unchanged


def test_another_pr_refresh_and_cleanup(fixture, tmp_path):
    _, _, update = fixture
    r = opened()
    row = second_project(tmp_path)
    with pytest.raises(source.Refused):
        quick.execute(
            "add",
            r.key,
            "group/tools",
            mode="pr",
            pr="https://git.example.test/team/payments-api/pull/1842",
        )
    assert not registry.lookup(r.key).private
    quick.execute("add", r.key, "group/tools", mode="pr", pr="1842")
    item = registry.lookup(r.key).attachments()[0]
    quick.execute("archive", r.key, confirm=True)
    quick.execute("cleanup", r.key, confirm=True)
    assert item.tree.is_dir() and not r.tree.exists()
    (tmp_path / "tools-api").unlink()
    quick.execute("resume", r.key)
    resumed = registry.lookup(r.key)
    (item.tree / "file").write_text("dirty")
    update()
    quick.execute("refresh", r.key, confirm=True)
    new = registry.lookup(r.key)
    assert new.root == resumed.root and (new.root / item.label).resolve() == item.tree
    assert (item.tree / "file").read_text() == "dirty"
    assert new.attachments()[0].head == row[4]
    assert PUBLICATION in (new.root / "CLAUDE.md").read_text()
    assert (
        json.loads((new.root / ".manifest.json").read_text())["quick_review"]["private_projects"]
        == new.private
    )


def test_private_project_boundaries(fixture, tmp_path):
    r = opened()
    second_project(tmp_path)
    original = source.project("group/tools")
    other = source.sandbox() / "alias"
    other.symlink_to(original)
    with pytest.raises(source.Refused):
        quick.execute("add", r.key, "alias", mode="worktree")
    unavailable = source.sandbox() / "empty"
    unavailable.mkdir()
    source.git(unavailable, "init", "--template=")
    with pytest.raises(source.Refused):
        quick.execute("add", r.key, "empty", mode="worktree")
    assert not list(r.folder.glob("project-*"))
    reserved = r.root / "tools-wt"
    reserved.symlink_to(original)
    saved = snapshot_files(original)
    result = quick.execute("add", r.key, "group/tools", mode="worktree")
    assert result["added"] == "tools-wt-2" and reserved.resolve() == original
    item = registry.lookup(r.key).attachments()[0]
    with pytest.raises(source.Refused, match="already"):
        quick.execute("add", r.key, "group/tools", mode="worktree")
    assert len(list(r.folder.glob("project-*"))) == 1
    original.rename(tmp_path / "moved")
    quick.execute("resume", r.key)
    assert source.git(item.tree, "show", "HEAD:file") == "head"
    assert source.git(item.tree, "fsck", "--no-reflogs") == ""
    (tmp_path / "moved").rename(original)
    assert snapshot_files(original) == saved
    token = quick.execute("delete", r.key)["confirmation"]
    previous = item.folder.with_name("kept")
    item.folder.rename(previous)
    item.folder.symlink_to(original)
    for action in ("resume", "delete"):
        with pytest.raises(source.Refused):
            quick.execute(action, r.key, token)
    assert snapshot_files(original) == saved
    assert (previous / "objects.git").is_dir()


def test_extra_pr_blocks_redirect_and_stale_identity(fixture, tmp_path):
    env, _, _ = fixture
    r = opened()
    row = second_project(tmp_path)
    run = private_push_transport(env, tmp_path)
    remote = tmp_path / "second.git"
    ref = "refs/heads/" + row[6]
    run(remote, "update-ref", ref, row[4])
    quick.execute("add", r.key, "group/tools", mode="pr", pr="1842")
    item = registry.lookup(r.key).attachments()[0]
    run(item.tree, "commit", "--allow-empty", "-qm", "local")
    row[9] += 1
    (tmp_path / "tools-api").write_text(json.dumps(row))
    assert "refused push" in run(item.tree, "push", ok=False)
    assert run(remote, "rev-parse", ref) == row[4]
    run(
        item.tree,
        "config",
        "remote.origin.pushurl",
        "https://git.example.test/team/payments-api.git",
    )
    before = run(tmp_path / "base.git", "show-ref")
    assert "refused push" in run(item.tree, "push", ok=False)
    assert run(tmp_path / "base.git", "show-ref") == before
    with pytest.raises(source.Refused, match="configuration"):
        quick.execute("resume", r.key)


@pytest.mark.skipif(os.getenv("QR_BENCH") != "1", reason="opt-in PTY and disk measurement")
def test_review_cost(fixture, tmp_path):
    """QR_BENCH=1 make test-host TEST_ARGS="tests/host/test_quick_review.py::test_review_cost -s --tb=short" """
    from dataclasses import replace
    from statistics import median

    env, git, update = fixture
    env.pop("TMUX")
    tools = Path(env["PATH"].split(":")[0])
    bootstrap = tools / "orcan-workspaces"
    bootstrap.write_text(
        (BIN / "orcan-workspaces")
        .read_text()
        .replace('"/usr/local/lib"', repr(str(BIN.parent / "lib")))
    )
    bootstrap.chmod(0o700)
    menu = CONF / "scripts/session-switch.sh"
    cmd = ["tmux", "-S", str(tmp_path / "s"), "-f", "/dev/null"]

    def tmux(*args):
        return subprocess.check_output([*cmd, *args], env=env, cwd=tmp_path, timeout=5)

    class Screen(pyte.Screen):
        def report_device_status(self, *args, **kwargs):
            pass

    screen = Screen(120, 30)
    stream = pyte.ByteStream(screen)

    def render(keys, marker):
        start = time.monotonic()
        os.write(master, keys)
        while time.monotonic() - start < 5:
            if select.select([master], [], [], 0.1)[0]:
                stream.feed(os.read(master, 65536))
                if marker in "\n".join(screen.display):
                    return round(1000 * (time.monotonic() - start), 1)
        pytest.fail(f"missing {marker}: {screen.display}")

    def trial():
        new = render(b"\0R", "group/payments")
        active = render(b"\t", "payments-api" if count else "No matches")
        render(b"\x1b", "Ready")
        switch = render(b"\0w", "session14")
        render(b"\x1b", "Ready")
        return new, active, switch

    master, slave = pty.openpty()
    termios.tcsetwinsize(slave, (30, 120))
    tmux(
        "source-file",
        str(CONF / "options.conf"),
        ";",
        "source-file",
        str(CONF / "keybindings.conf"),
        ";",
        "new-session",
        "-ds",
        "home",
        "printf '\\033[12;59HReady'; sleep 300",
    )
    client = None
    try:
        tmux("bind-key", "w", "run-shell", f"{menu} #{{q:client_name}}")
        for i in range(1, 15):
            tmux(
                "new-session",
                "-ds",
                f"session{i:02}",
                "-e",
                "ORCAN_QUICK_REVIEW=" + f"{i:064x}",
                "sleep 300",
            )
        client = subprocess.Popen(
            [*cmd, "attach", "-t", "home"],
            env=env,
            cwd=tmp_path,
            stdin=slave,
            stdout=slave,
            stderr=slave,
        )
        render(b"", "Ready")
        for count in (0, 50, 100):
            if count == 50:
                r = opened()
            if count:
                for i in range(len(registry.records()) + 1, count + 1):
                    copy = replace(r, pr=str(i), name=f"{i}-payments-api")
                    copy.folder.mkdir(mode=0o700)
                    registry.write(copy.folder / "name", copy.name)
                    copy.save()
            entries = registry.records()
            assert len(entries) == count
            if count:
                # Paired control for registry traversal, without launch/render noise.
                separate, batch = [], []
                for i in range(7):
                    for samples in (separate, batch) if i % 2 else (batch, separate):
                        start = time.monotonic()
                        result = (
                            [registry.lookup(e.key) for e in entries]
                            if samples is separate
                            else registry.records()
                        )
                        samples.append(round(1000 * (time.monotonic() - start), 1))
                        assert result == entries
                print(count, "single lookups / batch median ms", median(separate), median(batch))
            for load in (False, True):
                if load:
                    tmux(
                        "new-window",
                        "-dt",
                        "home",
                        "-n",
                        "load",
                        "while :; do printf '%080d\\n' {1..100}; sleep 0.01; done",
                    )
                try:
                    trial()
                    samples = [trial() for _ in range(7)]
                    print(
                        count,
                        load,
                        "R/Tab/w median,max ms",
                        [(median(v), max(v)) for v in zip(*samples)],
                    )
                finally:
                    if load:
                        tmux("kill-window", "-t", "home:load")
    finally:
        tmux("kill-server")
        if client:
            client.wait(timeout=5)
        os.close(master)
        os.close(slave)
    repo = source.sandbox() / "group/payments"
    (repo / "payload").write_bytes(bytes(range(256)) * 4096)
    git("add", "payload")
    for i in range(4):
        (repo / "counter").write_text(str(i))
        git("add", "counter")
        update()
        quick.execute("refresh", r.key, confirm=True)
        assert list(r.folder.glob("tree-*")) == [r.tree]
        assert list(r.folder.glob("workspace-*")) == [r.root]
        print(
            "Refresh",
            i + 1,
            subprocess.check_output(["du", "-sk", r.folder], text=True).split()[::2],
        )


@pytest.mark.parametrize("action", ["open", "refresh", "add"])
def test_failed_registry_publish_is_retryable(fixture, monkeypatch, action):
    _, _, update = fixture
    if action != "open":
        r = opened()
        (r.root / "keep").write_text("work")
        update()

    def attempt():
        if action == "open":
            return quick.execute("open", "group/payments", "1842")
        if action == "refresh":
            return quick.execute("refresh", r.key, confirm=True)
        return quick.execute("add", r.key, "group/payments")

    replace = os.replace

    def fail(src, dst):
        if Path(dst).name == "review.json":
            raise OSError("publish failed")
        return replace(src, dst)

    with monkeypatch.context() as m:
        m.setattr(os, "replace", fail)
        with pytest.raises(OSError, match="publish failed"):
            attempt()
    if action != "open":
        assert registry.lookup(r.key) == r
        assert (r.root / "keep").read_text() == "work"
        if action != "refresh":
            quick.checkout(r)
        else:
            assert quick.execute("status", r.key)["refresh_pending"]
    attempt()
    assert len(registry.records()) == 1
    quick.checkout(registry.records()[0])


@pytest.mark.parametrize("filename", ["name", "config.sha256"])
def test_failed_reservation_can_retry(fixture, monkeypatch, filename):
    real = os.replace

    def fail(src, dest):
        if Path(dest).name == filename:
            raise OSError("no space")
        real(src, dest)

    with monkeypatch.context() as m:
        m.setattr(os, "replace", fail)
        with pytest.raises(OSError, match="no space"):
            opened()
    assert not registry.records()
    quick.checkout(opened())


@pytest.mark.parametrize("action", ["open", "refresh", "add"])
def test_interrupted_download_retry(fixture, tmp_path, monkeypatch, action):
    _, git, update = fixture
    if action != "open":
        r = opened()
        update()
        second_project(tmp_path)
    real = source.git

    def interrupt(store, *args, **kwargs):
        result = real(store, *args, **kwargs)
        if "fetch" in args:
            # Transport finished but the process died before the incoming ref
            # was checked. On the first open simulate a different advertised tip.
            if action == "open":
                incoming = args[-2].split(":")[1]
                unexpected = real(
                    store,
                    "-c",
                    "user.name=Test",
                    "-c",
                    "user.email=t@example.test",
                    "commit-tree",
                    incoming + "^{tree}",
                    "-m",
                    "unrelated",
                )
                real(store, "update-ref", incoming, unexpected)
            raise InterruptedError
        return result

    def attempt():
        if action == "open":
            return opened()
        if action == "refresh":
            return quick.execute("refresh", r.key, confirm=True)
        return quick.execute("add", r.key, "group/tools", mode="pr", pr="1842")

    with monkeypatch.context() as m:
        m.setattr(source, "git", interrupt)
        with pytest.raises(InterruptedError):
            attempt()
    if action != "open":
        current = registry.lookup(r.key)
        assert current.head == r.head and not current.private
        quick.checkout(current)
        assert not list(r.folder.glob("project-*"))
    attempt()
    current = registry.records()[0]
    quick.checkout(current)
    assert len(current.private) == int(action == "add")
    if action != "add":
        assert current.head == git("rev-parse", "HEAD")


def test_concurrent_open_and_duplicate_add(fixture):
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(lambda _: quick.execute("open", "group/payments", "1842"), range(2))
        assert a["generation"] == b["generation"]
        (r,) = registry.records()
        assert len(list(r.folder.glob("tree-*"))) == 1

        def add():
            try:
                quick.execute("add", r.key, "group/payments", mode="worktree")
                return True
            except source.Refused as error:
                assert "already linked" in str(error)
                return False

        results = [pool.submit(add) for _ in range(2)]
        assert sum(task.result() for task in results) == 1
        assert len(registry.lookup(r.key).attachments()) == 1
        assert len(list(r.folder.glob("project-*"))) == 1


def test_catalog_validates_one_root_and_isolates_bad_entries(fixture, monkeypatch):
    root = registry.registry(True)
    good = []
    for i in range(1, 6):
        review = registry.Review(
            source.host(),
            "team/sample",
            str(i),
            f"{i}-sample",
            "a" * 40,
            "b" * 40,
            generation="a" * 16,
        )
        review.folder.mkdir(mode=0o700)
        review.save()
        if i <= 2:
            good.append(review.key)
        elif i == 3:
            review.folder.chmod(0o777)
        elif i == 4:
            registry.write(review.folder / "name", "different")
        else:
            review.folder.rename(root / "outside")
            review.folder.symlink_to(root / "outside")

    calls = []
    original = registry.registry

    def counted():
        calls.append(True)
        return original()

    monkeypatch.setattr(registry, "registry", counted)
    assert sorted(r.key for r in registry.records()) == sorted(good)
    assert len(calls) == 1


class Crash(BaseException):
    """Simulate loss of control between durable operations, without killing processes."""


@pytest.mark.parametrize("phase", ["journal", "index", "ref", "manifest", "record"])
def test_refresh_checkpoint_retry(fixture, monkeypatch, phase):
    from orcan import quick_refresh

    _, git, update = fixture
    r = opened()
    info = r.tree.stat()
    (r.root / ".orcan").mkdir()
    brief = r.root / ".orcan/session-brief.md"
    brief.write_text("local notes")
    (r.root / "CLAUDE.md").write_text("custom")
    (source.project("group/payments") / "file").write_text("new")
    git("add", "file")
    tip = update()
    real = quick_refresh.git
    rename = os.replace

    def interrupt(*args, **kwargs):
        result = real(*args, **kwargs)
        if (phase == "index" and args[1:4] == ("read-tree", "-m", "-u")) or (
            phase == "ref" and args[1] == "update-ref"
        ):
            raise Crash
        return result

    def publish(src, dest):
        rename(src, dest)
        if Path(dest).name == {
            "journal": "refresh.json",
            "manifest": ".manifest.json",
            "record": "review.json",
        }.get(phase):
            raise Crash

    with monkeypatch.context() as m:
        m.setattr(quick_refresh, "git", interrupt)
        m.setattr(os, "replace", publish)
        with pytest.raises(Crash):
            quick.execute("refresh", r.key, confirm=True)
    assert quick.execute("status", r.key)["refresh_pending"]
    with pytest.raises(source.Refused, match="Interrupted"):
        quick.execute("resume", r.key)
    if phase == "index":
        (r.tree / "file").write_text("do not lose")
        with pytest.raises(source.Refused):
            quick.execute("refresh", r.key, confirm=True)
        assert (r.tree / "file").read_text() == "do not lose"
        (r.tree / "file").write_text("new")
    result = quick.execute("refresh", r.key, confirm=True)
    assert result["head"] == tip and result["previous"] == r.head
    assert (r.tree / "file").read_text() == "new"
    assert os.path.samestat(info, r.tree.stat()) and len(list(r.folder.glob("tree-*"))) == 1
    assert brief.read_text() == "local notes" and (r.root / "CLAUDE.md").read_text() == "custom"
    assert tip in (r.root / "AGENTS.md").read_text()
    assert quick.execute("compare", r.key)["added_commits"] == 1
    assert not (r.folder / "refresh.json").exists()
    assert not source.git(r.tree, "status", "--porcelain")
    assert source.git(r.tree, "rev-parse", "HEAD") == tip


def test_inplace_refresh_guards(fixture, monkeypatch, tmp_path):
    _, git, update = fixture
    r = opened()
    (source.project("group/payments") / "pyproject.toml").write_text("published")
    git("add", "pyproject.toml")
    update()

    def refuse():
        with pytest.raises(source.Refused):
            quick.execute("refresh", r.key, confirm=True)
        assert registry.lookup(r.key) == r
        assert source.git(r.tree, "rev-parse", "HEAD") == r.head

    with monkeypatch.context() as m:
        m.setattr(quick_tmux, "sessions", lambda: [("$1", "renamed", r.key, str(r.root))])
        refuse()
    for flag in ("assume-unchanged", "skip-worktree"):
        source.git(r.tree, "update-index", "--" + flag, "pyproject.toml")
        (r.tree / "pyproject.toml").write_text("local")
        refuse()
        assert (r.tree / "pyproject.toml").read_text() == "local"
        (r.tree / "pyproject.toml").write_text("")
        source.git(r.tree, "update-index", "--no-" + flag, "pyproject.toml")
    for extra in ("ignored", "untracked"):
        (r.tree / extra).write_text("local")
        refuse()
        assert (r.tree / extra).read_text() == "local"
        (r.tree / extra).unlink()
    with (
        project_runtime.workspace_lease(
            quick.RUNTIME_ROOT / "quick-reviews", project_runtime.workspace_id(r.name)
        ),
        pytest.raises(BlockingIOError),
    ):
        quick.execute("refresh", r.key, confirm=True)
    assert not (r.folder / "refresh.json").exists()


@pytest.mark.parametrize("action", ["open", "add"])
def test_interrupted_setup_and_space(fixture, monkeypatch, tmp_path, action):
    env, _, _ = fixture
    if action == "add":
        r = opened()
        second_project(tmp_path)
    rename = os.replace

    def interrupt(src, dst):
        if Path(dst).name == "review.json":
            raise Crash
        rename(src, dst)

    def attempt():
        if action == "open":
            return opened()
        return quick.execute("add", r.key, "group/tools", mode="worktree")

    with monkeypatch.context() as m:
        m.setattr(os, "replace", interrupt)
        with pytest.raises(Crash):
            attempt()

    def report():
        return json.loads(subprocess.check_output([CLI, "space"], env=env, timeout=10))["items"][0]

    row = report()
    assert row["name"] == "1842-payments-api"
    assert row["interrupted"] == ["opening" if action == "open" else "adding"]
    assert row["delete_estimate_bytes"] is None
    if action == "add":
        with pytest.raises(source.Refused):
            quick.execute("add", r.key, "group/tools")
    attempt()
    r = registry.records()[0]
    quick.checkout(r)
    assert not report()["interrupted"] and not report()["unreferenced"]
    assert len(list(r.folder.glob("tree-*"))) == 1
    assert len(list(r.folder.glob("project-*"))) == int(action == "add")
    orphan = r.folder / ("tree-" + "f" * 16)
    orphan.mkdir()
    outside = tmp_path / "outside"
    outside.write_bytes(b"a" * 4096)
    (orphan / "symlink").symlink_to(tmp_path)
    base = report()
    assert base["unreferenced"] == [orphan.name]
    (orphan / "duplicate").hardlink_to(outside)
    (orphan / "second").hardlink_to(outside)
    row = report()
    assert row["allocated_bytes"] == base["allocated_bytes"] + outside.stat().st_blocks * 512
    assert row["delete_estimate_bytes"] == base["delete_estimate_bytes"]
    assert row["unreferenced_bytes"] == outside.stat().st_blocks * 512
    assert outside.read_bytes() == b"a" * 4096


def test_interrupted_refresh_rejects_replaced_tree(fixture, monkeypatch):
    from orcan import quick_space

    _, _, update = fixture
    r = opened()
    update()
    write = registry.write

    def stop(path, text):
        write(path, text)
        if path.name == "refresh.json":
            raise Crash

    with monkeypatch.context() as m:
        m.setattr(registry, "write", stop)
        with pytest.raises(Crash):
            quick.execute("refresh", r.key, confirm=True)
    original = r.folder / "saved"
    r.tree.rename(original)
    shutil.copytree(original, r.tree, symlinks=True)
    with pytest.raises(source.Refused, match="Interrupted"):
        quick.execute("refresh", r.key, confirm=True)
    assert source.git(r.tree, "rev-parse", "HEAD") == r.head
    assert (r.folder / "refresh.json").is_file()
    monkeypatch.setattr(quick_space, "LIMIT", 1)
    report = quick_space.space()
    assert not report["complete"]
    assert report["items"][0]["delete_estimate_bytes"] is None


def test_bootstrap_menu_encodes_real_config(fixture):
    import base64

    env, _, _ = fixture
    bootstrap = Path(env["PATH"].split(":")[0]) / "orcan-workspaces"
    bootstrap.write_text(
        (BIN / "orcan-workspaces")
        .read_text()
        .replace('"/usr/local/lib"', repr(str(BIN.parent / "lib")))
    )
    bootstrap.chmod(0o700)
    Path(env["ORCAN_CONFIG"]).write_text(
        json.dumps(
            {
                "workspaces": [
                    {"name": "demo #1", "root": "/fixture/it's a test", "tmux_session": "example"},
                    {"name": "disabled", "root": "/disabled", "enabled": False},
                ]
            }
        )
    )

    def rows(cmd):
        return subprocess.check_output([bootstrap, cmd], env=env, timeout=5).rstrip(b"\n")

    plain = rows("bootstrap")
    fields, encoded = rows("bootstrap-menu").rsplit(b"\t", 1)
    assert fields == base64.b64decode(encoded, validate=True) == plain
    assert b"disabled" not in plain

    # A renamed session keeps its position by workspace label. The invoking
    # client determines the current mark, even with multiple clients.
    cfg = Path(env["ORCAN_CONFIG"])
    data = json.loads(cfg.read_text())
    data["workspaces"] += [
        {"name": "middle", "root": "/middle", "tmux_session": "project-middle"},
        {"name": "latest", "root": "/latest"},
    ]
    cfg.write_text(json.dumps(data))
    live = (
        "other\t24\t$9\nclient\t30\t$2\n"
        "$8\t200\tmiddle\t\t\n"
        "$9\t300\tfirst\t\tdemo #1\n"
        "$2\t100\trenamed\t\tlatest\n"
        f"$4\t400\taa\t{'a' * 64}\tolder\n"
        f"$3\t500\tzz\t{'b' * 64}\tnewer\n"
    )
    output = subprocess.check_output(
        [bootstrap, "bootstrap-menu", "client"], env=env, input=live, text=True, timeout=5
    ).splitlines()

    def signal_rows(until):
        header = f"signals\t{until}\t|@1|\t|@2|\t|@3|\t|@4|\t|@5|\n"
        sessions = "client\t24\t$1\n" + "".join(
            f"${i}\t100\trow{i}\t\trow{i}\t\t@{i}|@5|\n" for i in range(1, 6)
        )
        return subprocess.check_output(
            [bootstrap, "bootstrap-menu", "client"],
            env=env,
            input=header + sessions,
            text=True,
            timeout=5,
        )

    assert "[" not in signal_rows(1)
    fresh = signal_rows(int(time.time()) + 15)
    for i, status in enumerate(("Ask", "Error", "Stop", "Run", "End"), 1):
        assert f"row{i}  ({'current' if i == 1 else 'live'}) [{status}]" in fresh
    assert output[0].split("\t")[0] == "30"
    assert output[1] == "live\t$2\t> latest  (current)"
    assert output[2].startswith("new\t") and output[2].endswith("\tmiddle  (new)")
    assert base64.b64decode(output[2].split("\t")[1]) == b"middle\t/middle\tproject-middle"
    assert output[3:] == [
        "live\t$9\tdemo #1  (live)",
        "live\t$8\tmiddle  (live)",
        "review\t$3\tnewer  (live)",
        "review\t$4\tolder  (live)",
    ]

    query = base64.b64encode(b"IDD").decode()
    filtered = subprocess.check_output(
        [bootstrap, "bootstrap-menu", "client", "switch", query],
        env=env,
        input=live,
        text=True,
        timeout=5,
    ).splitlines()
    assert filtered == [output[0], output[2], output[4]]


def test_refresh_base_only_preserves_comparison(fixture, tmp_path):
    _, _, update = fixture
    r = opened()
    head = update()
    quick.execute("refresh", r.key, confirm=True)
    metadata = json.loads((tmp_path / "api").read_text())
    metadata[3] = r.head
    metadata[5] = "release/v3"
    (tmp_path / "api").write_text(json.dumps(metadata))
    with pytest.raises(source.Refused, match="base branch changed"):
        quick.execute("refresh", r.key, confirm=True)
    quick.execute("check", r.key)
    quick.execute("refresh", r.key, confirm=True)
    new = registry.lookup(r.key)
    assert (new.base, new.base_branch, new.head, new.previous) == (
        r.head,
        "release/v3",
        head,
        r.head,
    )
    assert quick.execute("compare", r.key)["added_commits"] == 1


@pytest.mark.parametrize("modules", [True, False])
def test_populated_gitlink_survives_refresh_and_cleanup(fixture, tmp_path, modules):
    _, git, update = fixture
    repo = source.project("group/payments")
    if modules:
        (repo / ".gitmodules").write_text('[submodule "sub"]\n path = sub\n url = ../sub.git\n')
        git("add", ".gitmodules")
    git("update-index", "--add", "--cacheinfo", "160000", git("rev-parse", "HEAD"), "sub")
    update()
    r = opened()
    sub = r.tree / "sub"
    sub.mkdir(exist_ok=True)
    (sub / "scratch").write_text("only copy")
    (sub / "loop").symlink_to(tmp_path)
    assert not source.git(r.tree, "ls-files", "--others")
    assert quick.execute("status", r.key)["dirty"]
    git("update-index", "--force-remove", "sub")
    update()
    with pytest.raises(source.Refused, match="Local changes"):
        quick.execute("refresh", r.key, confirm=True)
    quick.execute("archive", r.key, confirm=True)
    with pytest.raises(source.Refused):
        quick.execute("cleanup", r.key, confirm=True)
    assert (sub / "scratch").read_text() == "only copy"
    assert (sub / "loop").is_symlink()


@pytest.mark.parametrize("kind", ["primary", "fork", "extra"])
def test_push_continuity_and_base(fixture, tmp_path, kind):
    env, _, _ = fixture
    api = tmp_path / "api"
    row = json.loads(api.read_text())
    if kind == "fork":
        row[7:10] = ["author/fork", "https://git.example.test/author/fork", 11]
        api.write_text(json.dumps(row))
    r = opened()
    if kind == "extra":
        row = second_project(tmp_path)
        api = tmp_path / "tools-api"
        quick.execute("add", r.key, "group/tools", mode="pr", pr="1842")
        r = registry.lookup(r.key).attachments()[0]
    run = private_push_transport(env, tmp_path)
    remote = tmp_path / {"primary": "base.git", "fork": "fork.git", "extra": "second.git"}[kind]
    ref = "refs/heads/" + r.head_branch
    run(remote, "update-ref", ref, r.head)
    run(r.tree, "commit", "--allow-empty", "-qm", "first")
    first = run(r.tree, "rev-parse", "HEAD")
    original_base = row[5]
    row[5] = "release/moved"
    api.write_text(json.dumps(row))
    assert "base branch changed" in run(r.tree, "push", ok=False)
    assert run(remote, "rev-parse", ref) == r.head
    row[5] = original_base
    row[3] = r.head
    api.write_text(json.dumps(row))
    run(r.tree, "push")
    assert run(remote, "rev-parse", ref) == first
    run(remote, "update-ref", ref, r.head)
    assert "rewound" in run(r.tree, "push", ok=False)
    if kind != "extra":
        assert quick.execute("check", r.key)["remote_state"] == "rewritten"
        assert "rewound" in run(r.tree, "push", ok=False)
        assert quick.execute("status", r.key)["remote_state"] == "rewritten"
    assert run(remote, "rev-parse", ref) == r.head
    run(remote, "update-ref", ref, first)
    row[4] = first
    api.write_text(json.dumps(row))
    run(r.tree, "commit", "--allow-empty", "-qm", "second")
    run(r.tree, "push")
    assert run(remote, "rev-parse", ref) == run(r.tree, "rev-parse", "HEAD")


@pytest.mark.parametrize("movement", ["advance", "base", "force", "retarget", "mixed"])
def test_interrupted_refresh_with_remote_movement(fixture, tmp_path, monkeypatch, movement):
    from orcan import quick_refresh

    _, git, update = fixture
    r = opened()
    repo = source.project("group/payments")
    (repo / "file").write_text("B")
    git("add", "file")
    b = update()
    real = quick_refresh.git

    def stop(*args, **kwargs):
        out = real(*args, **kwargs)
        if args[1:4] == ("read-tree", "-m", "-u"):
            raise Crash
        return out

    with monkeypatch.context() as m:
        m.setattr(quick_refresh, "git", stop)
        with pytest.raises(Crash):
            quick.execute("refresh", r.key, confirm=True)
    (repo / "file").write_text("C")
    git("add", "file")
    c = update()
    api = tmp_path / "api"
    row = json.loads(api.read_text())
    if movement == "force":
        row[4] = r.head
        git("update-ref", "refs/pull/1842/head", r.head)
    if movement == "retarget":
        row[5] = "other/base"
    if movement == "base":
        row[3] = r.head
    if movement == "mixed":
        (r.tree / "file").write_text("mine")
        source.git(r.tree, "add", "file")
    api.write_text(json.dumps(row))
    if movement in ("force", "retarget", "mixed"):
        with pytest.raises(source.Refused):
            quick.execute("refresh", r.key, confirm=True)
        assert registry.lookup(r.key).head == r.head
        assert (r.tree / "file").read_text() == ("mine" if movement == "mixed" else "B")
        assert (r.folder / "refresh.json").exists()
        return
    info = quick.execute("refresh", r.key, confirm=True)
    assert info["head"] == b and info["latest_head"] == c and "separate Refresh" in info["notice"]
    assert (r.tree / "file").read_text() == "B"
    assert quick.execute("refresh", r.key, confirm=True)["head"] == c
    assert (r.tree / "file").read_text() == "C"


def test_legacy_delete_and_selected_space(fixture, monkeypatch):
    from orcan import quick_space

    r = opened()
    (r.folder / "name").unlink()
    with monkeypatch.context() as m:
        m.setattr(registry, "catalog", lambda root: pytest.fail("neighbor scan"))
        assert quick_space.space(r.key)["items"][0]["name"] == r.name
    phrase = quick.execute("delete", r.key)["confirmation"]
    registry.write(r.folder / "name", "wrong")
    with pytest.raises(source.Refused):
        quick.execute("delete", r.key, phrase)
    (r.folder / "name").unlink()
    with pytest.raises(source.Refused):
        quick.execute("delete", r.key, phrase)
    preview = quick.execute("delete", r.name)
    quick.execute("delete", r.name, preview["confirmation"])
    assert not r.folder.exists()


@pytest.mark.parametrize(
    "phase",
    [
        "intent",
        "branch",
        "manifest",
        "legacy",
        "ambiguous",
        "legacy-merged",
        "legacy-control",
        "legacy-retry",
        "record",
        "tracked",
        "newer",
        "diverged",
    ],
)
def test_double_refresh_interruption(fixture, tmp_path, monkeypatch, phase):
    from orcan import quick_branch as branch
    from orcan import quick_refresh

    _, git, update = fixture
    r = opened()
    repo = source.project("group/payments")
    (repo / "file").write_text("B")
    git("add", "file")
    b = update()
    real = quick_refresh.git
    tracking = branch.tracking(r)

    def cut(*args, **kwargs):
        if args[1:4] == ("update-ref", "--no-deref", tracking) and phase == "tracked":
            real(*args, **kwargs)
            raise Crash
        result = real(*args, **kwargs)
        if phase == "branch" and args[1:4] == ("update-ref", "--no-deref", branch.ref(r)):
            raise Crash
        if args[1:4] == ("read-tree", "-m", "-u"):
            raise Crash
        return result

    rename = os.replace
    recovering = False

    legacy = phase in ("legacy", "ambiguous", "legacy-merged", "legacy-control", "legacy-retry")

    def stop_after_write(src, dest):
        rename(src, dest)
        stop = {"intent": "refresh.json", "manifest": ".manifest.json"}.get(
            "manifest" if legacy else phase, "review.json"
        )
        if recovering and phase != "tracked" and Path(dest).name == stop:
            raise Crash

    with monkeypatch.context() as m:
        m.setattr(os, "replace", stop_after_write)
        m.setattr(quick_refresh, "git", cut)
        with pytest.raises(Crash):
            quick.execute("refresh", r.key, confirm=True)
        (repo / "file").write_text("C")
        git("add", "file")
        c = update()
        recovering = True
        with pytest.raises(Crash):
            quick.execute("refresh", r.key, confirm=True)
    saved = registry.lookup(r.key)
    if legacy or phase in ("intent", "branch", "manifest"):
        assert saved == r
    else:
        assert (saved.head, saved.latest_head) == (b, c)
    journal = r.folder / "refresh.json"
    assert journal.exists()
    if legacy:
        intent = json.loads(journal.read_text())
        intent.pop("observed")
        registry.write(journal, json.dumps(intent))
        real(r.store, "update-ref", "-d", branch.VERIFIED, c)
        if phase in ("legacy-merged", "legacy-control", "legacy-retry"):
            # D contains C, while the author's E may have forked at B.
            d = update()
            git("switch", "-q", "--detach", b if phase == "legacy-merged" else c)
            (repo / "file").write_text("E")
            git("add", "file")
            e = update()
            api = tmp_path / "api"
            row = json.loads(api.read_text())
            row[3] = d
            api.write_text(json.dumps(row))
            # Make both side branches available to the isolated bare server.
            git("branch", "new-base", d)
            git("branch", "author", e)
            run = private_push_transport(fixture[0], tmp_path)
            remote = tmp_path / "base.git"
            ref = branch.ref(r)
            run(remote, "update-ref", ref, e)
            if phase == "legacy-retry":

                def stop_before_witness(review, tip):
                    assert tip == e
                    raise Crash

                with monkeypatch.context() as m:
                    m.setattr(branch, "remember", stop_before_witness)
                    with pytest.raises(Crash):
                        quick.execute("refresh", r.key, confirm=True)
                assert real(r.store, "rev-parse", "refs/quick/pins/" + d) == d
                saved = journal.read_text()
                altered = json.loads(saved)
                pins = altered["legacy_pins"]
                assert c in pins and d not in pins and e not in pins
                pins.remove(c)
                registry.write(journal, json.dumps(altered))
                with pytest.raises(source.Refused):
                    quick.execute("refresh", r.key, confirm=True)
                assert (r.tree / "file").read_text() == "B"
                registry.write(journal, saved)
            if phase in ("legacy-control", "legacy-retry"):
                result = quick.execute("refresh", r.key, confirm=True)
                assert result["head"] == b and result["latest_head"] == e
                assert not journal.exists()
                return
            for _ in range(2):
                with pytest.raises(source.Refused):
                    quick.execute("refresh", r.key, confirm=True)
                assert journal.exists() and registry.lookup(r.key) == r
                assert (r.tree / "file").read_text() == "B"
            run(r.tree, "merge", "--ff-only", e)
            run(r.tree, "commit", "--allow-empty", "-qm", "test")
            assert "interrupted" in run(r.tree, "push", ok=False)
            assert run(remote, "rev-parse", ref) == e
            return
        if phase == "ambiguous":
            rewind_to(tmp_path, git, b)
            with pytest.raises(source.Refused):
                quick.execute("refresh", r.key, confirm=True)
            assert journal.exists() and registry.lookup(r.key) == r
            assert (r.tree / "file").read_text() == "B"
            return
    if phase == "manifest":
        rewind_to(tmp_path, git, b)
    if phase in ("newer", "diverged"):
        parent = c if phase == "newer" else b
        other = source.git(
            r.store,
            "-c",
            "user.name=T",
            "-c",
            "user.email=t@example.test",
            "commit-tree",
            b + "^{tree}",
            "-p",
            parent,
            "-m",
            "D",
        )
        real(r.store, "update-ref", tracking, other)
        if phase == "diverged":
            with pytest.raises(source.Refused):
                quick.execute("refresh", r.key, confirm=True)
            assert journal.exists() and real(r.store, "rev-parse", tracking) == other
            return
    restored = quick.execute("refresh", r.key, confirm=True)
    assert restored["head"] == b and restored["latest_head"] == c
    assert "separate Refresh" in restored["notice"]
    assert (r.tree / "file").read_text() == "B"
    assert not journal.exists()
    assert real(r.store, "rev-parse", tracking) == (other if phase == "newer" else c)
    if phase == "newer":
        return
    if phase == "legacy":
        assert quick.execute("refresh", r.key, confirm=True)["head"] == c
        assert (r.tree / "file").read_text() == "C"
        return
    assert_rewind_blocked(fixture, tmp_path, r, b, c, expire=phase == "tracked")


@pytest.mark.parametrize("legacy", [False, True])
def test_check_survives_expired_tracking(fixture, tmp_path, legacy):
    from orcan import quick_branch as branch

    _, _, update = fixture
    r = opened()
    c = update()
    assert quick.execute("check", r.key)["remote_head"] == c
    if legacy:
        source.git(r.store, "update-ref", "-d", branch.VERIFIED, c)
    assert_rewind_blocked(fixture, tmp_path, r, r.head, c, expire=True)


def rewind_to(tmp_path, git, b):
    api = tmp_path / "api"
    row = json.loads(api.read_text())
    row[4] = b
    api.write_text(json.dumps(row))
    git("update-ref", "refs/pull/1842/head", b)


def assert_rewind_blocked(fixture, tmp_path, r, b, c, *, expire):
    from orcan import quick_branch as branch

    env, git, _ = fixture
    run = private_push_transport(env, tmp_path)
    remote = tmp_path / "base.git"
    ref = branch.ref(r)
    run(remote, "update-ref", ref, b)
    rewind_to(tmp_path, git, b)
    if expire:
        tracking = branch.tracking(r)
        source.git(r.store, "update-ref", tracking, b)
        source.git(r.store, "reflog", "expire", "--expire=all", tracking)
    assert quick.execute("check", r.key)["remote_state"] == "rewritten"
    run(r.tree, "merge", "--ff-only", c)
    assert "rewound" in run(r.tree, "push", ok=False)
    assert run(remote, "rev-parse", ref) == b


def test_large_refresh_streams_gitlinks(fixture):
    env, git, update = fixture
    r = opened()
    repo = source.project("group/payments")
    blob = git("hash-object", "-w", "pyproject.toml")
    records = (
        b"".join(f"100644 {blob}\t{i:05d}-{'x' * 54}\0".encode() for i in range(9500))
        + f"160000 {r.head}\t".encode()
        + b"zz-\xff\n\tlink\0"
    )
    subprocess.run(
        ["/usr/bin/git", "update-index", "-z", "--index-info"],
        cwd=repo,
        env=env,
        input=records,
        check=True,
    )
    head = update()
    assert (
        len(
            subprocess.check_output(
                ["/usr/bin/git", "ls-files", "-v", "--stage", "-z"], cwd=repo, env=env
            )
        )
        > 1024**2
    )
    assert quick.execute("refresh", r.key, confirm=True)["head"] == head
    assert quick.execute("resume", r.key)["head"] == head
    assert not quick.branch.dirty(r)
    scratch = r.tree / os.fsdecode(b"zz-\xff\n\tlink") / "scratch"
    scratch.write_text("keep")
    assert quick.branch.dirty(r)
    update()
    with pytest.raises(source.Refused, match="populated"):
        quick.execute("refresh", r.key, confirm=True)
    assert scratch.read_text() == "keep"


def test_stream_limits_before_checkout(fixture, monkeypatch):
    _, git, update = fixture
    r = opened()
    (source.project("group/payments") / "new").write_text("new")
    git("add", "new")
    update()
    command = ["/usr/bin/python3", "-IBS", "-c", "print('x' * 1048577)"]
    with pytest.raises(source.Refused, match="Response limit"):
        source.run(command, r.tree)
    with pytest.raises(source.Refused, match="Truncated"):
        source.run(["/usr/bin/printf", "partial"], r.tree, nul_record=lambda _: None)
    real = source.run

    def oversized(args, path, *rest, **kwargs):
        if "ls-files" in args and kwargs.get("nul_record") and rest[-1]:
            args = command
        return real(args, path, *rest, **kwargs)

    before = source.git(r.tree, "write-tree")
    monkeypatch.setattr(source, "run", oversized)
    with pytest.raises(source.Refused, match="limit"):
        quick.execute("refresh", r.key, confirm=True)
    assert source.git(r.tree, "write-tree") == before
    assert source.git(r.tree, "rev-parse", "HEAD") == r.head
    assert not (r.folder / "refresh.json").exists()


def pr_metadata(r):
    return [
        int(r.pr),
        f"https://{r.host}/{r.repo}/pull/{r.pr}",
        r.repo,
        r.base_repo_id,
        "closed",
        True,
    ]


def test_lifecycle_cli(fixture, tmp_path):
    env, _, _ = fixture

    def cli(*args):
        return json.loads(subprocess.check_output([CLI, "lifecycle", *args], env=env, timeout=10))

    assert cli()["items"] == [] and not registry.registry()
    r = opened()
    second_project(tmp_path)
    quick.execute("add", r.key, "group/tools", mode="pr", pr="1842")
    quick.execute("add", r.key, "group/tools")
    r = registry.lookup(r.key)
    extra = r.attachments()[0]
    (extra.tree / "private").write_text("never emit")
    (r.tree / "ignored").write_text("never emit")
    shared = source.project("group/tools")
    outside = tmp_path / "outside"
    outside.write_bytes(b"a" * 65536)
    (r.tree / "linked").symlink_to(outside)
    os.link(outside, r.tree / "hard")
    before = snapshot_files(r.folder)
    original = snapshot_files(shared)
    local = cli()["items"][0]
    assert local["main_pr"] == "unchecked" and local["session"] == "unknown"
    assert local["extra_prs"] == ["team/tools#1842"] and local["shared_mounts"] == 1
    assert "local_work" not in local and "allocated_bytes" not in local
    assert not (tmp_path / "queries").exists()
    assert cli(r.key, "--remote")["items"][0]["main_pr"] == "unknown"
    # No head repository fields are available after the fork disappears.
    (tmp_path / "lifecycle").write_text(json.dumps(pr_metadata(r)))
    result = cli(r.name, "--remote", "--space", "--days", "2")
    row = result["items"][0]
    assert result["space_complete"] and row["main_pr"] == "merged"
    assert all(c["dirty"] for c in row["local_work"])
    expected = sum(
        p.stat().st_blocks * 512
        for p in r.tree.rglob("*")
        if not p.is_symlink() and p.is_file() and p.stat().st_nlink == 1
    )
    assert 0 < row["cleanup_estimate_bytes"] == expected < row["delete_estimate_bytes"]
    assert str(tmp_path) not in json.dumps(result) and "never emit" not in json.dumps(result)
    assert snapshot_files(r.folder) == before and snapshot_files(shared) == original
    assert (tmp_path / "queries").read_text().splitlines() == ["request", "request"]
    assert cli(r.key, "--remote")["items"][0]["main_pr"] == "merged"
    for args in (["--days", "0"], ["--apply"], ["--confirm"]):
        assert subprocess.run(
            [CLI, "lifecycle", *args], check=False, env=env, capture_output=True, timeout=5
        ).returncode
    quick.execute("archive", r.key, confirm=True)
    with pytest.raises(source.Refused):
        quick.execute("cleanup", r.key, confirm=True)
    assert (extra.tree / "private").read_text() == "never emit"
    # Interrupted updates do not have a reliable estimate.
    (r.folder / "refresh.json").write_text("{}")
    row = cli(r.key, "--space")["items"][0]
    assert row["interrupted"] == ["refresh"]
    assert row["cleanup_estimate_bytes"] is row["delete_estimate_bytes"] is None


def test_lifecycle_states_and_sessions(fixture, monkeypatch):
    from dataclasses import replace
    from datetime import UTC, datetime, timedelta

    from orcan import quick_lifecycle as life

    r = opened()
    meta = pr_metadata(r)
    monkeypatch.setattr(source, "api", lambda *a, **kw: meta)
    assert life.main_pr(r, 1) == "merged"
    meta[-1] = False
    assert life.main_pr(r, 1) == "closed"
    meta[-2] = "open"
    assert life.main_pr(r, 1) == "open"
    for i, bad in enumerate(
        [1843, "https://evil.invalid/team/payments-api/pull/1842", "wrong/name", 11, "other", True]
    ):
        old, meta[i] = meta[i], bad
        assert life.main_pr(r, 1) == "unknown"
        meta[i] = old
    assert life.main_pr(replace(r, host="else.invalid"), 1) == "unknown"
    assert life.main_pr(replace(r, base_repo_id=0), 1) == "unknown"

    path = r.folder / "review.json"

    def age(when):
        raw = json.loads(path.read_text())
        raw["updated"] = when.isoformat()
        registry.write(path, json.dumps(raw))

    now = datetime.now(UTC)
    age(now - timedelta(days=14))
    assert life.report()["items"][0]["inactive_hint"] is True
    assert life.report(days=15)["items"][0]["inactive_hint"] is False
    live = ["$7", "renamed", r.key, str(r.root)]
    for sessions, expected in [
        ([live], "live"),
        ([live, live], "unknown"),
        ([["$1", r.name, "", ""]], "unknown"),
    ]:
        monkeypatch.setattr(quick_tmux, "sessions", lambda rows=sessions: rows)
        row = life.report()["items"][0]
        assert row["session"] == expected and row["inactive_hint"] is None
    monkeypatch.setattr(quick_tmux, "sessions", list)
    for date in (now + timedelta(days=1), now.replace(tzinfo=None)):
        age(date)
        row = life.report()["items"][0]
        assert row["age_days"] is row["inactive_hint"] is None


def test_lifecycle_many_budget_and_identity(fixture, monkeypatch):
    from dataclasses import replace

    from orcan import quick_lifecycle as life

    r = opened()
    for i in range(1, 100):
        item = replace(r, pr=str(i), name=r.name if i == 1 else f"{i}-review")
        item.folder.mkdir(mode=0o700)
        item.save()
    (registry.registry() / ("f" * 64)).symlink_to(r.folder)
    calls = []

    def api(endpoint, fields, timeout):
        assert 0 < timeout <= 3
        calls.append(endpoint)
        raise TimeoutError

    monkeypatch.setattr(source, "api", api)
    monkeypatch.setattr(source, "git", lambda *args, **kw: pytest.fail("unexpected Git"))
    result = life.report(remote=True)
    assert len(result["items"]) == 100 and result["skipped_records"] == 1
    assert len(calls) == 5 and result["unchecked"] == 95
    assert sum(row["duplicate_name"] for row in result["items"]) == 2
    assert len({row["key"] for row in result["items"]}) == 100
    with pytest.raises(source.Refused, match="ambiguous"):
        life.report(r.name)
    clock = iter((0, 1, 7))
    with monkeypatch.context() as m:
        from types import SimpleNamespace

        m.setattr(life, "time", SimpleNamespace(monotonic=lambda: next(clock)))
        assert life.report(remote=True)["unchecked"] == 99
    entries, _ = life.inventory()
    changed = replace(r, status="archived")
    changed.save()
    with pytest.raises(source.Refused, match="changed"):
        quick_tmux.manage(None, r.key, expected=entries[r.key])
    with pytest.raises(source.Refused, match="changed"):
        quick.execute("cleanup", r.key, confirm=True, expected=entries[r.key])
    # CLI target resolved before replacement but locked after it.
    monkeypatch.setattr(registry, "find", lambda _: r)
    with pytest.raises(source.Refused, match="changed"):
        quick.execute("cleanup", r.key, confirm=True)
    assert r.tree.exists()


@pytest.mark.parametrize("phase", ["refresh", "check", "after-fetch"])
def test_observation_interrupted_before_remember(fixture, tmp_path, monkeypatch, phase):
    from orcan import quick_branch as branch
    from orcan import quick_refresh

    env, git, update = fixture
    r = opened()
    b = r.head
    if phase == "refresh":
        (source.project("group/payments") / "file").write_text("B")
        git("add", "file")
        b = update()
        original = quick_refresh.git

        def stop(*args, **kwargs):
            result = original(*args, **kwargs)
            if args[1:4] == ("read-tree", "-m", "-u"):
                raise Crash
            return result

        with monkeypatch.context() as m:
            m.setattr(quick_refresh, "git", stop)
            with pytest.raises(Crash):
                quick.execute("refresh", r.key, confirm=True)

    c = update()
    original_fetch = source.fetch

    def stop_fetch(*args):
        original_fetch(*args)
        raise Crash

    def stop_remember(review, tip):
        assert tip == c
        if phase == "check":
            raise OSError("ref write failed")
        raise Crash

    with monkeypatch.context() as m:
        m.setattr(branch, "remember", stop_remember)
        if phase == "after-fetch":
            m.setattr(source, "fetch", stop_fetch)
        with pytest.raises(OSError if phase == "check" else Crash):
            quick.execute("refresh" if phase == "refresh" else "check", r.key, confirm=True)

    run = private_push_transport(env, tmp_path)
    remote = tmp_path / "base.git"
    ref = branch.ref(r)
    run(remote, "update-ref", ref, b)
    rewind_to(tmp_path, git, b)
    if phase == "refresh":
        with pytest.raises(source.Refused):
            quick.execute("refresh", r.key, confirm=True)
        assert (r.folder / "refresh.json").exists()
        assert (r.tree / "file").read_text() == "B"
        assert branch.verified(r) == c
        run(remote, "update-ref", ref, c)
        rewind_to(tmp_path, git, c)
        assert quick.execute("refresh", r.key, confirm=True)["latest_head"] == c
        run(remote, "update-ref", ref, b)
        rewind_to(tmp_path, git, b)
    run(r.tree, "merge", "--ff-only", c)
    if phase != "refresh":
        assert "interrupted" in run(r.tree, "push", ok=False).lower()
    assert quick.execute("check", r.key)["remote_state"] == "rewritten"
    assert "rewound" in run(r.tree, "push", ok=False)
    assert run(remote, "rev-parse", ref) == b


def test_observation_transport_retry_and_identity(fixture, monkeypatch):
    from orcan import quick_branch as branch

    _, _, update = fixture
    r = opened()
    marker = r.folder / "observation.json"
    first = update()

    def fail(*args):
        assert json.loads(marker.read_text())["tip"] == first
        raise TimeoutError

    with monkeypatch.context() as m:
        m.setattr(source, "fetch", fail)
        with pytest.raises(TimeoutError):
            quick.execute("check", r.key)
    assert not marker.exists()
    second = update()
    assert quick.execute("check", r.key)["latest_head"] == second
    assert branch.verified(r) == second

    third = update()
    with monkeypatch.context() as m:

        def stop(*args):
            raise Crash

        m.setattr(branch, "remember", stop)
        with pytest.raises(Crash):
            quick.execute("check", r.key)
    assert quick.execute("status", r.key)["observation_pending"]
    assert json.loads(marker.read_text())["tip"] == third
    saved = marker.read_text()
    record = json.loads(saved)
    record["owner"][0] = "f" * 64
    registry.write(marker, json.dumps(record))
    with pytest.raises(source.Refused, match="Interrupted PR observation"):
        quick.execute("check", r.key)
    assert json.loads(marker.read_text()) == record
    assert branch.verified(r) == second
    registry.write(marker, saved)
    assert quick.execute("check", r.key)["remote_state"] == "verified"
    assert not marker.exists() and branch.verified(r) == third


@pytest.mark.parametrize("case", ["forward", "unrelated", "before-again", "after-again", "timeout"])
def test_observation_missing_pin(fixture, tmp_path, monkeypatch, case):
    from orcan import quick_branch as branch

    env, git, update = fixture
    r = opened()
    marker = r.folder / "observation.json"
    c = update()
    fetch = source.fetch

    def stop(*args):
        raise Crash

    with monkeypatch.context() as m:
        m.setattr(source, "fetch", stop)
        with pytest.raises(Crash):
            quick.execute("check", r.key)
    assert json.loads(marker.read_text())["tip"] == c
    assert not source.git(r.store, "for-each-ref", "refs/quick/pins/" + c)
    if case == "unrelated":
        git("switch", "-q", "--detach", r.head)
    (source.project("group/payments") / "note").write_text("D")
    git("add", "note")
    d = update()
    tip = d
    if case in ("before-again", "after-again", "timeout"):

        def interrupt(*args):
            if case == "after-again":
                fetch(*args)
            if case == "timeout":
                raise TimeoutError
            raise Crash

        with monkeypatch.context() as m:
            m.setattr(source, "fetch", interrupt)
            with pytest.raises(TimeoutError if case == "timeout" else Crash):
                quick.execute("check", r.key)
        assert c in marker.read_text()
        if case == "before-again":
            tip = update()
        if case == "after-again":
            rewind_to(tmp_path, git, c)
            assert quick.execute("check", r.key)["remote_state"] == "rewritten"
            assert branch.verified(r) == d
            return
    if case == "unrelated":
        for _ in range(2):
            with pytest.raises(source.Refused, match="ancestry"):
                quick.execute("check", r.key)
            assert c in marker.read_text() and not branch.verified(r)
        run = private_push_transport(env, tmp_path)
        remote = tmp_path / "base.git"
        run(remote, "update-ref", branch.ref(r), d)
        run(r.tree, "merge", "--ff-only", d)
        run(r.tree, "commit", "--allow-empty", "-qm", "fixture")
        assert "interrupted" in run(r.tree, "push", ok=False).lower()
        assert run(remote, "rev-parse", branch.ref(r)) == d
        return
    assert quick.execute("check", r.key)["remote_state"] == "verified"
    assert branch.verified(r) == tip and not marker.exists()
    assert source.git(r.tree, "rev-parse", "HEAD") == r.head


def context_cli(env, *args, ok=True):
    result = subprocess.run([CLI, *args], capture_output=True, env=env, timeout=12, check=False)
    if not ok:
        assert result.returncode == 1 and not result.stdout
        return result.stderr.decode()
    assert result.returncode == 0, result.stderr
    assert len(result.stdout) < 49152
    return json.loads(result.stdout)


def test_context_incremental(fixture, tmp_path):
    env, _, update = fixture
    r = opened()
    here = dict(env, ORCAN_QUICK_REVIEW=r.key)
    assert "name" in context_cli(env, "context", ok=False)
    start = context_cli(here, "context")
    assert start["full_review"] and start["commits"] == [r.head]
    assert not start["dirty"] and "remote" not in start
    mark = (
        "mark-reviewed",
        r.name,
        "--base",
        r.base,
        "--head",
        r.head,
        "--base-branch",
        r.base_branch,
    )
    context_cli(env, *mark)
    marker = r.folder / "reviewed.json"
    before = marker.read_bytes()
    quick.execute("resume", r.key)
    assert context_cli(here, "context")["commits"] == []
    second_project(tmp_path)
    other = quick.execute("open", "group/tools", "1842")
    foreign = context_cli(here, "context", other["name"])
    assert foreign["pr"] == r.pr and foreign["reviewed"] is None
    h1 = update()
    quick.execute("refresh", r.key, confirm=True)
    h2 = update()
    quick.execute("refresh", r.key, confirm=True)
    assert "changed" in context_cli(env, *mark, ok=False)
    assert marker.read_bytes() == before
    delta = context_cli(here, "context")
    assert not delta["full_review"] and delta["range"] == r.head + ".." + h2
    assert delta["commits"] == [h2, h1]
    api = tmp_path / "api"
    row = json.loads(api.read_text())
    row[3] = r.head
    api.write_text(json.dumps(row))
    quick.execute("refresh", r.key, confirm=True)
    moved = context_cli(here, "context")
    assert moved["full_review"] and moved["reason"] == "base_changed"
    assert moved["range"] == r.head + ".." + h2


def test_context_local_and_uncertain(fixture, tmp_path):
    env, _, _ = fixture
    r = opened()
    context_cli(
        env,
        "mark-reviewed",
        r.key,
        "--base",
        r.base,
        "--head",
        r.head,
        "--base-branch",
        r.base_branch,
    )
    marker = r.folder / "reviewed.json"
    data = json.loads(marker.read_text())
    data["head"] = "a" * 40
    marker.write_text(json.dumps(data))
    source.git(
        r.tree,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=t@example.test",
        "commit",
        "-qm",
        "local",
        "--allow-empty",
    )
    (r.tree / "private").write_text("PRIVATE_BODY")
    result = context_cli(env, "context", r.name)
    assert result["full_review"] and result["reason"] == "invalid_pins"
    assert result["local_head"] != result["head"] and result["dirty"]
    assert result["commits"] == [r.head] and "PRIVATE_BODY" not in json.dumps(result)
    # A real pin still cannot justify an incremental range backwards.
    data["head"] = result["local_head"]
    marker.write_text(json.dumps(data))
    source.git(r.store, "update-ref", "refs/quick/pins/" + data["head"], data["head"])
    uncertain = context_cli(env, "context", r.name)
    assert uncertain["full_review"] and uncertain["reason"] == "unproven_history"
    marker.unlink()
    outside = tmp_path / "outside"
    outside.write_text("KEEP")
    marker.symlink_to(outside)
    assert context_cli(env, "context", r.name)["reason"] == "invalid_marker"
    context_cli(
        env,
        "mark-reviewed",
        r.key,
        "--base",
        r.base,
        "--head",
        r.head,
        "--base-branch",
        r.base_branch,
        ok=False,
    )
    assert outside.read_text() == "KEEP"


def test_context_remote(fixture, tmp_path):
    env, _, _ = fixture
    r = opened()
    gh = Path(env["PATH"].split(os.pathsep)[0]) / "gh"
    gh.write_text("""#!/bin/bash
set -eu
[[ "$1 $2 $3" == "api --hostname git.example.test" && $5 == --jq ]]
echo "$4" >> "$HOME/requests"
case "$4" in
  repos/team/payments-api/pulls/1842) part=meta ;;
  repos/team/payments-api/pulls/1842/reviews?per_page=4) part=reviews ;;
  repos/team/payments-api/pulls/1842/comments?per_page=4) part=comments ;;
  repos/team/payments-api/commits/$PIN/check-runs?per_page=4) part=checks ;;
  repos/team/payments-api/commits/$PIN/status?per_page=4) part=status ;;
  *) exit 2 ;;
esac
jq -c "$6" "$HOME/$part"
""")
    gh.chmod(0o700)
    env = dict(env, PIN=r.head)

    def save(name, obj):
        (tmp_path / name).write_text(json.dumps(obj))

    text = "UNTRUSTED\x1b[0m\n\u202e$(touch " + str(tmp_path / "escaped") + ")" + "x" * 4096
    meta = {
        "number": 1842,
        "html_url": f"https://{r.host}/{r.repo}/pull/{r.pr}",
        "base": {"repo": {"id": r.base_repo_id}, "sha": r.base, "ref": r.base_branch},
        "head": {"repo": {"id": r.head_repo_id}, "sha": r.head, "ref": r.head_branch},
        "title": text,
        "body": text,
    }
    save("meta", meta)
    save("reviews", [{"commit_id": r.base, "state": "COMMENTED", "body": text}] * 4)
    save("comments", [{"original_commit_id": r.head, "path": "file", "body": "note"}])
    save("checks", {"check_runs": [{"head_sha": r.head, "name": "test", "conclusion": "success"}]})
    save("status", {"sha": r.head, "statuses": [{"context": "build", "state": "pending"}]})
    requests = tmp_path / "requests"
    before = set(r.folder.iterdir())
    record = (r.folder / "review.json").read_bytes()
    context_cli(env, "context", r.name)
    assert not requests.exists()
    cmd = ("context", r.name, "--remote")
    remote = context_cli(env, *cmd)["remote"]
    assert len(requests.read_text().splitlines()) == 5 and remote["untrusted"]
    assert remote["warnings"] == ["text truncated", "reviews truncated"]
    assert remote["title"].isprintable() and len(remote["description"]) == 640
    assert remote["comments"][0]["text"] == "note" and remote["reviews"][0]["sha"] == r.base
    assert remote["checks"][0]["text"] == "success" and remote["statuses"][0]["text"] == "pending"
    assert not (tmp_path / "escaped").exists() and set(r.folder.iterdir()) == before
    assert (r.folder / "review.json").read_bytes() == record
    assert "UNTRUSTED" not in (r.root / "AGENTS.md").read_text()
    save("status", {"sha": r.base, "statuses": [{"context": "other", "state": "success"}]})
    (tmp_path / "checks").unlink()
    bad = context_cli(env, *cmd)["remote"]
    assert bad["warnings"][-2:] == ["checks unavailable", "statuses unavailable"]
    assert "checks" not in bad and "statuses" not in bad
    meta["head"]["sha"] = r.base
    save("meta", meta)
    changed = context_cli(env, *cmd)["remote"]
    assert "title" not in changed and "changed" in changed["warnings"][0]
    assert len(requests.read_text().splitlines()) == 11
    (tmp_path / "meta").unlink()
    assert context_cli(env, *cmd)["remote"]["warnings"] == ["PR unavailable"]


def test_context_budget(fixture, monkeypatch):
    from types import SimpleNamespace

    from orcan import quick_context

    _, git, update = fixture
    for _ in range(40):
        git("commit", "--allow-empty", "-qm", "fixture")
    update()
    r = opened()
    times = iter([0, 0, 1, 6, 7, 8])
    calls = []

    def api(endpoint, fields, *, timeout):
        calls.append(timeout)
        if endpoint.endswith("/reviews?per_page=4"):
            return []
        return [
            1842,
            f"https://{r.host}/{r.repo}/pull/{r.pr}",
            10,
            r.base,
            r.base_branch,
            10,
            r.head,
            r.head_branch,
            "Title",
            None,
        ]

    monkeypatch.setattr(quick_context, "time", SimpleNamespace(monotonic=lambda: next(times)))
    monkeypatch.setattr(source, "api", api)
    result = quick.execute("context", r.key, remote=True)
    assert result["truncated"] and len(result["commits"]) == 40
    assert result["commits"][0] == r.head
    assert calls == [6, 5]
    assert result["remote"]["warnings"] == [
        "comments unavailable",
        "checks unavailable",
        "statuses unavailable",
    ]


def test_context_resume_headers(fixture, tmp_path):
    env, _, _ = fixture
    r = opened()
    folder = r.root / ".orcan"
    path = folder / "session-brief.md"

    def read():
        data = context_cli(env, "context", r.name)
        assert data["state"] == "active" and data["suggestion"]
        assert "SECRET" not in json.dumps(data)
        return data["brief"]

    assert read() is None
    folder.mkdir(exist_ok=True)
    (folder / "brief-history").mkdir()
    (folder / "brief-history" / "old.md").write_text("Project: SECRET")
    path.write_text("Project: Work\x1b\u202e one\rNext: Fix\u2028SECRET\nNext: SECRET")
    assert read() == {"Project": "Work one", "Next": "Fix"}
    path.write_text("Project: New\nNext: " + "x" * 300 + "\nSECRET")
    assert read() == {"Project": "New", "Next": "x" * 179 + "…"}
    path.write_text("Project: SECRET" + "x" * 8192)
    assert read() is None
    path.unlink()
    outside = tmp_path / "session-brief.md"
    outside.write_text("Project: SECRET")
    path.symlink_to(outside)
    assert read() is None
    path.unlink()
    os.link(outside, path)
    assert read() is None
    path.unlink()
    os.mkfifo(path)
    assert read() is None
    folder.rename(r.root / "stored")
    folder.symlink_to(tmp_path)
    assert read() is None
    assert outside.read_text() == "Project: SECRET"


def test_context_replaced_preview(fixture):
    from orcan.quick_refresh import identity

    r = opened()
    preview = (identity(r), None)
    r.root.rename(r.folder / "original")
    shutil.copytree(r.folder / "original", r.root, symlinks=True)
    with pytest.raises(source.Refused, match="Review changed"):
        quick.execute(
            "mark-reviewed",
            r.key,
            expected=r,
            revision=(r.base, r.head, r.base_branch),
            preview=preview,
        )
    assert not (r.folder / "reviewed.json").exists()


def test_context_changed_base_branch(fixture, tmp_path):
    env, _, update = fixture
    r = opened()
    cmd = ("mark-reviewed", r.name, "--base", r.base, "--head", r.head)
    missing = subprocess.run([CLI, *cmd], env=env, capture_output=True, timeout=10, check=False)
    assert missing.returncode == 2 and b"--base-branch" in missing.stderr
    old = (*cmd, "--base-branch", r.base_branch)
    context_cli(env, *old)
    marker = r.folder / "reviewed.json"
    before = marker.read_bytes()
    api = tmp_path / "api"
    row = json.loads(api.read_text())
    row[5] = "another-base"
    api.write_text(json.dumps(row))
    quick.execute("check", r.key)
    quick.execute("refresh", r.key, confirm=True)
    data = context_cli(env, "context", r.name)
    assert data["reason"] == "base_changed" and data["base_branch"] == "another-base"
    assert (data["base"], data["head"]) == (r.base, r.head)
    assert "base branch changed" in context_cli(env, *old, ok=False)
    assert marker.read_bytes() == before
    context_cli(env, *cmd, "--base-branch", data["base_branch"])
    assert context_cli(env, "context", r.name)["commits"] == []
    new = update()
    row[4] = new
    api.write_text(json.dumps(row))
    quick.execute("refresh", r.key, confirm=True)
    delta = context_cli(env, "context", r.name)
    assert delta["reason"] == "incremental" and delta["commits"] == [new]


@pytest.mark.parametrize("target", ["base", "head", "previous"])
def test_context_pin_integrity(fixture, target):
    env, _, update = fixture
    r = opened()
    cmd = ("mark-reviewed", r.name, "--base-branch", r.base_branch, "--base", r.base, "--head")
    context_cli(env, *cmd, r.head)
    marker = r.folder / "reviewed.json"
    before = marker.read_bytes()
    head = r.head
    if target == "previous":
        head = update()
        quick.execute("refresh", r.key, confirm=True)
    sha = r.base if target == "base" else r.head
    ref = "refs/quick/pins/" + sha
    other = r.head if target == "base" else r.base
    for args in ((ref, other), ("-d", ref)):
        source.git(r.store, "update-ref", *args)
        result = context_cli(env, "context", r.name)
        assert result["full_review"] and result["reason"] == "invalid_pins"
        assert result["range"] == r.base + ".." + head and result["commits"]
        assert "Git pins" in result["suggestion"]
        assert "Git pins" in context_cli(env, *cmd, head, ok=False)
        assert marker.read_bytes() == before
    source.git(r.store, "update-ref", ref, sha)
    context_cli(env, *cmd, head)
    assert context_cli(env, "context", r.key)["reason"] == "incremental"


def test_workspace_preview_reads_only_selected(fixture, tmp_path, monkeypatch, capsys):
    import io
    import runpy
    import sys

    from orcan import quick_context

    env, _, _ = fixture
    cfg = Path(env["ORCAN_CONFIG"])
    rows = []
    for name in ("alpha", "beta"):
        root = tmp_path / name
        (root / ".orcan").mkdir(parents=True)
        (root / ".orcan/session-brief.md").write_text(f"Project: {name}\nNext: Test\nPRIVATE_BODY")
        rows.append({"name": name, "root": str(root)})
    cfg.write_text(json.dumps({"workspaces": rows}))
    monkeypatch.setattr(sys, "path", list(sys.path))
    menu = runpy.run_path(str(BIN / "orcan-workspaces"))["session_menu"]
    calls = []
    real = os.open

    def track(path, *args, **kwargs):
        if path == "session-brief.md":
            calls.append(path)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", track)
    for preview in (False, True):
        monkeypatch.setattr(sys, "stdin", io.StringIO("client\t24\t$0\n"))
        assert menu("client", preview) == 0
        output = capsys.readouterr().out
        assert not calls and "PRIVATE_BODY" not in output
    token = output.splitlines()[1].split("\t")[1]
    assert quick_context.preview_fields(token) == ("beta", {"Project": "beta", "Next": "Test"})
    assert len(calls) == 1
    brief = tmp_path / "beta/.orcan/session-brief.md"
    brief.unlink()
    brief.symlink_to(tmp_path / "alpha/.orcan/session-brief.md")
    assert quick_context.preview_fields(token) == ("beta", None)
    rows[1]["root"] = str(tmp_path / "alpha")
    cfg.write_text(json.dumps({"workspaces": rows}))
    with pytest.raises(source.Refused):
        quick_context.preview_fields(token)


def test_workspace_preview_group_writable_root(fixture, tmp_path):
    from orcan import quick_context

    env, _, _ = fixture
    root = tmp_path / "ordinary"
    folder = root / ".orcan"
    brief = folder / "session-brief.md"
    folder.mkdir(parents=True)
    brief.write_text("Project: Local\nNext: Verify\nPRIVATE")
    root.chmod(0o775)
    folder.chmod(0o755)
    brief.chmod(0o600)
    ws = {"name": "demo", "root": str(root)}
    Path(env["ORCAN_CONFIG"]).write_text(json.dumps({"workspaces": [ws]}))
    target = ("demo", str(root), "demo")
    token = quick_context.preview_token(target, None)
    assert token != "unavailable"
    assert quick_context.preview_fields(token) == ("demo", {"Project": "Local", "Next": "Verify"})
    folder.chmod(0o775)
    assert quick_context.preview_fields(token) == ("demo", None)
    folder.chmod(0o755)
    root.chmod(0o777)
    assert quick_context.preview_token(target, None) == "unavailable"
    with pytest.raises(source.Refused):
        quick_context.preview_fields(token)
    root.chmod(0o775)
    original = tmp_path / "original"
    root.rename(original)
    root.symlink_to(original)
    assert quick_context.preview_token(target, None) == "unavailable"
    root.unlink()
    root.mkdir()
    with pytest.raises(source.Refused):
        quick_context.preview_fields(token)

    r = opened()
    r.root.chmod(0o775)
    live = ["$1", "123", "review", r.key, r.name, str(r.root)]
    assert quick_context.preview_token(None, live) == "unavailable"
