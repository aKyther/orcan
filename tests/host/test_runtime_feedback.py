"""Workspace metadata and session failures must remain visible to sync callers."""

import importlib.machinery
import importlib.util
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "docker/rootfs/usr/local/bin"


def test_runtime_reconcile_propagates_tmux_failure(monkeypatch, capsys):
    loader = importlib.machinery.SourceFileLoader(
        "runtime_feedback", str(RUNTIME / "orcan-runtime-reconcile")
    )
    module = importlib.util.module_from_spec(
        importlib.util.spec_from_loader(loader.name, loader)
    )
    loader.exec_module(module)
    monkeypatch.setattr(module.sys, "argv", ["orcan-runtime-reconcile"])
    monkeypatch.setattr(module, "load_config", lambda _: {})
    report = SimpleNamespace(
        workspaces=[],
        stale_workspace_dirs_removed=[],
        total_repos=lambda: 0,
        changed=lambda: False,
    )
    monkeypatch.setattr(module, "apply_workspaces", lambda *_: report)
    monkeypatch.setattr(
        module.subprocess, "run", lambda *_a, **_kw: SimpleNamespace(returncode=7)
    )
    assert module.main() == 7
    assert "tmux session reconcile failed" in capsys.readouterr().err


@pytest.mark.integration
@pytest.mark.parametrize("failure", ["bootstrap", "attach", "missing-root"])
def test_session_reconcile_aborts_before_pruning_on_incomplete_state(tmp_path, failure):
    config = tmp_path / "config.json"
    config.write_text("{}")
    workspace = tmp_path / "workspace"
    if failure != "missing-root":
        workspace.mkdir()
    calls = tmp_path / "calls"
    script = r"""
orcan-workspaces(){
 if [ "$FAILURE" = bootstrap ]; then echo bootstrap-failed >&2; return 2; fi
 printf 'fixture\t%s\tfixture\n' "$WORKSPACE"
}
cursor-tmux-workspace-attach(){ echo attach-failed >&2; return 7; }
tmux(){ printf '%s\n' "$*" >> "$CALLS"; printf 'fixture\n'; }
set -- --prune-orphans
source "$SCRIPT"
"""
    result = subprocess.run(
        ["bash", "-c", script],
        cwd=ROOT,
        check=False,
        env={
            **os.environ,
            "ORCAN_CONFIG": str(config),
            "WORKSPACE": str(workspace),
            "FAILURE": failure,
            "CALLS": str(calls),
            "SCRIPT": str(RUNTIME / "orcan-tmux-reconcile-sessions"),
        },
        text=True,
        capture_output=True,
        timeout=5,
    )
    assert result.returncode != 0
    assert not calls.exists()
    assert (
        failure.split("-")[0] in result.stderr
        or "workspace root unavailable" in result.stderr
    )


@pytest.mark.integration
@pytest.mark.parametrize(
    "mode,expected",
    [
        ("list-error", 6),
        ("kill-error", 7),
        ("marker-error", 8),
        ("permission", 1),
        ("no-server", 0),
        ("missing-socket", 0),
        ("success", 0),
        ("server-lost", 1),
    ],
)
def test_orphan_phase_propagates_errors_and_distinguishes_absent_server(
    tmp_path, mode, expected
):
    config = tmp_path / "config.json"
    config.write_text("{}")
    killed = tmp_path / "killed"
    script = r"""
orcan-workspaces(){ if [ "$MODE" = server-lost ]; then printf 'fixture\t%s\tfixture\n' "$WORKSPACE";fi;return 0; }
cursor-tmux-workspace-attach(){ return 0; }
tmux(){
 case "$3" in
  list-sessions)
   case "$MODE" in
    list-error) echo fixture-list-error >&2; return 6;;
    permission) echo 'error connecting to /fixture/socket (Permission denied)' >&2; return 1;;
    no-server|server-lost) echo 'no server running on /fixture/socket' >&2; return 1;;
    missing-socket) echo 'error connecting to /fixture/socket (No such file or directory)' >&2; return 1;;
   esac
   printf 'orphan\nunmanaged\n';;
  show-environment)
   if [ "$MODE" = marker-error ]; then echo fixture-marker-error >&2; return 8;fi
   if [ "$5" = '=unmanaged' ]; then echo 'unknown variable: ORCAN_WORKSPACE_NAME' >&2; return 1;fi;;
  kill-session)
   printf '%s\n' "$5" >> "$KILLED"
   if [ "$MODE" = kill-error ]; then echo fixture-kill-error >&2; return 7;fi;;
 esac
}
set -- --prune-orphans
source "$SCRIPT"
"""
    result = subprocess.run(
        ["bash", "-c", script],
        cwd=ROOT,
        check=False,
        env={
            **os.environ,
            "ORCAN_CONFIG": str(config),
            "MODE": mode,
            "KILLED": str(killed),
            "WORKSPACE": str(tmp_path),
            "SCRIPT": str(RUNTIME / "orcan-tmux-reconcile-sessions"),
        },
        text=True,
        capture_output=True,
        timeout=5,
    )
    assert result.returncode == expected, result.stderr
    if mode == "list-error":
        assert "fixture-list-error" in result.stderr
    if mode == "kill-error":
        assert "fixture-kill-error" in result.stderr
    if mode in {
        "list-error",
        "marker-error",
        "permission",
        "no-server",
        "missing-socket",
        "server-lost",
    }:
        assert not killed.exists()
    else:
        assert killed.read_text().splitlines() == ["=orphan"]
    assert ("removed orphaned" in result.stderr) == (mode == "success")


