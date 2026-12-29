"""Exercise the actual settings generator and leased wrapper with private tools."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from orcan import performance, project_runtime

from ._scripts_loader import load_script

ROOT = Path(__file__).resolve().parents[2]
LIB = ROOT / "docker/rootfs/usr/local/lib"
TOOL = LIB.parent / "bin/orcan-python-tool"
SettingsModel = load_script("settings_tui.py").SettingsModel


@pytest.mark.parametrize("bad", [None, 1, [], {}, True, "Balanced", "background", ""])
def test_profile_validation_preserves_draft(tmp_path, bad):
    path = tmp_path / "chosen.json"
    path.write_text("{}")
    model = SettingsModel(path)
    with pytest.raises(ValueError, match="performance_profile"):
        model.set_resource("performance_profile", bad)
    with pytest.raises(ValueError, match="performance_profile"):
        model.replace_draft({"performance_profile": bad})
    assert not model.dirty and path.read_text() == "{}"


def test_cycle_back_to_implicit_normal_keeps_settings_clean(tmp_path):
    path = tmp_path / "chosen.json"
    path.write_text("{}")
    model = SettingsModel(path)
    for name in ("balanced", "interactive", "normal"):
        model.set_resource("performance_profile", name)
    assert not model.dirty and model.next_actions() == []


def test_profile_schema_matches_runtime():
    schema = json.loads((ROOT / "orcan.config.schema.json").read_text())
    field = schema["properties"]["performance_profile"]
    assert field["enum"] == list(performance.PROFILES)
    assert field["default"] == performance.profile_name({}) == "normal"


@pytest.mark.parametrize(
    "tool, args, heavy",
    [
        ("cargo", ["+stable", "-q", "test", "--profile", "release"], True),
        ("cargo", ["bench"], True),
        ("cargo", ["c"], True),
        ("cargo", ["run", "--", "build"], False),
        ("cargo", ["test", "--help"], False),
        ("cargo", ["--config", "test", "metadata"], False),
        ("cargo", ["metadata"], False),
        ("gradle", ["assemble", "check"], True),
        ("gradlew", ["test"], True),
        ("gradle", ["test", "run"], False),
        ("sbt", ["compile"], True),
        ("sbt", [], False),
        ("sbt", ["console"], False),
        ("pytest", ["--help"], False),
        ("uv", ["run", "bash"], False),
        ("rustup", ["show"], False),
    ],
)
def test_only_recognized_builds_change_priority(tool, args, heavy, monkeypatch, tmp_path):
    changed = []
    monkeypatch.setattr(os, "getpriority", lambda *_: 0)
    monkeypatch.setattr(os, "setpriority", lambda *args: changed.append(args[-1]))
    env = {"CARGO_HOME": str(tmp_path)}
    performance.apply("balanced", tool, args, args if tool == "cargo" else None, env)
    assert changed == ([5] if heavy else [])
    assert ("RUST_TEST_THREADS" in env) == (tool == "cargo" and heavy)


FAKE = """
import fcntl, json, os, sys
from pathlib import Path
if "locate-project" in sys.argv:
    print(Path.cwd() / "Cargo.toml")
    sys.exit(0)
locked = False
if os.getenv("CARGO_TARGET_DIR"):
    with open(os.environ["EXPECTED_LEASE"], "rb") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            locked = True
