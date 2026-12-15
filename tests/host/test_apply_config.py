"""Unit tests for apply-config helpers and a tempfile e2e apply."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

import pytest

from ._scripts_loader import load_script

pytestmark = pytest.mark.integration

apply_config = load_script("apply-config.py")


class NormalizeWorkspacesTests(unittest.TestCase):
    def test_workspaces_array(self) -> None:
        raw = apply_config.normalize_workspaces_raw(
            {
                "workspaces": [
                    {
                        "name": "app",
                        "projects": [{"name": "p", "path": "/tmp"}],
                    }
                ]
            }
        )
        self.assertEqual(len(raw), 1)
        self.assertEqual(raw[0]["name"], "app")

    def test_rejects_projects_dir(self) -> None:
        with self.assertRaises(SystemExit):
            apply_config.normalize_workspaces_raw({"projects_dir": "/x"})

    def test_empty_workspaces_supports_a_container_before_context_is_added(
        self,
    ) -> None:
        self.assertEqual(apply_config.normalize_workspaces_raw({"workspaces": []}), [])
        self.assertEqual(apply_config.primary_workspace([])["root"], "/home/developer")


@pytest.mark.parametrize("state", ["plain", "checkout", "malformed"])
def test_non_worktree_does_not_add_a_git_metadata_mount(tmp_path, state):
    if state == "checkout":
        (tmp_path / ".git").mkdir()
    elif state == "malformed":
        (tmp_path / ".git").write_text("not a real pointer\n")
    assert apply_config.worktree_git_dir_paths({str(tmp_path)}) == set()


def test_managed_root_env_lookup():
    assert apply_config.managed_projects_root({}) is None
    assert apply_config.managed_projects_root({"ORCAN_PROJECTS_ROOT": "/x/projects"}) == Path("/x/projects")


def test_managed_root_omits_only_covered_project_binds(tmp_path):
    managed = tmp_path / "managed"
    project = managed / "managed-project"
    external = tmp_path / "external"
    project.mkdir(parents=True)
    external.mkdir()
    alias = tmp_path / "managed-alias"
    alias.symlink_to(managed, target_is_directory=True)
    projects = [{"projects": [{"path": str(path)} for path in (project, external)]}]

    for root in (managed, alias):
        compose = apply_config.write_compose_projects(projects, tmp_path, managed_root=root)
        assert f'      - "{project}:{project}"' not in compose.splitlines()
        assert f'      - "{external}:{external}"' in compose.splitlines()

    legacy = apply_config.write_compose_projects(projects, tmp_path, managed_root=None)
    assert f'      - "{project}:{project}"' in legacy.splitlines()
    assert f'      - "{external}:{external}"' in legacy.splitlines()


def test_rejects_project_path_under_workspace_meta(tmp_path, capsys):
    project = tmp_path / "workspaces/demo/app"
    project.mkdir(parents=True)
    config = {"workspaces": [{"name": "demo", "projects": [{"name": "app", "path": str(project)}]}]}
    with pytest.raises(SystemExit):
        apply_config.build_from_config(config, tmp_path)
    assert "must not live under workspace meta" in capsys.readouterr().err


class ApplyConfigE2ETests(unittest.TestCase):
    def test_apply_writes_runtime_artifacts(self) -> None:
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            root = Path(tmp)
            proj = root / "proj"
            proj.mkdir()
            (root / ".env.example").write_text(
                "USER_UID=1000\nUSER_GID=1000\n", encoding="utf-8"
            )
            cfg = {
                "workspaces": [
                    {
                        "name": "demo",
                        "projects": [
                            {"name": "app", "path": str(proj.resolve())},
                        ],
                    }
                ],
                "tmux": {"initial_windows": 2, "window_prefix": "tab"},
                "ttyd": {
                    "port": 7681,
                    "host_port": 7681,
                    "font_size": 19,
                    "font_family": "monospace",
                    "renderer": "canvas",
                    "theme": "dark",
                },
                "resources": {
                    "cpus": 2,
                    "memory": "4g",
                    "shm_size": "1g",
                    "tmpfs_size": "1g",
                },
                "review": {"client": "codex", "max_rounds": 5, "max_questions": 2, "max_diff_kib": 320, "codex_model": "test-sol"},
            }
            (root / "orcan.config.json").write_text(
                json.dumps(cfg, indent=2) + "\n", encoding="utf-8"
            )

            # Invoke main with argv
            old_argv = sys.argv
            try:
                sys.argv = [
                    "apply-config.py",
                    "--root",
                    str(root),
                    "--config",
                    str(root / "orcan.config.json"),
                ]
                apply_config.main()
            finally:
                sys.argv = old_argv

            runtime = root / "mounts" / "runtime-config.json"
            compose = root / "mounts" / "compose-projects.generated.yml"
            manifest = root / "workspaces" / "index.json"
            env = root / ".env"

            self.assertTrue(runtime.is_file())
            self.assertTrue(compose.is_file())
            self.assertTrue(manifest.is_file())
            self.assertFalse(list(runtime.parent.glob("*.code-workspace")))
            try:
                sys.argv = ["apply-config.py", "--root", str(root), "--export-workspace", "demo"]
                apply_config.main()
                sys.argv.append("--container")
                apply_config.main()
            finally:
                sys.argv = old_argv
            host_export = runtime.parent / "demo.host.code-workspace"
            container_export = runtime.parent / "demo.container.code-workspace"
            self.assertEqual(json.loads(host_export.read_text())["folders"][0]["path"],
                             str(root / "workspaces" / "demo"))
            self.assertEqual(json.loads(container_export.read_text())["folders"][0]["path"],
                             "/home/developer/workspaces/demo")

            self.assertFalse(env.exists())

            runtime_data = json.loads(runtime.read_text(encoding="utf-8"))
            self.assertEqual(runtime_data["workspaces"][0]["name"], "demo")
            self.assertEqual(runtime_data["ttyd"]["renderer"], "canvas")
            self.assertEqual(runtime_data["review"]["max_rounds"], 5)
            self.assertEqual(runtime_data["review"]["max_questions"], 2)
            self.assertEqual(runtime_data["review"]["max_diff_kib"], 320)
            self.assertEqual(runtime_data["review"]["codex_model"], "test-sol")

            compose_text = compose.read_text(encoding="utf-8")
            self.assertIn(str(proj.resolve()), compose_text)

            values = apply_config.host_environment(cfg, root, runtime_data)
            self.assertEqual(values["WORKSPACE_NAME"], "demo")
            self.assertEqual(values["TTYD_RENDERER"], "canvas")

    def test_rejects_unknown_ttyd_renderer(self) -> None:
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            root = Path(tmp)
            project = root / "project"
            project.mkdir()
            cfg = {
                "workspaces": [
                    {
                        "name": "demo",
                        "projects": [{"name": "app", "path": str(project)}],
                    }
                ],
                "ttyd": {"renderer": "dom"},
            }
            with self.assertRaises(SystemExit):
                apply_config.build_from_config(cfg, root)

def test_apply_mounts_linked_checkout_and_only_main_repository_metadata(
    tmp_path, committed_git_repo_factory, monkeypatch
):
    root = tmp_path
    monkeypatch.setenv("ORCAN_PROJECTS_ROOT", str(root / "managed"))
    main_repo = committed_git_repo_factory(root / "main-checkout")
    worktree_path = root / "elsewhere" / "linked-worktree"
    worktree_path.parent.mkdir()
    subprocess.run(
        ["git", "-C", str(main_repo), "worktree", "add", "--detach", str(worktree_path)],
        check=True,
        capture_output=True,
    )

    (root / ".env.example").write_text(
        "USER_UID=1000\nUSER_GID=1000\n", encoding="utf-8"
    )
    cfg = {
        "workspaces": [
            {
                "name": "demo",
                "projects": [{"name": "app", "path": str(worktree_path)}],
            }
        ]
    }
    (root / "orcan.config.json").write_text(
        json.dumps(cfg, indent=2) + "\n", encoding="utf-8"
    )

    monkeypatch.setattr(
        sys, "argv",
        ["apply-config.py", "--root", str(root), "--config", str(root / "orcan.config.json")],
    )
    apply_config.main()

    compose = (root / "mounts/compose-projects.generated.yml").read_text()
    git_dir = (main_repo / ".git").resolve()
    binds = {line.strip() for line in compose.splitlines() if line.strip().startswith("- ")}
    assert f'- "{worktree_path}:{worktree_path}"' in binds
    assert f'- "{git_dir}:{git_dir}"' in binds
    assert f'- "{main_repo}:{main_repo}"' not in binds


def test_external_project_hash_path_is_a_compose_bind(tmp_path, monkeypatch):
    """Set ORCAN_TEST_MOUNT_IMAGE and use a daemon-visible --basetemp to test the live bind."""
    if shutil.which("docker") is None:
        pytest.skip("Docker Compose CLI unavailable")
    version = subprocess.run(
        ["docker", "compose", "version"], capture_output=True, check=False,
    )
    if version.returncode:
        pytest.skip("Docker Compose CLI unavailable")

    project = tmp_path / "external # project"
    project.mkdir()
    (project / "sentinel").write_text("from the original folder")
    monkeypatch.setenv("ORCAN_WORKSPACES_DIR", str(tmp_path / "workspaces"))
    compose = tmp_path / "compose.yml"
    compose.write_text(
        apply_config.write_compose_projects(
            [{"projects": [{"path": str(project)}]}], tmp_path, tmp_path / "managed",
        )
    )
    image = os.environ.get("ORCAN_TEST_MOUNT_IMAGE")
    base = tmp_path / "base.yml"
    base.write_text(json.dumps({"services": {"orcan": {"image": image or "unused"}}}))
    prefix = [
        "docker", "compose", "--env-file", "/dev/null", "-p", f"orcan-mount-{uuid.uuid4().hex}",
        "-f", str(base), "-f", str(compose),
    ]
    rendered = subprocess.run(
        [*prefix, "config", "--format", "json"], capture_output=True, text=True,
        check=True, timeout=20,
    )
    volumes = json.loads(rendered.stdout)["services"]["orcan"]["volumes"]
    assert any(
        volume["type"] == "bind" and volume["source"] == volume["target"] == str(project)
        for volume in volumes
    )
    workspace_audit = load_script("workspace-audit.py")
    assert str(project) in workspace_audit.compose_bind_paths(compose)

    if image:
        try:
            actual = subprocess.run(
                [*prefix, "run", "--rm", "--no-deps", "--pull", "never",
                 "--entrypoint", "cat", "orcan", str(project / "sentinel")],
                capture_output=True, text=True, timeout=60, check=True,
            )
            assert actual.stdout == "from the original folder"
        finally:
            subprocess.run(
                [*prefix, "down"], capture_output=True, check=True, timeout=30,
            )
