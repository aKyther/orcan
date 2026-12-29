import importlib.machinery
import importlib.util
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from orcan import jvm_runtime as jvm
from orcan import project_runtime as runtime

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "docker/rootfs/usr/local/bin"
TOOL = RUNTIME / "orcan-python-tool"


def workspace(name, *paths):
    return {"name": name, "projects": [{"path": str(path)} for path in paths]}


def test_project_runtime_is_lazy_and_distinguishes_same_named_worktrees(tmp_path):
    runtime_root = tmp_path / "runtime"
    paths = [tmp_path / group / "app" for group in ("first", "second")]
    for path in paths:
        (path / "nested").mkdir(parents=True)
        (path / "pyproject.toml").write_text("[project]\nname = 'app'\n")
    alias = tmp_path / "alias"
    alias.symlink_to(paths[0], target_is_directory=True)
    config = {"workspaces": [workspace("demo", *paths)]}

    first = runtime.resolve_project(config, alias / "nested")
    second = runtime.resolve_project(config, paths[1])
    assert first.worktree == first.root == paths[0]
    assert first.runtime_path != second.runtime_path
    assert not runtime_root.exists()

    shared_cache = tmp_path / "home/.cache/uv"
    inherited = {
        "UV_CACHE_DIR": str(shared_cache),
        "PYTEST_ADDOPTS": "-p no:cacheprovider -q",
        "PYTHONPYCACHEPREFIX": runtime.IMAGE_PYTHON_CACHE,
    }
    with runtime.workspace_lease(runtime_root, runtime.workspace_id("demo")):
        first_env = runtime.project_environment(first, runtime_root, inherited)
        second_env = runtime.project_environment(second, runtime_root, inherited)
        assert runtime.project_environment(first, runtime_root, first_env) == first_env
    assert first_env["UV_PROJECT_ENVIRONMENT"] != second_env["UV_PROJECT_ENVIRONMENT"]
    assert first_env["TMPDIR"] != second_env["TMPDIR"]
    for project, env in ((first, first_env), (second, second_env)):
        project_path = runtime_root / project.runtime_path
        assert env["UV_CACHE_DIR"] == str(shared_cache)
        assert env["UV_PROJECT_ENVIRONMENT"] == str(project_path / "python/venv")
        assert env["RUFF_CACHE_DIR"] == str(project_path / "cache/ruff")
        assert env["MYPY_CACHE_DIR"] == str(project_path / "cache/mypy")
        assert env["PYTHONPYCACHEPREFIX"] == str(project_path / "cache/pycache")
        assert "PYTHONDONTWRITEBYTECODE" not in env
        assert shlex.split(env["PYTEST_ADDOPTS"])[-2:] == [
            "-o",
            f"cache_dir={project_path / 'cache/pytest'}",
        ]
        assert not (project.root / ".venv").exists()

    (paths[0] / "nested/pyproject.toml").touch()
    nested = runtime.resolve_project(config, paths[0] / "nested")
    assert nested.root == paths[0] / "nested"
    assert nested.runtime_path != first.runtime_path


@pytest.mark.parametrize("custom_prefix", [False, True])
@pytest.mark.parametrize(
    "flag,writes", [("1", False), ("0", True), ("", True), (" 0", True),
                    ("0 ", False), (" \t", False)],
)
def test_project_python_cache_preserves_explicit_environment(tmp_path, custom_prefix, flag, writes):
    root = tmp_path / "project"
    root.mkdir()
    runtime_root = tmp_path / "runtime"
    runtime_root.mkdir()
    project = runtime.Project("demo", root, root)
    inherited = {"PYTHONDONTWRITEBYTECODE": flag}
    if custom_prefix:
        inherited["PYTHONPYCACHEPREFIX"] = str(tmp_path / "custom-cache")
    env = runtime.project_environment(project, runtime_root, inherited)
    assert {key: env[key] for key in inherited} == inherited
    cache = runtime_root / project.runtime_path / "cache/pycache"
    assert cache.exists() == (writes and not custom_prefix)
    if writes and not custom_prefix:
        assert env["PYTHONPYCACHEPREFIX"] == str(cache)


