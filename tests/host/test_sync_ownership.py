"""Ownership exclusions must prune remote mounts before inspecting them."""

import os
import subprocess
from pathlib import Path

import pytest

from ._scripts_loader import load_script

ROOT = Path(__file__).resolve().parents[2]
ownership = load_script("data-ownership.py")


@pytest.mark.parametrize("by_name", [False, True])
def test_exclusions_prune_before_stat_and_preserve_symlink_targets(
    tmp_path, monkeypatch, by_name
):
    data = tmp_path / "data"
    data.mkdir()
    excluded = data / "remote [1]"
    excluded.mkdir()
    other = data / "second remote"
    other.mkdir()
    sibling = data / "remote 1"
    sibling.mkdir()
    (sibling / "keep").touch()
    external = tmp_path / "external"
    external.mkdir()
    (data / "link").symlink_to(external, target_is_directory=True)
    changed = []
    scanned = []
    original = os.scandir

    class Entry:
        def __init__(self, entry):
            self.entry = entry
            self.path = entry.path

        def is_dir(self, **kwargs):
            assert self.path not in {str(excluded), str(other)}
            return self.entry.is_dir(**kwargs)

    class Scan:
        def __init__(self, path):
            scanned.append(path)
            self.scan = original(path)

        def __enter__(self):
            return (Entry(entry) for entry in self.scan)

        def __exit__(self, *args):
            self.scan.close()

    def chown(path, uid, gid, *, follow_symlinks):
        assert (uid, gid, follow_symlinks) == (123, 456, False)
        changed.append(path)

    monkeypatch.setattr(ownership.os, "scandir", Scan)
    monkeypatch.setattr(ownership.os, "chown", chown)
    assert ownership.update_ownership(
        str(data),
        123,
        456,
        [] if by_name else [str(excluded / ".." / excluded.name), str(other)],
        ["remote [[]1]", "second*"] if by_name else [],
    )
    assert set(scanned) == {str(data), str(sibling)}
    assert set(changed) == {
        str(data),
        str(sibling),
        str(sibling / "keep"),
        str(data / "link"),
    }


