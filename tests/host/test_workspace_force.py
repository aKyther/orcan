"""Dirty worktree removal stays local to an explicit save attempt."""

import json
import os
import pty
import select
import signal
import subprocess
import termios
import time
from pathlib import Path

import pyte
import pytest
from git_worktrees import create_worktree, load_manifest
from workspace_draft import WorkspaceDraft

from ._scripts_loader import load_script

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.integration


@pytest.fixture
def setup(tmp_path, monkeypatch, tracked_git_repo_factory):
    home = tmp_path / "home"
    home.mkdir()
    config = home / "orcan.config.json"
    env = {
        "TERM": "xterm-256color",
        "LANG": "C.UTF-8",
        "HOME": str(tmp_path),
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "ORCAN_HOME": str(home),
        "ORCAN_DATA": str(home),
        "ORCAN_CONFIG_FILE": str(config),
        "ORCAN_PROJECTS_ROOT": str(tmp_path / "sandbox"),
        "ORCAN_NAMED_INSTANCE": "",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)

    def create(names=("api",), instance=""):
        env["ORCAN_NAMED_INSTANCE"] = instance
        monkeypatch.setenv("ORCAN_NAMED_INSTANCE", instance)
        projects = []
        for name in names:
            repo = tracked_git_repo_factory(tmp_path / name)
            (repo / ".gitignore").write_text("ignored\n")
            subprocess.run(["git", "-C", repo, "add", ".gitignore"], check=True, env=env)
            subprocess.run(["git", "-C", repo, "commit", "-qm", "fixture"], check=True, env=env)
            wt = create_worktree(
                repo,
                workspace="lab",
                project=name,
                branch="test-" + name,
                start_point="main",
                managed=True,
            )
            projects.append({"name": name, "path": str(wt.path)})
        config.write_text(json.dumps({"workspaces": [{"name": "lab", "projects": projects}]}))
        return WorkspaceDraft(config), [Path(p["path"]) for p in projects]

    return config, env, create


@pytest.mark.parametrize("filename", ["README", "untracked", "ignored"])
def test_opt_in_and_retry(setup, filename, tmp_path):
    config, _, create = setup
    draft, (path,) = create(instance="sample")
    (path / filename).write_text("local")
    before = config.read_bytes()
    draft.remove_project(draft.workspaces[0], draft.workspaces[0]["projects"][0], True)
    with pytest.raises(ValueError, match="local changes"):
        draft.save()
    assert config.read_bytes() == before and path.exists()
    draft.save(confirm_force=lambda target: target.label == "lab/api")
    assert not path.exists() and load_manifest() == []
    assert (tmp_path / "api/README").read_text() == "x\n"
    assert json.loads(config.read_text())["workspaces"][0]["projects"] == []


def test_per_target_no_reuse_and_change(setup):
    config, _, create = setup
    draft, paths = create(("api", "web"))
    for path in paths:
        (path / "ignored").write_text("local")
    before = config.read_bytes()
    draft.remove_workspace(draft.workspaces[0], True)
    seen = []

    def allow(target):
        seen.append(target.label)
        return len(seen) == 1

    with pytest.raises(ValueError, match="cancelled"):
        draft.save(confirm_force=allow)
    assert seen == ["lab/api", "lab/web"] and config.read_bytes() == before
    with pytest.raises(ValueError, match="lab/api"):
        draft.save()

    def change(_):
        (paths[0] / "ignored").write_text("changed")
        return True

    with pytest.raises(ValueError, match="changed"):
        draft.save(confirm_force=change)
    assert config.read_bytes() == before and all(p.exists() for p in paths)


@pytest.mark.parametrize("kind", ["shared", "mount", "foreign", "unregistered", "alias"])
def test_retained_directories(setup, kind, monkeypatch, tmp_path):
    config, _, create = setup
    _, (path,) = create(instance="other" if kind == "foreign" else "")
    if kind == "foreign":
        monkeypatch.setenv("ORCAN_NAMED_INSTANCE", "sample")
    data = json.loads(config.read_text())
    project = data["workspaces"][0]["projects"][0]
    if kind == "shared":
        data["workspaces"].append({"name": "other", "projects": [project]})
    elif kind == "mount":
        project["path"] = str(tmp_path / "api")
    elif kind == "unregistered":
        (tmp_path / "sandbox/.worktrees/registry.json").write_text('{"worktrees":[]}')
    elif kind == "alias":
        alias = tmp_path / "sandbox/.worktrees/lab/link"
        alias.symlink_to(path)
        project["path"] = str(alias)
    config.write_text(json.dumps(data))
    draft = WorkspaceDraft(config)
    draft.remove_workspace(draft.workspaces[0], True)
    draft.save(confirm_force=lambda _: pytest.fail("unexpected force"))
    assert path.is_dir() and (tmp_path / "api/README").is_file()


def test_replacement_at_prompt_blocks_save(setup):
    config, _, create = setup
    draft, (path,) = create()
    (path / "untracked").touch()
    before = config.read_bytes()
    draft.remove_workspace(draft.workspaces[0], True)

    def replace(_):
        moved = path.with_name("moved")
        path.rename(moved)
        path.symlink_to(moved)
        return True

    with pytest.raises(ValueError, match="changed"):
        draft.save(confirm_force=replace)
    assert config.read_bytes() == before and (path / "untracked").exists()