def test_cleanup_preserves_detached_tmux_and_shared_cache(tmp_path, monkeypatch):
    runtime_root = tmp_path / "runtime"
    removed = runtime.workspace_id("removed workspace")
    current = runtime.workspace_id("current")
    for identity in (removed, current):
        (runtime_root / identity / "project").mkdir(parents=True)
    cache = tmp_path / "home/.cache/uv"
    cache.mkdir(parents=True)
    (cache / "package").write_text("shared")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    active = True

    def tmux(command, **_kwargs):
        if command[1] == "list-sessions":
            return subprocess.CompletedProcess(
                command, 0, "$1|removed_workspace\n" if active else "", ""
            )
        return subprocess.CompletedProcess(
            command, 0, "ORCAN_WORKSPACE_NAME=removed workspace\n", ""
        )

    monkeypatch.setattr(runtime.subprocess, "run", tmux)
    config = {"workspaces": [workspace("current")]}
    assert runtime.clean_removed_workspaces(config, runtime_root) == []
    active = False
    with runtime.workspace_lease(runtime_root, removed):
        assert runtime.clean_removed_workspaces(config, runtime_root) == []
    assert runtime.clean_removed_workspaces(config, runtime_root) == [removed]
    assert not (runtime_root / removed).exists()
    assert (runtime_root / current / "project").is_dir()
    assert (cache / "package").read_text() == "shared"


def test_cleanup_preserves_runtime_if_tmux_cannot_be_checked(tmp_path, monkeypatch):
    identity = runtime.workspace_id("removed")
    path = tmp_path / identity
    path.mkdir()
    monkeypatch.setattr(
        runtime.subprocess,
        "run",
        lambda command, **_: subprocess.CompletedProcess(
            command, 1, "", "Permission denied"
        ),
    )
    with pytest.raises(subprocess.CalledProcessError):
        runtime.clean_removed_workspaces({}, tmp_path)
    assert path.is_dir()


@pytest.mark.integration
def test_python_tool_holds_lease_after_direct_child_exits(tmp_path, monkeypatch):
    ready = tmp_path / "ready"
    release = tmp_path / "release"
    runtime_root = tmp_path / "runtime"
    identity = runtime.workspace_id("removed")
    driver = r'''
import runpy
import sys
import tempfile
from pathlib import Path
from orcan import project_runtime

tool, root, identity, ready, release = sys.argv[1:]
run = runpy.run_path(tool)["run_with_descendants"]
grandchild = """
import os
import sys
import tempfile
import time
from pathlib import Path

deadline = time.monotonic() + 8
while os.getppid() == int(sys.argv[3]) and time.monotonic() < deadline:
    time.sleep(0.01)
Path(sys.argv[1]).touch()
while not Path(sys.argv[2]).exists() and time.monotonic() < deadline:
    time.sleep(0.01)
"""
child = "import os,subprocess,sys; subprocess.Popen([sys.executable,'-c',sys.argv[1],*sys.argv[2:],str(os.getpid())], close_fds=True, env={}); sys.exit(7)"
with project_runtime.workspace_lease(Path(root), identity) as fd:
    (Path(root) / identity).mkdir()
    status = run([sys.executable, "-c", child, grandchild, ready, release], {}, fd)
sys.exit(status)
'''
    with subprocess.Popen(
        [
            sys.executable,
            "-c",
            driver,
            str(TOOL),
            str(runtime_root),
            identity,
            str(ready),
            str(release),
        ],
        env=os.environ.copy(),
    ) as process:
        try:
            deadline = time.monotonic() + 5
            while (
                not ready.exists()
                and process.poll() is None
                and time.monotonic() < deadline
            ):
                time.sleep(0.01)
            assert ready.exists()
            monkeypatch.setattr(runtime, "tmux_workspace_ids", set)
            assert runtime.clean_removed_workspaces({}, runtime_root) == []
        finally:
            release.touch()
        assert process.wait(timeout=5) == 7
    assert runtime.clean_removed_workspaces({}, runtime_root) == [identity]


