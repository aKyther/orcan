"""Reconcile the generated runtime configuration into host workspace metadata."""

import json
from pathlib import Path

from ._scripts_loader import load_script

ROOT = Path(__file__).resolve().parents[2]
reconcile_host = load_script("reconcile-host.py")


def test_host_reconcile_maps_workspace_and_preserves_storage_and_stale_data(
    tmp_path, monkeypatch, capsys,
):
    repo = tmp_path / "checkout"
    repo.mkdir()
    home = tmp_path / "orcan"
    meta = home / "workspaces/demo"
    stale = meta / "app"
    stale.mkdir(parents=True)
    (stale / "legacy.txt").write_text("previous workspace data")
    runtime_path = home / "mounts/runtime-config.json"
    runtime_path.parent.mkdir()
    container_root = "/home/developer/workspaces/demo"
    storage = {"path": "/mnt/archive/data", "mount_path": "/mnt/archive", "require_mount": True}
    runtime_path.write_text(json.dumps({
        "storage": storage,
        "workspaces": [
            {
                "name": "demo", "root": container_root, "meta_path": str(meta),
                "projects": [{"name": "app", "path": str(repo), "workspace_path": f"{container_root}/app"}],
            },
            {"name": "disabled", "meta_path": str(meta.parent / "disabled"), "enabled": False},
        ],
    }))
    monkeypatch.setenv("ORCAN_CONFIG_HOST", str(runtime_path))
    monkeypatch.setenv("ORCAN_WORKSPACES_DIR", str(meta.parent))
    monkeypatch.setenv("ORCAN_REDIS_ENABLED", "0")
    monkeypatch.setenv("ORCAN_NAMED_INSTANCE", "")
    monkeypatch.setenv("ORCAN_CONTEXT_AGENTS_JSON", "{}")
    monkeypatch.setattr("sys.argv", ["reconcile-host.py", "--root", str(ROOT), "--home", str(home)])

    assert reconcile_host.main() == 0

    assert stale.is_symlink() and stale.resolve() == repo
    assert (meta / "app.orcan-reconcile-bak/legacy.txt").read_text() == "previous workspace data"
    manifest = json.loads((meta / ".manifest.json").read_text())
    assert manifest["workspace"]["root"] == str(meta)
    assert manifest["projects"][0]["workspace_path"] == str(meta / "app")
    assert manifest["storage"].items() >= storage.items()
    assert not (meta.parent / "disabled").exists()
    assert "host workspaces reconciled: 1" in capsys.readouterr().out