def test_sequential_wizard_defers_until_save(setup, monkeypatch):
    config, _, create = setup
    _, (path,) = create()
    (path / "untracked").touch()
    wizard = load_script("config-wizard.py")
    monkeypatch.setattr(wizard, "ask_yes_no", lambda *a, **kw: True)
    answers = iter(["1", "no", "lab/api"])
    monkeypatch.setattr(wizard, "ask", lambda *_: next(answers))
    draft = wizard.wizard_remove_managed_worktrees(json.loads(config.read_text()), config)
    assert path.exists()
    with pytest.raises(ValueError, match="cancelled"):
        draft.save(confirm_force=wizard.confirm_force)
    assert path.exists()
    draft.save(confirm_force=wizard.confirm_force)
    assert not path.exists()


@pytest.mark.parametrize("command", ["init", "settings", "cli-keep", "cli-force"])
def test_editor_force_confirmation_pty(setup, command, tmp_path):
    config, env, create = setup
    _, (path,) = create()
    (path / "untracked").touch()
    before = config.read_bytes()
    master, slave = pty.openpty()
    termios.tcsetwinsize(slave, (30, 120))
    proc = subprocess.Popen(
        [ROOT / "bin/orcan", "init", "--cli"]
        if command.startswith("cli-")
        else [ROOT / "bin/orcan", command],
        env=env,
        cwd=tmp_path,
        stdin=slave,
        stdout=slave,
        stderr=slave,
        start_new_session=True,
    )
    os.close(slave)
    screen = pyte.Screen(120, 30)
    stream = pyte.ByteStream(screen)

    def expect(text, keys=b""):
        if keys:
            os.write(master, keys)
        end = time.monotonic() + 8
        while time.monotonic() < end:
            if select.select([master], [], [], 0.1)[0]:
                try:
                    stream.feed(os.read(master, 65536))
                except OSError:
                    break
                if text in "\n".join(screen.display):
                    return
        pytest.fail(f"{text} missing: " + str([s.strip() for s in screen.display if s.strip()][:9]))

    try:
        if command.startswith("cli-"):
            expect("Your choice")
            expect("Number to clean up", b"3\r")
            expect("managed worktrees on save", b"1\r")
            expect("Save these changes", b"y\r")
            expect("Type workspace/project", b"y\r")
            assert config.read_bytes() == before and path.exists()
            if command == "cli-keep":
                os.write(master, b"no\r")
                assert proc.wait(8) != 0
                assert config.read_bytes() == before and path.exists()
            else:
                os.write(master, b"lab/api\r")
                assert proc.wait(8) == 0
                assert not path.exists()
            return
        if command == "settings":
            expect("Workspaces and projects")
            expect("Open workspace manager", b"\r")
            os.write(master, b"\r")
        expect("Create workspace")
        expect("Remove workspace", b"\r")
        if command == "init":
            expect("Remove workspace and all", b"jjj\r")
            expect("Also remove", b"y\r")
            expect("Unsaved changes", b"y\r")
            save = b"j\r"
        else:
            expect("Remove project...", b"j\r")
            expect("Remove project from", b"jj\r")
            expect("Also remove", b"y\r")
            expect("Unsaved changes", b"y\r")
            save = b"jj\r"
        expect("Save all workspace", save)
        expect("Type workspace/project", b"y\r")
        assert "lab/api" in "\n".join(screen.display)
        expect("Save cancelled", b"\x1b")
        assert config.read_bytes() == before and path.exists()
        expect("Save all workspace", b"\r")
        expect("Type workspace/project", b"y\r")
        os.write(master, b"lab/api\r")
        if command == "settings":
            expect("Workspaces and projects")
            os.write(master, b"q")
        assert proc.wait(8) == 0
        assert not path.exists()
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(5)
        os.close(master)


@pytest.mark.parametrize("modules", [True, False])
def test_gitlink_requires_explicit_force(setup, modules, tmp_path):
    config, env, create = setup
    draft, (path,) = create(instance="sample")

    def git(*args):
        return subprocess.check_output(
            ["git", "-C", path, "-c", "user.name=Test", "-c", "user.email=t@example.test", *args],
            env=env,
            text=True,
        ).strip()

    if modules:
        (path / ".gitmodules").write_text('[submodule "sub"]\n path = sub\n url = ../sub.git\n')
        git("add", ".gitmodules")
    git("update-index", "--add", "--cacheinfo", "160000", git("rev-parse", "HEAD"), "sub")
    git("commit", "-qm", "gitlink")
    sub = path / "sub"
    sub.mkdir(exist_ok=True)
    (sub / "scratch").write_text("only copy")
    (sub / "external").symlink_to(tmp_path / "api")
    assert not git("status", "--porcelain")
    before = config.read_bytes()
    draft.remove_workspace(draft.workspaces[0], True)
    with pytest.raises(ValueError, match="local changes"):
        draft.save(confirm_force=lambda target: False)
    assert config.read_bytes() == before and (sub / "scratch").read_text() == "only copy"
    draft.save(confirm_force=lambda target: target.label == "lab/api")
    assert not path.exists()
    assert (tmp_path / "api" / "README").read_text() == "x\n"