def test_project_agent_templates_document_environment():
    directory = ROOT / "docker/rootfs/opt/cursor-defaults/templates"
    agents = (directory / "AGENTS.md").read_text()
    assert "## Orcan project environments" in agents
    assert "UV_PROJECT_ENVIRONMENT" in agents
    claude = (directory / "CLAUDE.md").read_text()
    assert claude.splitlines()[1:] == agents.splitlines()[1:]
    assert "orcan-project-tool ./gradlew" in agents
    assert "npm/pnpm dependencies only in an isolated project view" in agents


def test_runtime_reconcile_cleans_python_state_after_tmux(monkeypatch, capsys):
    loader = importlib.machinery.SourceFileLoader(
        "runtime_feedback", str(RUNTIME / "orcan-runtime-reconcile")
    )
    module = importlib.util.module_from_spec(
        importlib.util.spec_from_loader(loader.name, loader)
    )
    loader.exec_module(module)
    config = {"workspaces": []}
    calls = []
    monkeypatch.setattr(
        module.sys, "argv", ["orcan-runtime-reconcile", "--prune-orphans"]
    )
    monkeypatch.setattr(module, "load_config", lambda _: config)
    monkeypatch.setattr(
        module,
        "apply_workspaces",
        lambda *_: SimpleNamespace(
            workspaces=[],
            stale_workspace_dirs_removed=[],
            total_repos=lambda: 0,
            changed=lambda: False,
        ),
    )

    def reconcile_tmux(argv, *, check):
        calls.append(tuple(argv))
        return SimpleNamespace(returncode=0)

    def clean_python_state(cfg):
        assert cfg is config
        calls.append("clean")
        return ["workspace-id"]

    monkeypatch.setattr(module.subprocess, "run", reconcile_tmux)
    monkeypatch.setattr(module, "clean_removed_workspaces", clean_python_state)
    assert module.main() == 0
    assert calls == [("orcan-tmux-reconcile-sessions", "--prune-orphans"), "clean"]
    assert (
        "removed inactive workspace tool runtime: workspace-id"
        in capsys.readouterr().out
    )


def test_uv_entry_point_sets_environment_and_ignores_host_venv(tmp_path, monkeypatch):
    project = tmp_path / "project"
    host_bin = project / ".venv/bin"
    host_bin.mkdir(parents=True)
    (project / "pyproject.toml").write_text("[project]\nname = 'project'\n")
    tools = tmp_path / "tools"
    tools.mkdir()
    monkeypatch.chdir(project)
    monkeypatch.setenv("PATH", os.pathsep.join(map(str, (host_bin, tools))))
    monkeypatch.setenv("VIRTUAL_ENV", str(host_bin.parent))
    monkeypatch.setenv("UV_CACHE_DIR", str(tmp_path / "durable/uv"))
    monkeypatch.setattr(
        sys, "argv", ["uv", "run", "pytest", "--project", "child-option"]
    )
    loader = importlib.machinery.SourceFileLoader("orcan_python_tool", str(TOOL))
    module = importlib.util.module_from_spec(
        importlib.util.spec_from_loader(loader.name, loader)
    )
    loader.exec_module(module)
    monkeypatch.setattr(module, "RUNTIME_ROOT", tmp_path / "runtime")
    monkeypatch.setattr(
        module, "load_config", lambda: {"workspaces": [workspace("demo", project)]}
    )

    def find_tool(tool, *, path):
        assert tool == "uv"
        assert path == str(tools)
        return str(tools / tool)

    monkeypatch.setattr(module.shutil, "which", find_tool)

    def run(command, env, lease):
        assert command == [str(tools / "uv"), *sys.argv[1:]]
        assert env["UV_CACHE_DIR"] == str(tmp_path / "durable/uv")
        assert Path(env["UV_PROJECT_ENVIRONMENT"]).is_relative_to(module.RUNTIME_ROOT)
        assert env["PATH"] == str(tools)
        assert "VIRTUAL_ENV" not in env
        assert os.fstat(lease)
        return 17

    monkeypatch.setattr(module, "run_with_descendants", run)
    assert module.main() == 17