print(json.dumps({
    "locked": locked,
    "args": sys.argv[1:],
    "target": os.getenv("CARGO_TARGET_DIR"),
    "nice": os.getpriority(os.PRIO_PROCESS, 0),
    "threads": [os.getenv(key) for key in ("CARGO_BUILD_JOBS", "RUST_TEST_THREADS", "RAYON_NUM_THREADS")],
}))
sys.exit(17)
"""


@pytest.fixture
def tools():
    # /tmp may be noexec. Keep executable fixtures private like other host tests.
    with tempfile.TemporaryDirectory(prefix=".orcan-test.", dir=ROOT) as folder:
        yield Path(folder)


@pytest.mark.integration
def test_settings_sync_to_managed_process(tmp_path, tools):
    home = tmp_path / "instance"
    checkout = tmp_path / "checkout"
    for path in (home, checkout):
        path.mkdir()
    (checkout / "Cargo.toml").touch()
    for name in ("cargo", "rustup"):
        tool = tools / name
        tool.write_text(f"#!{sys.executable}\n" + FAKE)
        tool.chmod(0o700)
    config = home / "orcan.config.json"
    project = {"name": "app", "path": str(checkout)}
    config.write_text(json.dumps({"workspaces": [{"name": "lab", "projects": [project]}]}))
    mounts = home / "mounts"
    runtime = tmp_path / "runtime"
    target = runtime / project_runtime.Project("lab", checkout, checkout).runtime_path
    lease = runtime / ".leases" / project_runtime.workspace_id("lab")
    initial = os.getpriority(os.PRIO_PROCESS, 0)

    def sync(profile):
        model = SettingsModel(config)
        if profile:
            model.set_resource("performance_profile", profile)
            assert any(line.endswith("-> " + profile) for line in model.review())
            assert model.save() == ["orcan sync"]
        subprocess.run(
            ["bash", ROOT / "scripts/repository/sync-runtime.sh"],
            cwd=home,
            timeout=20,
            check=True,
            capture_output=True,
            env={
                "HOME": str(tmp_path),
                "CONFIG": str(config),
                "PATH": os.environ["PATH"],
                "ORCAN_HOME": str(home),
                "ORCAN_ROOT": str(ROOT),
                "ORCAN_DATA": str(tmp_path / "data"),
                "ORCAN_RUNTIME_DIR": str(mounts),
                "ORCAN_NAMED_INSTANCE": "sample",
                "PYTHONDONTWRITEBYTECODE": "1",
            },
        )
        assert (
            json.loads((mounts / "runtime-config.json").read_text()).get("performance_profile")
            == profile
        )

    # Load the source wrapper with only its managed runtime root redirected.
    driver = """
import os, runpy, sys
from pathlib import Path
from orcan import project_runtime
project_runtime.RUNTIME_ROOT = Path(sys.argv[2])
main = runpy.run_path(sys.argv[1])["main"]
sys.argv = sys.argv[3:]
os.nice(int(os.getenv("EXTRA_NICE", "0")))
sys.exit(main())
"""

    def run(*args, cwd=checkout, **values):
        proc = subprocess.run(
            [sys.executable, "-c", driver, TOOL, runtime, *args],
            cwd=cwd,
            timeout=10,
            capture_output=True,
            text=True,
            check=False,
            env={
                "HOME": str(tmp_path),
                "PATH": str(tools),
                "PYTHONPATH": str(LIB),
                "ORCAN_CONFIG": str(mounts / "runtime-config.json"),
                "EXPECTED_LEASE": str(lease),
                "PYTHONDONTWRITEBYTECODE": "1",
                **values,
            },
        )
        assert proc.returncode == 17, proc.stderr
        row = json.loads(proc.stdout)
        if cwd == checkout:
            assert row["locked"] and row["target"] == str(target / "rust/target")
        else:
            assert not row["locked"] and not row["target"]
        assert os.getpriority(os.PRIO_PROCESS, 0) == initial
        return row["nice"], row["threads"], row["args"]

    unchanged = (initial, [None] * 3)
    sync(None)
    assert run("cargo", "test")[:2] == unchanged
    sync("balanced")
    args = ["build", "--profile", "release"]
    assert run("cargo", *args) == (max(initial, 5), ["2"] * 3, args)
    assert run("cargo", "build", cwd=tmp_path)[:2] == unchanged
    assert run("cargo", "run", "--", "test")[:2] == unchanged
    assert run("orcan-project-tool", "--profile", "default", "cargo", "test")[:2] == unchanged
    assert run("orcan-project-tool", "--profile", "background", "cargo", "test")[:2] == (
        max(initial, 10),
        ["1"] * 3,
    )
    assert run("cargo", "test", "-j1")[1:] == ([None, "2", "2"], ["test", "-j1"])
    assert run(
        "cargo",
        "test",
        CARGO_BUILD_JOBS="1",
        RUST_TEST_THREADS="3",
        RAYON_NUM_THREADS="1",
        EXTRA_NICE="14",
    )[:2] == (min(19, initial + 14), ["1", "3", "1"])
    assert run("cargo", "test", "--", "--test-threads=1")[1] == ["2", None, "2"]
    assert run("cargo", "test", "--config", "build.jobs=1")[1] == [None] * 3
    assert run("cargo", "test", MAKEFLAGS="-j1")[1] == [None, "2", "2"]
    sync("interactive")
    args = ["run", "stable", "cargo", "test", "--", "--nocapture"]
    assert run("rustup", *args) == (max(initial, 10), ["1"] * 3, args)
    (checkout / ".cargo").mkdir()
    (checkout / ".cargo/config.toml").write_text("[build]\njobs=1\n")
    assert run("cargo", "build")[1] == [None] * 3
    sync("normal")
    assert run("cargo", "build")[:2] == unchanged