@pytest.mark.integration
@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux unavailable")
def test_private_tmux_reconcile_handles_absent_server_and_only_prunes_managed_orphans(tmp_path):
    config = tmp_path / "config.json"
    config.write_text("{}")
    script = r"""
orcan-workspaces(){ return 0; }
tmux(){ command tmux -S "$SOCKET" "$@"; }
if [ "$PRUNE" = 1 ]; then set -- --prune-orphans; else set --; fi
source "$SCRIPT"
"""

    # Unix-domain socket paths must stay short even with Orcan's deep TMPDIR.
    with tempfile.TemporaryDirectory(prefix="orcan-tmux-", dir="/tmp") as directory:
        socket = Path(directory) / "tmux.sock"
        prefix = ["tmux", "-S", str(socket), "-f", "/dev/null"]

        def tmux(*arguments, check=True):
            return subprocess.run(
                [*prefix, *arguments],
                capture_output=True,
                text=True,
                timeout=5,
                check=check,
            )

        def reconcile(prune):
            result = subprocess.run(
                ["bash", "-c", script],
                cwd=ROOT,
                env={
                    **os.environ,
                    "ORCAN_CONFIG": str(config),
                    "TMUX_CONF": "/dev/null",
                    "SOCKET": str(socket),
                    "PRUNE": str(int(prune)),
                    "SCRIPT": str(RUNTIME / "orcan-tmux-reconcile-sessions"),
                },
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            assert result.returncode == 0, result.stderr

        reconcile(prune=True)
        assert not socket.exists()

        try:
            tmux("new-session", "-d", "-s", "managed", "sleep 60")
            tmux("new-session", "-d", "-s", "unmanaged", "sleep 60")
            tmux(
                "set-environment", "-t", "=managed", "ORCAN_WORKSPACE_NAME", "old-workspace"
            )
            reconcile(prune=False)
            assert tmux("has-session", "-t", "=managed").returncode == 0

            reconcile(prune=True)
            assert tmux("has-session", "-t", "=unmanaged").returncode == 0
            assert tmux("has-session", "-t", "=managed", check=False).returncode == 1
        finally:
            tmux("kill-server", check=False)


@pytest.mark.integration
@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux unavailable")
@pytest.mark.parametrize("project_count", [0, 1, 2])
def test_new_workspace_tabs_start_in_sole_project_without_moving_existing_panes(
    tmp_path, project_count
):
    import json
    import shlex

    root = tmp_path / "workspace"
    root.mkdir()
    projects = []
    for index in range(project_count):
        path = tmp_path / f"project {index} #{{session_name}};"
        path.mkdir()
        projects.append({"name": f"project-{index}", "path": str(path)})
    expected = projects[0]["path"] if project_count == 1 else str(root)
    config = tmp_path / "runtime.json"
    titles = {
        0: ["legacy-1", "legacy-2"],
        1: ["QA '#{session_name}';", "reviewer-2"],
        2: ["assistant", "coder", "reviewer"],
    }[project_count]
    layout = ({"initial_window_names": titles} if project_count
              else {"initial_windows": 2, "window_prefix": "legacy"})
    fixture = {
        "workspaces": [{"name": "Workspace", "root": str(root), "projects": projects}],
        "tmux": layout,
    }
    config.write_text(json.dumps(fixture))
    tmux_config = tmp_path / "tmux.conf"
    tmux_config.write_text("set-option -g default-command 'exec sleep 30'\n")
    history = ROOT / "docker/rootfs/etc/orcan/shell/workspace-history.sh"
    script = (RUNTIME / "cursor-tmux-workspace-attach").read_text().replace(
        ". /etc/orcan/shell/workspace-history.sh", f". {shlex.quote(str(history))}"
    ).replace(
        'sys.path.insert(0, "/usr/local/lib")',
        f"sys.path.insert(0, {str(ROOT / 'docker/rootfs/usr/local/lib')!r})",
    )
    with tempfile.TemporaryDirectory(prefix="orcan-tmux-", dir="/tmp") as directory:
        socket = Path(directory) / "tmux.sock"
        endpoint = [shutil.which("tmux"), "-S", str(socket)]
        env = os.environ | {
            "HOME": str(tmp_path),
            "SOCKET": str(socket),
            "SHELL": shutil.which("bash"),
            "TMUX": "",
            "TMUX_CONF": str(tmux_config),
            "ORCAN_CONFIG": str(config),
            "ORCAN_TMUX_ATTACH": "0",
            "ORCAN_TMUX_SWITCH_CLIENT": "",
            "PYTHONPATH": str(ROOT / "docker/rootfs/usr/local/lib"),
        }

        def ensure(session="ws", *, conflict=False):
            result = subprocess.run(
                ["bash", "-c", 'tmux() { command tmux -S "$SOCKET" "$@"; }\n' + script,
                 "--", session, str(root), "Workspace"],
                env=env, capture_output=True, text=True, timeout=10, check=False,
            )
            if conflict:
                assert result.returncode == 73 and "Session name in use" in result.stderr, result
            else:
                assert result.returncode == 0 and socket.exists(), result.stderr

        def tmux(*args, check=True):
            result = subprocess.run(
                [*endpoint, *args], env=env, capture_output=True, text=True,
                timeout=10, check=False,
            )
            if check:
                assert result.returncode == 0, result.stderr
            return result.stdout.rstrip("\n")

        try:
            ensure()
            windows = tmux("list-windows", "-t", "=ws:", "-F", "#{window_id} #{window_name}")
            assert [line.partition(" ")[2] for line in windows.splitlines()] == titles
            first = windows.split()[0]
            assert tmux("display-message", "-t", "ws", "-p", "#{window_id}") == first
            assert tmux("show-options", "-wv", "-t", first, "automatic-rename") == "off"
            assert tmux("list-panes", "-s", "-t", "=ws:", "-F", "#{pane_current_path}").splitlines() == [
                expected,
            ] * len(titles)
            assert tmux("show-environment", "-t", "=ws", "ORCAN_WORKSPACE_ROOT") == (
                f"ORCAN_WORKSPACE_ROOT={root}"
            )
            tmux("respawn-pane", "-k", "-t", "ws:1.0", "-c", str(tmp_path), "sleep 30")
            config.write_text(json.dumps(fixture | {"tmux": {"initial_window_names": ["replacement"]}}))
            ensure()
            assert tmux("list-windows", "-t", "=ws:", "-F", "#{window_id} #{window_name}") == windows
            assert tmux("display-message", "-p", "-t", "ws:1.0", "#{pane_current_path}") == str(
                tmp_path
            )
            # A (new) menu target may share its name with an unrelated live session.
            tmux("new-session", "-ds", "demo", "sleep 30")

            def snapshot():
                return (
                    tmux("list-panes", "-s", "-t", "=demo:", "-F", "#{session_id} #{pane_id}"),
                    tmux("show-environment", "-t", "=demo"),
                )

            for key, value in (
                (None, None),
                ("ORCAN_WORKSPACE_ROOT", str(root)),
                ("ORCAN_WORKSPACE_NAME", "Other"),
                ("ORCAN_QUICK_REVIEW", "a" * 64),
            ):
                if key:
                    tmux("set-environment", "-t", "=demo", key, value)
                if key == "ORCAN_QUICK_REVIEW":
                    tmux("set-environment", "-t", "=demo", "ORCAN_WORKSPACE_NAME", "Workspace")
                before = snapshot()
                ensure("demo", conflict=True)
                assert snapshot() == before
            ensure("fresh")
            assert tmux("list-windows", "-t", "=fresh:", "-F", "#{window_name}") == "replacement"
        finally:
            tmux("kill-server", check=False)
