"""Line-mode settings wizard and its transactional save boundary."""

from __future__ import annotations

import json

import pytest

from ._scripts_loader import load_script

sw = load_script("settings-wizard.py")


@pytest.mark.parametrize(
    "windows, expected",
    [("5", 5), ("99", 9), ("not-a-number", 3)],
    ids=["valid", "clamped", "invalid"],
)
def test_tmux_input_sets_prefix_and_valid_window_count(monkeypatch, windows, expected):
    answers = iter(["count", windows, "win"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    config = {"workspaces": [{"name": "acme", "projects": []}]}
    sw.edit_tmux(config)
    assert config == {
        "workspaces": [{"name": "acme", "projects": []}],
        "tmux": {"initial_windows": expected, "window_prefix": "win"},
    }


@pytest.mark.parametrize(
    ("answers", "names"),
    [
        (["preset"], ["assistant", "coder", "reviewer"]),
        (["custom", '["QA, check", "coder"]'], ["QA, check", "coder"]),
        (["custom", '["same", "same"]'], None),
    ],
)
def test_tmux_named_layout_preserves_unrelated_settings(monkeypatch, answers, names):
    source = iter(answers)
    monkeypatch.setattr("builtins.input", lambda prompt: next(source))
    previous = {"initial_windows": 4, "window_prefix": "work", "history_limit": 32000}
    config = {"tmux": previous.copy()}
    sw.edit_tmux(config)
    assert config["tmux"] == (previous if names is None else previous | {"initial_window_names": names})


@pytest.fixture
def config_path(tmp_path, monkeypatch):
    path = tmp_path / "orcan.config.json"
    monkeypatch.setattr("sys.argv", ["settings-wizard.py", "--config", str(path)])
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    return path


def test_saving_defaults_preserves_workspaces_and_skips_unselected_sections(config_path, monkeypatch):
    original = {"workspaces": [{"name": "acme", "projects": []}]}
    config_path.write_text(json.dumps(original))
    answers = iter(["n", "n", "n", "n", "y"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))

    sw.main()

    assert json.loads(config_path.read_text()) == {**original, "tmux": sw.DEFAULT_TMUX}


@pytest.mark.parametrize("save", [False, True], ids=["discard", "save"])
def test_storage_and_legacy_plugin_settings_share_one_save_boundary(config_path, monkeypatch, save):
    original = {
        "workspaces": [{"name": "acme", "projects": []}],
        "executor": {"workers": 3},
        "ttyd": {"host_port": 17682},
    }
    config_path.write_text(json.dumps(original))
    before = config_path.read_bytes()
    answers = iter(["/mnt/archive/orcan-data", "/mnt/archive"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))

    def answer(label, default=False):
        if label == "Save these settings?":
            return save
        if label.startswith("Enable "):
            return default
        return label.startswith(("Configure an artifact", "Choose startup plugins", "Require this mountpoint"))

    monkeypatch.setattr(sw, "ask_yes_no", answer)

    sw.main()

    assert not (config_path.parent / "mounts").exists()
    if not save:
        assert config_path.read_bytes() == before
        return

    data = json.loads(config_path.read_text())
    assert data["workspaces"] == original["workspaces"]
    assert data["storage"] == {
        "path": "/mnt/archive/orcan-data",
        "mount_path": "/mnt/archive",
        "require_mount": True,
    }
    assert data["plugins"]["redis"]["workers"] == 3
    assert data["plugins"]["redis"]["enabled"] is False
    assert data["plugins"]["ttyd"]["host_port"] == 17682
    assert {"executor", "ttyd"}.isdisjoint(data)


def test_explicit_dash_disables_existing_storage(config_path, monkeypatch):
    workspaces = [{"name": "acme", "projects": []}]
    config_path.write_text(json.dumps({
        "workspaces": workspaces,
        "storage": {
            "path": "/mnt/archive/data",
            "mount_path": "/mnt/archive",
            "require_mount": True,
        },
    }))
    answers = iter(["n", "y", "-", "-", "y", "n", "n", "y"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))

    sw.main()

    saved = json.loads(config_path.read_text())
    assert saved["workspaces"] == workspaces
    assert saved["storage"] == {"path": "", "mount_path": "", "require_mount": True}


def test_performance_profile_selection(config_path, monkeypatch):
    config_path.write_text('{"workspaces":[]}')
    answers = iter(["n", "n", "n", "y", "invalid", "Interactive", "y"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    sw.main()
    assert json.loads(config_path.read_text())["performance_profile"] == "interactive"