def test_same_named_jvm_projects_share_packages_but_not_build_state(tmp_path):
    runtime_root = tmp_path / "runtime"
    paths = [tmp_path / group / "app" for group in ("first", "second")]
    for path in paths:
        (path / "submodule").mkdir(parents=True)
        (path / "settings.gradle.kts").touch()
        (path / "build.sbt").touch()
    cache = tmp_path / "persistent"
    seed = cache / "gradle/readonly/modules-2"
    seed.mkdir(parents=True)
    env = {"XDG_CACHE_HOME": str(cache)}
    config = {"workspaces": [workspace("demo", *paths)]}

    with runtime.workspace_lease(runtime_root, runtime.workspace_id("demo")):
        for path in paths:
            start = path / "submodule"
            gradle = runtime.resolve_project(config, start, ecosystem="gradle")
            scala = runtime.resolve_project(config, start, ecosystem="sbt")
            assert gradle.root == scala.root == path
            assert gradle.runtime_path == scala.runtime_path
            base = runtime_root / gradle.runtime_path
            gradle_env, gradle_args = jvm.gradle_profile(gradle, runtime_root, env)
            sbt_env, sbt_args = jvm.sbt_profile(scala, runtime_root, env)

            assert gradle_env["GRADLE_USER_HOME"] == str(base / "gradle/home")
            assert gradle_env["ORCAN_GRADLE_BUILD_ROOT"] == str(base / "gradle/build")
            assert gradle_env["GRADLE_RO_DEP_CACHE"] == str(seed.parent)
            assert gradle_args[:3] == [
                "--no-daemon",
                "--project-cache-dir",
                str(base / "gradle/project-cache"),
            ]
            assert gradle_args[-2:] == ["--init-script", "/etc/orcan/jvm/orcan.gradle"]
            assert sbt_env["COURSIER_CACHE"] == str(cache / "coursier")
            assert sbt_env["ORCAN_SBT_BUILD_ROOT"] == str(base / "sbt/build")
            assert f"-Dsbt.boot.directory={base / 'sbt/boot'}" in sbt_args
            assert f"-Dsbt.global.base={base / 'sbt/global'}" in sbt_args
            assert (base / "sbt/global/global.sbt").readlink() == Path(
                "/etc/orcan/jvm/global.sbt"
            )
            assert (base / "sbt/ivy/cache").resolve() == cache / "ivy2/cache"
            assert not (path / ".gradle").exists()
            assert not (path / "build").exists()
            assert not (path / "target").exists()
    assert len(list((runtime_root / runtime.workspace_id("demo")).iterdir())) == 2


def test_gradle_seed_only_publishes_downloaded_dependencies(tmp_path):
    home = tmp_path / "gradle/home"
    modules = home / "caches/modules-2"
    files = modules / "files-2.1"
    files.mkdir(parents=True)
    (files / "lib.jar").write_bytes(b"dependency")
    (modules / "modules-2.lock").touch()
    (modules / "gc.properties").touch()
    (home / "caches/build-cache-1").mkdir()
    cache = tmp_path / "persistent"
    env = {"GRADLE_USER_HOME": str(home), "XDG_CACHE_HOME": str(cache)}

    jvm.seed_gradle_dependencies(env)
    seed = cache / "gradle/readonly"
    assert (seed / "modules-2/files-2.1/lib.jar").read_bytes() == b"dependency"
    assert not (seed / "modules-2/modules-2.lock").exists()
    assert not (seed / "modules-2/gc.properties").exists()
    assert not (seed / "build-cache-1").exists()
    (files / "lib.jar").write_bytes(b"new")
    jvm.seed_gradle_dependencies(env)
    assert (seed / "modules-2/files-2.1/lib.jar").read_bytes() == b"dependency"


