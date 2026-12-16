"""Test literal tool mounts and their non-mutating preflight."""
import json
import shutil
import subprocess

import pytest

from ._scripts_loader import load_script

mounts = load_script("tool_config_mounts.py")
apply_config = load_script("apply-config.py")
up_plan = load_script("up-plan.py")


@pytest.mark.parametrize(
    "entries",
    [
        [{"source": "relative", "tool": "example"}],
        [{"source": "/tmp/tool/../other", "tool": "example"}],
        [{"source": "~/.config", "tool": "example"}],
        [{"source": "/tmp/tool", "tool": "orcan"}],
        [{"source": "/tmp/tool", "tool": "cursor"}],
        [{"source": "/tmp/tool", "tool": "example", "access": "write"}],
        [{"source": "/tmp/a", "tool": "example"}, {"source": "/tmp/b", "tool": "example"}],
    ],
)
def test_invalid_tool_mounts(entries):
    with pytest.raises(ValueError):
        mounts.resolve(entries)


def test_preview_does_not_create_source_or_publish_runtime(tmp_path):
    source = tmp_path / "missing"
    config = tmp_path / "orcan.config.json"
    config.write_text(json.dumps({
        "workspaces": [],
        "tool_config_mounts": [{"source": str(source), "tool": "example"}],
    }))
    before = config.read_bytes()
    report = up_plan.preview(config, tmp_path, [])
    assert any("missing or inaccessible" in error for error in report["blockers"])
    assert any(
        entry["target"] == "/home/developer/.config/example" and entry["read_only"]
        for entry in report["mounts"]
    )
    assert config.read_bytes() == before
    assert list(tmp_path.iterdir()) == [config]


def test_symlink_and_nested_mount_are_blocked(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    link = tmp_path / "link"
    link.symlink_to(source)
    entries = mounts.resolve([{"source": str(link), "tool": "example"}])
    issues = mounts.blockers(entries, ["/home/developer/.config/example/nested"])
    assert "without symlinks" in issues[0]
    assert "overlaps" in issues[1]


@pytest.mark.integration
def test_compose_uses_literal_long_form_mounts(tmp_path, monkeypatch):
    docker = shutil.which("docker")
    if not docker or subprocess.run(
        [docker, "compose", "version"], capture_output=True
    ).returncode:
        pytest.skip("Docker Compose is unavailable")
    monkeypatch.setenv("ORCAN_HOME", str(tmp_path))
    readonly = tmp_path / "example # test"
    writable = tmp_path / "other"
    for source in (readonly, writable):
        source.mkdir()
    entries = mounts.resolve([
        {"source": str(readonly), "tool": "example"},
        {"source": str(writable), "tool": "other", "access": "rw"},
    ])
    base = tmp_path / "base.yml"
    base.write_text("services:\n  orcan:\n    image: fixture\n")
    overlay = tmp_path / "overlay.yml"
    overlay.write_text(apply_config.write_compose_projects([], tmp_path, tool_mounts=entries))
    result = subprocess.run(
        [docker, "compose", "--env-file", "/dev/null", "-f", str(base), "-f", str(overlay),
         "config", "--format", "json"],
        check=True, capture_output=True, text=True,
    )
    volumes = json.loads(result.stdout)["services"]["orcan"]["volumes"]
    for entry, read_only in zip(entries, (True, False), strict=True):
        mount = next(row for row in volumes if row["target"] == entry["target"])
        assert mount["type"] == "bind"
        assert mount["source"] == entry["source"]
        assert mount.get("read_only", False) is read_only
        assert mount["bind"]["create_host_path"] is False


def test_tilde_source_cannot_select_an_absolute_path(tmp_path, monkeypatch):
    home = tmp_path / "home"
    outside = tmp_path / "outside" / "tool"
    inside = home / outside.relative_to("/")
    outside.mkdir(parents=True)
    inside.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    entry = {"source": "~/" + str(outside), "tool": "example", "access": "rw"}
    with pytest.raises(ValueError, match="relative to home"):
        mounts.resolve([entry])
    entry["source"] = "~/" + str(inside.relative_to(home))
    assert mounts.resolve([entry])[0]["source"] == str(inside)


def test_preview_warns_about_a_writable_source_alias(tmp_path):
    source = tmp_path / "tool"
    source.mkdir()
    config = tmp_path / "orcan.config.json"
    config.write_text(json.dumps({
        "workspaces": [],
        "tool_config_mounts": [
            {"source": str(source), "tool": "example"},
            {"source": str(source), "tool": "other", "access": "rw"},
        ],
    }))
    report = up_plan.preview(config, tmp_path, [])
    assert report["warnings"] == [
        "Read-only tool mount example overlaps a writable mount source."
    ]
    assert report["warnings"][0] in up_plan.render(report)


def test_preview_warns_about_a_symlinked_writable_root(tmp_path):
    root = tmp_path / "projects"
    source = root / "tool"
    source.mkdir(parents=True)
    alias = tmp_path / "projects-link"
    alias.symlink_to(root)
    config = tmp_path / "orcan.config.json"
    config.write_text(json.dumps({
        "workspaces": [],
        "projects_root": str(alias),
        "tool_config_mounts": [{"source": str(source), "tool": "example"}],
    }))
    report = up_plan.preview(config, tmp_path, [])
    assert report["warnings"] == [
        "Read-only tool mount example overlaps a writable mount source."
    ]