def test_excluded_root_is_never_accessed(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Excluded root was accessed")

    monkeypatch.setattr(ownership.os, "scandir", forbidden)
    monkeypatch.setattr(ownership.os, "chown", forbidden)
    assert ownership.update_ownership(str(tmp_path / "remote"), 1, 1, [str(tmp_path)])


def test_ownership_failure_is_reported(tmp_path, monkeypatch):
    def denied(*args, **kwargs):
        raise PermissionError("fixture")

    monkeypatch.setattr(ownership.os, "chown", denied)
    assert not ownership.update_ownership(str(tmp_path), 1, 1, [])


@pytest.mark.parametrize("pattern", ["external", "extern*", "externa?"])
def test_name_patterns_match_at_any_depth(tmp_path, monkeypatch, pattern):
    data = tmp_path / "data"
    nested = data / "nested"
    for parent in (data, nested):
        (parent / "external" / "untouched").mkdir(parents=True)
        (parent / "external-backup").mkdir()
    changed = []
    monkeypatch.setattr(
        ownership.os, "chown", lambda path, *args, **kwargs: changed.append(path)
    )
    assert ownership.update_ownership(str(data), 1, 1, [], [pattern])
    assert str(data) in changed and str(nested) in changed
    assert not any("external" in Path(path).parts for path in changed)
    assert (str(nested / "external-backup") in changed) == (pattern != "extern*")


@pytest.mark.integration
@pytest.mark.parametrize(
    "arguments, diagnostic",
    [
        (["--chown-exclude"], "requires an absolute directory path"),
        (["--chown-exclude", "relative/path"], "requires an absolute directory path"),
        (["--no-chown"], "requires a directory name or glob without slashes"),
        (["--no-chown", ""], "requires a directory name or glob without slashes"),
        (["--no-chown", "--prune-orphans"], "requires a directory name or glob without slashes"),
        (["--no-chown", "relative/path"], "requires a directory name or glob without slashes"),
    ],
)
def test_sync_rejects_bad_ownership_flags_before_setup(arguments, diagnostic):
    result = subprocess.run(
        [
            "bash", "-c",
            (
                'source cli/commands/sync.sh; orcan_usage_error() { echo "$*" >&2; }; '
                'orcan_require_python() { exit 99; }; orcan_cmd_sync "$@"'
            ),
            "bash", *arguments,
        ],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2, result.stderr
    assert diagnostic in result.stderr


@pytest.mark.integration
def test_saved_policy_survives_project_addition_and_prunes_before_stat(
    tmp_path, monkeypatch
):
    import json

    config = tmp_path / "orcan.config.json"
    project = tmp_path / "project"
    project.mkdir()
    config.write_text(json.dumps({"workspaces": [], "custom": {"keep": True}}))
    data = tmp_path / "data"
    excluded = data / "external mount"
    excluded.mkdir(parents=True)
    ownership.ownership_policy(config, [], ["external*"], save=True)
    # Use the actual scaffold command used by `orcan init PATH`.
    result = subprocess.run(
        [
            "python3",
            str(ROOT / "scripts/repository/config-scaffold.py"),
            "--config",
            str(config),
            "--project-dir",
            str(project),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    paths, names = ownership.ownership_policy(
        config, [], []
    )  # Automatic sync has no flags.
    changed = []
    monkeypatch.setattr(
        ownership.os, "chown", lambda path, *a, **k: changed.append(path)
    )
    original = os.scandir

    def scan(path):
        assert path != str(excluded), "automatic sync entered a protected directory"
        return original(path)

    monkeypatch.setattr(ownership.os, "scandir", scan)
    assert ownership.update_ownership(str(data), 1, 1, paths, names)
    assert changed == [str(data)]
    saved = json.loads(config.read_text())
    assert saved["custom"] == {"keep": True}
    assert saved["ownership"]["excluded_names"] == ["external*"]
    assert saved["workspaces"]


def test_policy_merges_flags_without_losing_config_and_can_be_removed(tmp_path):
    import json

    config = tmp_path / "orcan.config.json"
    config.write_text(json.dumps({"workspaces": [], "executor": {"workers": 5}}))
    ownership.ownership_policy(
        config, [str(tmp_path / "remote")], ["external*"], save=True
    )
    ownership.ownership_policy(config, [], ["external*", "archive?"], save=True)
    value = json.loads(config.read_text())
    assert value["executor"] == {"workers": 5}
    assert value["ownership"]["excluded_names"] == ["external*", "archive?"]
    assert value["ownership"]["excluded_paths"] == [str(tmp_path / "remote")]
    value["ownership"] = {"excluded_paths": [], "excluded_names": []}
    config.write_text(json.dumps(value))
    assert ownership.ownership_policy(config, [], []) == ([], [])


@pytest.mark.parametrize(
    "policy",
    [
        [],
        {"excluded_names": "external"},
        {"excluded_paths": ["relative"]},
        {"excluded_names": ["remote/path"]},
        {"excluded_names": [True]},
        {"unknown": []},
    ],
)
def test_invalid_persistent_policy_is_rejected_without_changes(tmp_path, policy):
    import json

    config = tmp_path / "orcan.config.json"
    config.write_text(json.dumps({"ownership": policy}))
    before = config.read_bytes()
    with pytest.raises(ValueError):
        ownership.ownership_policy(config, [], [], save=True)
    assert config.read_bytes() == before


@pytest.mark.integration
@pytest.mark.parametrize("mode", ["path", "tui", "cli"])
def test_init_does_not_sync_or_materialize_runtime(tmp_path, mode):
    import shutil

    init = tmp_path / "init.sh"
    shutil.copyfile(ROOT / "cli/commands/init.sh", init)
    # Sourcing sync at all is forbidden, even if no Docker service is available.
    (tmp_path / "sync.sh").write_text('echo "unexpected sync" >&2; exit 91\n')
    shell = """source "$1"
shift
orcan_require_python() { :; }
orcan_host_python() { printf '%s\n' "$1"; }
orcan_info() { printf '%s\n' "$*"; }
orcan_ok() { :; }
orcan_usage_error() { echo "$*" >&2; return 2; }
ORCAN_HOME="$TEST_HOME"
ORCAN_CONFIG_FILE="$TEST_HOME/orcan.config.json"
ORCAN_SCRIPTS="$TEST_HOME"
orcan_cmd_init "$@"
"""
    flags = {"path": [str(tmp_path)], "tui": [], "cli": ["--cli"]}[mode]
    result = subprocess.run(
        ["bash", "-c", shell, "test", str(init), *flags],
        env={**os.environ, "TEST_HOME": str(tmp_path)},
        capture_output=True, text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    script = {"path": "config-scaffold.py", "tui": "context_tui.py", "cli": "config-wizard.py"}[mode]
    assert script in result.stdout
    assert "next: orcan sync" in result.stdout
    assert "orcan up and orcan enter" in result.stdout
    assert not (tmp_path / "mounts").exists()


@pytest.mark.integration
@pytest.mark.parametrize(
    "arguments", ["--no-chown", "--no-chown external", "--no-chown relative/path", "--chown-exclude /absolute/path", "--chown-exclude relative"]
)
def test_init_directs_ownership_flags_to_sync_before_wizard(arguments):
    result = subprocess.run(
        [
            "bash",
            "-c",
            (
                'source cli/commands/init.sh; orcan_usage_error() { echo "$*" >&2; }; '
                f"orcan_cmd_init {arguments}"
            ),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "belongs to orcan sync" in result.stderr


@pytest.mark.integration
@pytest.mark.parametrize("relative", [False, True])
def test_update_env_rejects_invalid_saved_policy_before_runtime_materialization(
    tmp_path, relative,
):
    import json

    config = tmp_path / "orcan.config.json"
    config.write_text(json.dumps({"ownership": {"excluded_paths": ["relative"]}}))
    home = tmp_path / "home"
    result = subprocess.run(
        ["bash", str(ROOT / "scripts/repository/sync-runtime.sh")],
        cwd=tmp_path,
        env={
            **os.environ,
            "ORCAN_ROOT": str(ROOT),
            "ORCAN_HOME": str(home),
            "CONFIG": config.name if relative else str(config),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "requires absolute directory paths" in result.stderr
    assert not (home / "mounts").exists()
    assert not (home / ".env").exists()


def test_absent_configuration_does_not_create_an_empty_workspace_policy(tmp_path):
    config = tmp_path / "orcan.config.json"
    assert ownership.ownership_policy(config, [], [], save=True) == ([], [])
    assert not config.exists()
    with pytest.raises(ValueError, match="orcan init PATH"):
        ownership.ownership_policy(config, [], ["external*"], save=True)
    assert not config.exists()


@pytest.mark.integration
@pytest.mark.parametrize('existing_runtime', [False, True])
def test_real_init_path_saves_config_without_touching_runtime(tmp_path, existing_runtime):
    import json

    home = tmp_path / 'home'
    project = tmp_path / 'project'
    project.mkdir()
    runtime = home / 'mounts'
    marker = runtime / 'runtime-config.json'
    if existing_runtime:
        runtime.mkdir(parents=True)
        marker.write_text('{"untouched":true}')
    config = home / 'orcan.config.json'
    result = subprocess.run(
        [str(ROOT / 'bin/orcan'), 'init', str(project)],
        env={**os.environ, 'ORCAN_HOME': str(home), 'ORCAN_DATA': str(home),
             'ORCAN_CONFIG_FILE': str(config), 'ORCAN_RUNTIME_DIR': str(runtime),
             'CONFIG': ''},
        capture_output=True, text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(config.read_text())
    assert any(p['path'] == str(project) for ws in data['workspaces'] for p in ws['projects'])
    assert 'runtime not applied' in result.stdout
    assert 'next: orcan sync' in result.stdout
    if existing_runtime:
        assert marker.read_text() == '{"untouched":true}'
        assert list(runtime.iterdir()) == [marker]
    else:
        assert not runtime.exists()
    assert not (home / 'workspaces').exists()


def test_already_owned_tree_is_scanned_without_repeated_chown(tmp_path, monkeypatch):
    (tmp_path / 'nested').mkdir()
    (tmp_path / 'nested/file').touch()
    calls = []
    monkeypatch.setattr(ownership.os, 'chown', lambda *a, **kw: calls.append(a))
    uid, gid = tmp_path.stat().st_uid, tmp_path.stat().st_gid
    assert ownership.update_ownership(str(tmp_path), uid, gid, [])
    assert ownership.update_ownership(str(tmp_path), uid, gid, [])
    assert calls == []


@pytest.mark.integration
@pytest.mark.parametrize("interrupted", [False, True])
def test_runtime_timing_includes_ownership_phase(tmp_path, interrupted):
    import json

    home = tmp_path / "home"
    home.mkdir()
    config = home / "orcan.config.json"
    config.write_text('{"workspaces": [], "ownership": {"excluded_names": ["saved*"]}}\n')
    if interrupted:
        (home / "mounts").mkdir()
        (home / "mounts/runtime-config.json").write_text('{"workspaces":')
    result = subprocess.run(
        [
            "bash", str(ROOT / "scripts/repository/sync-runtime.sh"), "--timings",
            "--no-chown", "external*", "--chown-exclude", str(tmp_path / "external"),
        ],
        cwd=tmp_path,
        env={
            **os.environ,
            "ORCAN_ROOT": str(ROOT),
            "ORCAN_HOME": str(home),
            "ORCAN_DATA": str(tmp_path / "data"),
            "ORCAN_PROJECTS_ROOT": str(tmp_path / "projects"),
            "CONFIG": str(config),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "sync timing: runtime preparation" in result.stderr
    assert "sync timing: data ownership" in result.stderr
    assert "sync timing:" not in result.stdout
    assert json.loads(config.read_text())["ownership"] == {
        "excluded_names": ["saved*"], "excluded_paths": ["$ORCAN_PROJECTS_ROOT"],
    }
    for filename in ("runtime-config.json", "compose-projects.generated.yml"):
        assert (home / "mounts" / filename).stat().st_mtime_ns >= config.stat().st_mtime_ns
    assert json.loads((home / "mounts/runtime-config.json").read_text())["workspaces"] == []


@pytest.mark.integration
@pytest.mark.parametrize("concurrent_edit", [None, "ownership", "enabled"])
def test_sync_publishes_runtime_and_workspaces_before_another_config_write(
    tmp_path, monkeypatch, concurrent_edit
):
    import fcntl
    import json
    import sys

    apply = load_script("apply-config.py")
    config = tmp_path / "orcan.config.json"
    if concurrent_edit == "enabled":
        project = tmp_path / "project"
        project.mkdir()
        config.write_text(json.dumps({"workspaces": [{
            "name": "example", "enabled": False,
            "projects": [{"name": "project", "path": str(project)}],
        }]}))
    else:
        config.write_text('{"workspaces":[],"tmux":{"history_limit":20000},"ownership":{"excluded_paths":[]}}')
    monkeypatch.setattr(os, "environ", os.environ.copy())
    monkeypatch.setenv("ORCAN_HOME", str(tmp_path))
    monkeypatch.setenv("ORCAN_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("ORCAN_RUNTIME_DIR", str(tmp_path / "mounts"))
    monkeypatch.setenv("ORCAN_WORKSPACES_DIR", str(tmp_path / "workspaces"))
    monkeypatch.setenv("CONFIG", str(config))
    monkeypatch.setattr(
        sys, "argv",
        ["apply-config.py", "--root", str(tmp_path), "--config", str(config),
         "--ensure-ownership-default"],
    )
    generated_files = {
        tmp_path / "mounts/runtime-config.json",
        tmp_path / "mounts/compose-projects.generated.yml",
        tmp_path / "workspaces/index.json",
    }
    checked = set()
    write_text = Path.write_text

    def check_concurrent_writer(path, *args, **kwargs):
        if path in generated_files:
            descriptor = os.open(config.parent, os.O_RDONLY)
            try:
                # An independent writer cannot acquire the config lock after
                # validation and before any of the generated files is written.
                with pytest.raises(BlockingIOError):
                    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                os.close(descriptor)
            checked.add(path)
        return write_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", check_concurrent_writer)
    if concurrent_edit:
        lock = apply.config_write_lock

        def edit_before_lock(path):
            updated = apply.load_config(path)
            if concurrent_edit == "ownership":
                updated["ownership"]["excluded_paths"] = "invalid"
            else:
                updated["workspaces"][0]["enabled"] = 0
            apply.dump_config(path, updated)
            return lock(path)

        monkeypatch.setattr(apply, "config_write_lock", edit_before_lock)
        with pytest.raises(SystemExit, match="1"):
            apply.main()
        assert not any(path.exists() for path in generated_files)
        return
    apply.main()
    assert checked == generated_files
    updated = apply.load_config(config)
    updated["tmux"]["history_limit"] = 12345
    apply.dump_config(config, updated)
    result = subprocess.run(
        ["bash", str(ROOT / "scripts/repository/require-generated.sh")],
        env=dict(os.environ),
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 1
    assert "changed since last orcan sync" in result.stderr


def test_double_leading_slash_exclusion_preserves_existing_matching(tmp_path, monkeypatch):
    folder = tmp_path / "remote"
    folder.mkdir()
    changed = []
    monkeypatch.setattr(ownership.os, "chown", lambda path, *args, **kwargs: changed.append(path))
    assert ownership.update_ownership(str(tmp_path), 123, 456, ["/" + str(folder)])
    assert str(folder) in changed
    changed.clear()
    assert ownership.update_ownership(str(tmp_path), 123, 456, [str(folder)])
    assert str(folder) not in changed


def test_literal_names_bypass_globs_and_each_glob_is_translated_once(tmp_path, monkeypatch):
    names = [f"file{i}" for i in range(50)]
    for name in [*names, "item3", "itemA", "line\nbreak", "Keep"]:
        (tmp_path / name).touch()
    patterns = ["item[0-9]", "line*break", *names, "item[0-9]", "keep"]
    translated, visited = [], []
    translate = ownership.fnmatch.translate

    def track(pattern):
        translated.append(pattern)
        return translate(pattern)

    with monkeypatch.context() as scoped:
        scoped.setattr(ownership.fnmatch, "translate", track)
        scoped.setattr(ownership.fnmatch, "fnmatchcase", lambda *_: pytest.fail("per-entry glob"))
        scoped.setattr(ownership.os, "chown", lambda path, *a, **kw: visited.append(Path(path)))
        assert ownership.update_ownership(str(tmp_path), os.getuid() + 1, os.getgid(), [], patterns)
    assert translated == ["item[0-9]", "line*break"]
    assert set(visited) == {tmp_path, tmp_path / "itemA", tmp_path / "Keep"}


def test_ownership_normalizes_exclusions_once_before_walking(tmp_path, monkeypatch):
    excluded = tmp_path / "remote"
    excluded.mkdir()
    (excluded / "file").touch()
    for index in range(50):
        (tmp_path / f"local-{index}").touch()

    original_abspath = os.path.abspath
    normalized = []

    def abspath(path):
        normalized.append(path)
        return original_abspath(path)

    def repeated_commonpath(_paths):
        pytest.fail("Ownership matching should use the precomputed prefixes")

    uid, gid = tmp_path.stat().st_uid, tmp_path.stat().st_gid
    root = str(tmp_path)
    exclusions = [str(excluded), str(tmp_path / "other")]
    with monkeypatch.context() as scoped:
        scoped.setattr(ownership.os.path, "abspath", abspath)
        scoped.setattr(ownership.os.path, "commonpath", repeated_commonpath)
        assert ownership.update_ownership(root, uid, gid, exclusions)
    assert normalized == [root, *exclusions]


@pytest.mark.parametrize(
    "saved_paths, managed, expected",
    [
        (None, "data/custom projects", ["data/custom projects"]),
        ([], "data/custom projects", []),
        (["$ORCAN_PROJECTS_ROOT"], "data", []),
        (["$ORCAN_PROJECTS_ROOT"], "data-other/projects", []),
        (["$ORCAN_PROJECTS_ROOT"], "data/sandbox", ["data/sandbox"]),
    ],
)
def test_managed_projects_default_is_persisted_and_resolves_safely(
    tmp_path, saved_paths, managed, expected
):
    import json

    config = tmp_path / "orcan.config.json"
    initial = {"workspaces": [], "ownership": {"excluded_names": ["saved*"]}}
    if saved_paths is not None:
        initial["ownership"]["excluded_paths"] = saved_paths
    config.write_text(json.dumps(initial))
    before = config.read_bytes()
    adhoc = str(tmp_path / "temporary")
    paths, names = ownership.ownership_policy(
        config, [adhoc], ["temporary*"], ensure_default=True,
        root=str(tmp_path / "data"), managed_projects_root=str(tmp_path / managed),
    )
    assert paths == [adhoc, *(str(tmp_path / item) for item in expected)]
    assert names == ["saved*", "temporary*"]
    if saved_paths is not None:
        assert config.read_bytes() == before
    else:
        initial["ownership"]["excluded_paths"] = ["$ORCAN_PROJECTS_ROOT"]
        assert json.loads(config.read_text()) == initial
    after = config.read_bytes()
    assert ownership.ownership_policy(
        config, [], [], ensure_default=True,
        root=str(tmp_path / "data"), managed_projects_root=str(tmp_path / managed),
    ) == ([str(tmp_path / item) for item in expected], ["saved*"])
    assert config.read_bytes() == after


def test_policy_merges_saved_paths_and_flags_without_walking_any_excluded_tree(tmp_path, monkeypatch):
    import json

    data = tmp_path / "data"
    managed = data / "custom projects"
    saved = data / "saved"
    adhoc = data / "temporary"
    sibling = data / "temporary-sibling"
    for folder in (managed, saved, adhoc, sibling):
        folder.mkdir(parents=True)
        (folder / "file").touch()
    config = tmp_path / "orcan.config.json"
    config.write_text(json.dumps({"ownership": {
        "excluded_paths": ["$ORCAN_PROJECTS_ROOT", str(saved)],
    }}))
    before = config.read_bytes()
    paths, names = ownership.ownership_policy(
        config, [str(adhoc)], [], ensure_default=True, root=str(data),
        managed_projects_root=str(managed),
    )
    scanned = []
    original = os.scandir

    def scan(path):
        scanned.append(path)
        return original(path)

    monkeypatch.setattr(ownership.os, "scandir", scan)
    assert ownership.update_ownership(str(data), os.getuid(), os.getgid(), paths, names)
    assert scanned == [str(data), str(sibling)]
    assert config.read_bytes() == before


@pytest.mark.integration
def test_invalid_workspace_config_does_not_seed_ownership_policy(tmp_path):
    config = tmp_path / "orcan.config.json"
    before = b'{"workspaces":"broken"}\n'
    config.write_bytes(before)
    result = subprocess.run(
        ["bash", str(ROOT / "scripts/repository/sync-runtime.sh")],
        cwd=tmp_path,
        env={
            **os.environ,
            "ORCAN_ROOT": str(ROOT),
            "ORCAN_HOME": str(tmp_path / "home"),
            "ORCAN_DATA": str(tmp_path / "data"),
            "ORCAN_PROJECTS_ROOT": str(tmp_path / "data/sandbox"),
            "CONFIG": str(config),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "workspaces" in result.stderr
    assert config.read_bytes() == before


def test_unwritable_config_default_does_not_skip_ownership_pass(tmp_path, monkeypatch, capsys):
    import sys

    from config_io import ConfigSnapshot

    config = tmp_path / "orcan.config.json"
    before = b'{"workspaces": []}\n'
    config.write_bytes(before)
    data = tmp_path / "data"
    managed = data / "sandbox"
    calls = []

    def denied_save(path, document):
        assert isinstance(document, ConfigSnapshot)
        raise PermissionError("fixture cannot write")

    def record(root, uid, gid, exclusions, patterns):
        calls.append((root, uid, gid, exclusions, patterns))
        return True

    monkeypatch.setattr("config_io.dump_config", denied_save)
    monkeypatch.setattr(ownership, "update_ownership", record)
    monkeypatch.setattr(sys, "argv", [
        "data-ownership.py", "--config", str(config), "--ensure-default",
        "--root", str(data), "--managed-projects-root", str(managed),
        "--uid", "123", "--gid", "456",
    ])
    assert ownership.main() == 0
    assert calls == [(str(data), 123, 456, [str(managed)], [])]
    assert config.read_bytes() == before
    assert "could not save the default ownership exclusion" in capsys.readouterr().err