def test_sbt_source_view_keeps_meta_build_out_of_worktree(tmp_path, monkeypatch):
    worktree = tmp_path / "worktree"
    (worktree / "project").mkdir(parents=True)
    (worktree / "project/build.properties").write_text("sbt.version=1.10.5")
    (worktree / "build.sbt").write_text('name := "current"')
    (worktree / ".env").touch()
    project = runtime.Project("demo", worktree, worktree)
    scratch = tmp_path / "sbt"
    scratch.mkdir()

    def git(command, *, check, stdout):
        assert command[:4] == ["git", "-C", str(worktree), "ls-files"]
        assert check and stdout == subprocess.PIPE
        return subprocess.CompletedProcess(
            command, 0, b"build.sbt\0project/build.properties\0.env\0"
        )

    monkeypatch.setattr(jvm.subprocess, "run", git)
    with jvm.sbt_source_view(project, scratch) as source:
        assert source == scratch / "source"
        assert (source / "build.sbt").read_text() == 'name := "current"'
        assert (source / "project/build.properties").is_file()
        assert not (source / ".env").exists()
        (source / "project/target").mkdir()
    assert not (scratch / "source").exists()
    assert not (worktree / "project/target").exists()


def test_gradle_standalone_builds_and_subprojects_resolve_correctly(tmp_path):
    module = tmp_path / "module"
    module.mkdir()
    (module / "build.gradle").touch()
    config = {"workspaces": [workspace("demo", tmp_path)]}

    standalone = runtime.resolve_project(config, module, ecosystem="gradle")
    assert standalone.root == module

    (tmp_path / "settings.gradle").touch()
    subproject = runtime.resolve_project(config, module, ecosystem="gradle")
    assert subproject.root == tmp_path
    assert subproject.runtime_path != standalone.runtime_path


def test_cargo_keeps_target_per_project_and_shares_cache(tmp_path, monkeypatch):
    projects = [tmp_path / group / "crate" for group in ("first", "second")]
    for path in projects:
        path.mkdir(parents=True)
        (path / "Cargo.toml").write_text("[package]\nname = 'crate'\n")
    root = tmp_path / "runtime"
    config = {"workspaces": [workspace("demo", *projects)]}
    home = tmp_path / "developer"
    system_home = tmp_path / "usr/local/rustup"
    (system_home / "toolchains").mkdir(parents=True)
    monkeypatch.setattr(runtime, "SYSTEM_RUSTUP_HOME", system_home)

    targets = []
    with runtime.workspace_lease(root, runtime.workspace_id("demo")):
        for directory in projects:
            project = runtime.resolve_project(config, directory, ecosystem="rust")
            assert project.root == directory
            env = runtime.rust_project_environment(project, root, {"HOME": str(home)})
            target = root / project.runtime_path / "rust/target"
            assert (
                env["CARGO_TARGET_DIR"] == env["CARGO_BUILD_BUILD_DIR"] == str(target)
            )
            assert env["CARGO_HOME"] == str(home / ".cache/cargo")
            assert env["RUSTUP_HOME"] == str(system_home)
            assert target.is_dir()
            assert not (directory / "target").exists()
            targets.append(target)
    assert targets[0] != targets[1]
    (system_home / "toolchains").rmdir()
    fallback = runtime.rust_cache_environment(
        {"HOME": str(home), "RUSTUP_HOME": str(system_home)}
    )
    assert fallback["RUSTUP_HOME"] == str(home / ".cache/rustup")


@pytest.mark.parametrize(
    ("argv", "manifest_command"),
    [
        (["cargo", "+stable", "test"], ["cargo", "+stable"]),
        (
            ["rustup", "run", "stable", "cargo", "test"],
            ["rustup", "run", "stable", "cargo"],
        ),
    ],
)
def test_rust_entry_point_uses_cargo_workspace_target(
    tmp_path, monkeypatch, argv, manifest_command
):
    member = tmp_path / "repo/member"
    member.mkdir(parents=True)
    (member / "Cargo.toml").touch()
    workspace_manifest = member.parent / "Cargo.toml"
    workspace_manifest.touch()
    config = {"workspaces": [workspace("demo", member.parent)]}
    monkeypatch.chdir(member)
    monkeypatch.setattr(sys, "argv", argv)
    loader = importlib.machinery.SourceFileLoader("orcan_rust_tool", str(TOOL))
    module = importlib.util.module_from_spec(
        importlib.util.spec_from_loader(loader.name, loader)
    )
    loader.exec_module(module)
    monkeypatch.setattr(module, "RUNTIME_ROOT", tmp_path / "runtime")
    monkeypatch.setattr(module, "load_config", lambda: config)
    monkeypatch.setattr(module.shutil, "which", lambda tool, **_: tool)

    def locate(command, *, check, stdout, text, env):
        assert command == [
            *manifest_command,
            "locate-project",
            "--workspace",
            "--message-format",
            "plain",
            "--manifest-path",
            str(member / "Cargo.toml"),
        ]
        assert check and text and stdout == subprocess.PIPE
        assert env["CARGO_HOME"]
        return subprocess.CompletedProcess(command, 0, str(workspace_manifest) + "\n")

    def build(command, env, lease):
        assert command == argv
        project = runtime.Project("demo", member.parent, member.parent)
        assert env["CARGO_TARGET_DIR"] == str(
            module.RUNTIME_ROOT / project.runtime_path / "rust/target"
        )
        assert os.fstat(lease)
        return 0

    monkeypatch.setattr(runtime.subprocess, "run", locate)
    monkeypatch.setattr(module, "run_with_descendants", build)
    assert module.main() == 0


@pytest.mark.integration
@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux unavailable")
def test_tmux_workspace_ids_handles_c_locale_in_detached_session(monkeypatch):
    with tempfile.TemporaryDirectory(prefix="orcan-tmux-", dir="/tmp") as directory:
        socket = str(Path(directory) / "tmux.sock")
        real_run = subprocess.run
        prefix = ["tmux", "-S", socket]

        def private_server(command, **kwargs):
            assert command[0] == "tmux"
            assert kwargs["env"]["LC_ALL"] == "C"
            return real_run([*prefix, *command[1:]], **kwargs)

        try:
            real_run(
                [
                    *prefix,
                    "new-session",
                    "-d",
                    "-s",
                    "smoke-test",
                    "-e",
                    "ORCAN_WORKSPACE_NAME=smoke test",
                    "sleep 30",
                ],
                check=True,
            )
            monkeypatch.setattr(runtime.subprocess, "run", private_server)
            assert runtime.tmux_workspace_ids() == {
                runtime.workspace_id("smoke-test"),
                runtime.workspace_id("smoke test"),
            }
        finally:
            real_run([*prefix, "kill-server"], check=False)


@pytest.mark.integration
@pytest.mark.parametrize(
    ("arguments", "background"),
    [
        (["--profile", "background", "cargo", "test"], True),
        (["--profile", "default", "cargo", "test"], False),
        (["cargo", "test", "--profile", "background"], False),
        (["--profile", "background", "./gradlew", "check"], True),
    ],
)
def test_tool_profile_is_local(tmp_path, arguments, background):
    wrapper = tmp_path / "orcan-project-tool"
    wrapper.symlink_to(TOOL)
    gradle = "./gradlew" in arguments
    tool = tmp_path / ("gradlew" if gradle else "cargo")
    tool.symlink_to(sys.executable)
    script = (
        "import os, sys\n"
        "print(os.getpriority(os.PRIO_PROCESS, 0), *sys.argv[1:])\n"
        "print(*(os.getenv(k, '-') for k in "
        "('CARGO_BUILD_JOBS', 'RUST_TEST_THREADS', 'RAYON_NUM_THREADS')))\n"
        "sys.exit(17)\n"
    )
    start = 3 if arguments[0] == "--profile" else 1
    command = [wrapper, *arguments[:start], "-c", script, *arguments[start:]]
    env = {
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "PYTHONPATH": str(RUNTIME.parent / "lib"),
        "ORCAN_CONFIG": str(tmp_path / "missing"),
        "HOME": str(tmp_path),
        "RUST_TEST_THREADS": "2",
    }
    priority = os.getpriority(os.PRIO_PROCESS, 0)
    result = subprocess.run(
        command, check=False, cwd=tmp_path, env=env, text=True, capture_output=True, timeout=5
    )
    assert result.returncode == 17, result.stderr
    invocation, limits = result.stdout.splitlines()
    expected = max(10, priority) if background else priority
    assert invocation.split() == [str(expected), *arguments[start:]]
    assert limits == ("1 2 1" if background and not gradle else "- 2 -")
    assert os.getpriority(os.PRIO_PROCESS, 0) == priority
