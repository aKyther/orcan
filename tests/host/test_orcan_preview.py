import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
PREVIEW = ROOT / "scripts" / "dev" / "orcan-preview"


class OrcanPreviewTests(unittest.TestCase):
    def fake_docker_env(
        self,
        tmp: str,
        *,
        project: str = "orcan-dev-ux",
        container_exists: bool = True,
    ) -> tuple[dict[str, str], Path]:
        fake_bin = Path(tmp) / "bin"
        fake_bin.mkdir()
        log = Path(tmp) / "docker.log"
        docker = fake_bin / "docker"
        docker.write_text(
            f"""#!/usr/bin/env bash
set -eu
printf '%s\\n' "$*" >>"{log}"
if [[ "${{1:-}}" == image && "${{2:-}}" == inspect ]]; then exit 0; fi
if [[ "${{1:-}}" == inspect && "${{2:-}}" == --format ]]; then
    if [[ "$3" == *com.docker.compose.project* ]]; then printf '%s\\n' "{project}";
    else printf 'healthy\\n'; fi
    exit 0
fi
if [[ "${{1:-}}" == inspect ]]; then exit {0 if container_exists else 1}; fi
if [[ "${{1:-}}" == exec && "$*" == *inspect.getfile* ]]; then
    printf '%s\n' "${{PREVIEW_TEST_COCKPIT_SOURCE:-}}"
fi
exit 0
""",
            encoding="utf-8",
        )
        docker.chmod(0o755)
        env = {
            **os.environ,
            "PATH": f"{fake_bin}:{os.environ['PATH']}",
            "ORCAN_PREVIEW_DOCKER": str(docker),
            "ORCAN_PREVIEW_ROOT": str(Path(tmp) / "state"),
        }
        return env, log

    def run_preview(
        self, *args: str, **overrides: str
    ) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as tmp:
            env = {key: value for key, value in os.environ.items() if not key.startswith("ORCAN_PREVIEW_")}
            env.update({"ORCAN_PREVIEW_ROOT": tmp, **overrides})
            return subprocess.run(
                [str(PREVIEW), *args],
                cwd=ROOT,
                env=env,
                check=False,
                text=True,
                capture_output=True,
                timeout=10,
            )

    def test_refuses_production_identifiers(self) -> None:
        cases = (
            ({"ORCAN_PREVIEW_PROJECT": "orcan"}, "preview Compose project must not be 'orcan'"),
            ({"ORCAN_PREVIEW_INSTANCE": "1"}, "preview instance must not use orcan-1"),
            ({"ORCAN_PREVIEW_IMAGE": "orcan:latest"}, "preview image must not use a product alias"),
            ({"ORCAN_PREVIEW_PORT": "7681"}, "preview must not use the default ttyd port 7681"),
        )
        for overrides, diagnostic in cases:
            with self.subTest(overrides=overrides):
                result = self.run_preview("check", **overrides)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(diagnostic, result.stderr)

    def test_url_uses_the_configured_port(self) -> None:
        result = self.run_preview("url", ORCAN_PREVIEW_PORT="19001")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "http://127.0.0.1:19001")

    def test_check_generates_an_isolated_loopback_profile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = self.run_preview("check", ORCAN_PREVIEW_ROOT=tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("developer UX isolation check OK", result.stdout)
            config = json.loads((Path(tmp) / "home/orcan.config.json").read_text())
            self.assertEqual(config["ttyd"]["bind"], "127.0.0.1")
            self.assertEqual(config["image"], "orcan:dev-ux")

    def test_saved_lan_bind_is_not_reused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state"
            state.mkdir()
            (state / "settings.json").write_text(
                json.dumps({"ORCAN_PREVIEW_BIND": "0.0.0.0"}), encoding="utf-8"
            )
            result = self.run_preview("check", ORCAN_PREVIEW_ROOT=str(state))
            self.assertEqual(result.returncode, 0, result.stderr)
            config = state / "home" / "orcan.config.json"
            self.assertEqual(
                json.loads(config.read_text(encoding="utf-8"))["ttyd"]["bind"],
                "127.0.0.1",
            )

    def test_check_accepts_isolated_custom_identifiers(self) -> None:
        result = self.run_preview(
            "check",
            ORCAN_PREVIEW_PROJECT="orcan-review-a",
            ORCAN_PREVIEW_INSTANCE="review-a",
            ORCAN_PREVIEW_IMAGE="orcan:review-a",
            ORCAN_PREVIEW_PORT="19001",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_help_documents_lifecycle_commands(self) -> None:
        result = self.run_preview("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        for command in (
            "start",
            "restart",
            "build",
            "rebuild",
            "stop",
            "status",
            "url",
            "logs",
            "enter",
            "shell",
            "checklist",
            "doctor",
            "smoke",
            "reset",
            "check",
        ):
            self.assertIn(command, result.stdout)

    def test_build_only_delegates_to_docker_without_starting_preview(self) -> None:
        for args in ([], ["--no-cache"]):
            with self.subTest(args=args), tempfile.TemporaryDirectory() as tmp:
                env, log = self.fake_docker_env(tmp)
                result = subprocess.run(
                    [str(PREVIEW), "build", *args],
                    cwd=ROOT,
                    env={**env, "ORCAN_PREVIEW_IMAGE": "orcan:isolated-build"},
                    check=False,
                    text=True,
                    capture_output=True,
                    timeout=10,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                calls = log.read_text(encoding="utf-8").splitlines()
                self.assertEqual(len(calls), 1)
                self.assertTrue(calls[0].startswith("build --tag orcan:isolated-build "))
                self.assertEqual("--no-cache" in calls[0], bool(args))
                self.assertFalse((Path(tmp) / "state").exists())

    def test_build_refuses_product_aliases_before_calling_docker(self) -> None:
        for image in ("orcan", "orcan:5.0.109", "docker.io/library/orcan:latest"):
            with self.subTest(image=image), tempfile.TemporaryDirectory() as tmp:
                env, log = self.fake_docker_env(tmp)
                result = subprocess.run(
                    [str(PREVIEW), "build"],
                    cwd=ROOT,
                    env={**env, "ORCAN_PREVIEW_IMAGE": image},
                    check=False,
                    text=True,
                    capture_output=True,
                    timeout=10,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("preview image", result.stderr)
                self.assertFalse(log.exists())

    def test_doctor_accepts_cockpit_from_checkout_plugin_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env, _ = self.fake_docker_env(tmp)
            home = Path(env["ORCAN_PREVIEW_ROOT"]) / "home"
            home.mkdir(parents=True)
            (home / "orcan.config.json").write_text("{}", encoding="utf-8")
            env["PREVIEW_TEST_COCKPIT_SOURCE"] = str(
                ROOT / "plugins/cockpit/src/orcan_cockpit/__init__.py"
            )
            result = subprocess.run(
                [str(PREVIEW), "doctor"],
                cwd=ROOT,
                env=env,
                check=False,
                text=True,
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("[OK] cockpit runs directly from checkout source", result.stdout)

    def test_smoke_refuses_live_identity_before_calling_docker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env, log = self.fake_docker_env(tmp, project="orcan")
            result = subprocess.run(
                [str(PREVIEW), "smoke"],
                cwd=ROOT,
                env={**env, "ORCAN_PREVIEW_PROJECT": "orcan", "ORCAN_PREVIEW_INSTANCE": "1"},
                check=False,
                text=True,
                capture_output=True,
                timeout=10,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("preview Compose project", result.stderr)
            self.assertFalse(log.exists())

    def test_checklist_covers_the_core_manual_flow(self) -> None:
        result = self.run_preview("checklist")
        self.assertEqual(result.returncode, 0, result.stderr)
        for expected in (
            "workspace list",
            "F4",
            "F1",
            "Ctrl+Space",
            "Alt+1",
            "resizing",
            "browser refresh",
            "480x320",
            "make dev-a11y",
            "make dev-test",
        ):
            self.assertIn(expected, result.stdout)

    def test_settings_file_is_data_not_shell_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state"
            state.mkdir()
            marker = Path(tmp) / "executed"
            (state / "settings.json").write_text(
                json.dumps({"ORCAN_PREVIEW_PORT": f"$(touch {marker})", "ORCAN_PREVIEW_BIND": "0.0.0.0"}),
                encoding="utf-8",
            )
            result = subprocess.run(
                [str(PREVIEW), "url"],
                cwd=ROOT,
                env={**os.environ, "ORCAN_PREVIEW_ROOT": str(state)},
                check=False,
                text=True,
                capture_output=True,
                timeout=10,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(marker.exists())

    def test_start_uses_only_the_developer_compose_project(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT, prefix=".dev-ux-test-") as tmp:
            env, log = self.fake_docker_env(tmp)
            result = subprocess.run(
                [str(PREVIEW), "start"],
                cwd=ROOT,
                env=env,
                check=False,
                text=True,
                capture_output=True,
                timeout=15,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            calls = log.read_text(encoding="utf-8")
            self.assertIn("compose --project-name orcan-dev-ux", calls)
            self.assertNotIn("--project-name orcan ", calls)
            self.assertNotIn("build --tag", calls)

    def test_stop_falls_back_to_exact_verified_container(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT, prefix=".dev-ux-test-") as tmp:
            env, log = self.fake_docker_env(tmp)
            result = subprocess.run(
                [str(PREVIEW), "stop"],
                cwd=ROOT,
                env=env,
                check=False,
                text=True,
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            calls = log.read_text(encoding="utf-8")
            self.assertIn("stop orcan-dev-ux", calls)
            self.assertIn("rm orcan-dev-ux", calls)
            self.assertNotIn("orcan-1", calls)

    def test_status_refuses_same_name_from_another_project(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT, prefix=".dev-ux-test-") as tmp:
            env, _ = self.fake_docker_env(tmp, project="foreign-project")
            result = subprocess.run(
                [str(PREVIEW), "status"],
                cwd=ROOT,
                env=env,
                check=False,
                text=True,
                capture_output=True,
                timeout=10,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("refusing to touch", result.stderr)

    def test_unknown_fixture_scenarios_are_rejected(self) -> None:
        for scenario in ("errors", "production"):
            with self.subTest(scenario=scenario):
                result = self.run_preview("check", ORCAN_PREVIEW_SCENARIO=scenario)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f"invalid preview scenario: {scenario}", result.stderr)

    def test_scenario_changes_the_generated_fixture(self) -> None:
        configs: dict[str, dict] = {}
        for scenario in ("empty", "busy", "long-names"):
            with tempfile.TemporaryDirectory() as tmp:
                result = self.run_preview(
                    "check", ORCAN_PREVIEW_ROOT=tmp, ORCAN_PREVIEW_SCENARIO=scenario,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                cfg = Path(tmp) / "home/orcan.config.json"
                configs[scenario] = json.loads(cfg.read_text())

        rendered = {json.dumps(c, sort_keys=True) for c in configs.values()}
        self.assertEqual(
            len(rendered), 3, "each scenario must write a distinct fixture"
        )
        # "busy" stays the stable visual-regression baseline.
        self.assertEqual(configs["busy"]["workspaces"][0]["name"], "dev-ux")
        self.assertEqual(configs["empty"]["tmux"]["initial_windows"], 1)
        self.assertEqual(len(configs["long-names"]["workspaces"][0]["projects"]), 2)

    def test_mutating_command_refuses_an_existing_operation_lock(self) -> None:
        with tempfile.TemporaryDirectory(dir=ROOT, prefix=".dev-ux-test-") as tmp:
            env, _ = self.fake_docker_env(tmp)
            lock = Path(env["ORCAN_PREVIEW_ROOT"]) / "operation.lock"
            lock.mkdir(parents=True)
            (lock / "owner").write_text(f"{os.getpid()} restart\n", encoding="utf-8")
            result = subprocess.run(
                [str(PREVIEW), "start"],
                cwd=ROOT,
                env=env,
                check=False,
                text=True,
                capture_output=True,
                timeout=10,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("another preview operation", result.stderr)

    def test_start_automatically_chooses_a_free_default_port(self) -> None:
        import socket

        with socket.socket() as occupied:
            occupied.bind(("127.0.0.1", 0))
            port = occupied.getsockname()[1]
            with tempfile.TemporaryDirectory(dir=ROOT, prefix=".dev-ux-test-") as tmp:
                env, _ = self.fake_docker_env(tmp, container_exists=False)
                state = Path(env["ORCAN_PREVIEW_ROOT"])
                state.mkdir()
                (state / "settings.json").write_text(
                    json.dumps({"ORCAN_PREVIEW_PORT": str(port), "ORCAN_PREVIEW_BIND": "127.0.0.1", "ORCAN_PREVIEW_SCENARIO": "busy"}),
                    encoding="utf-8",
                )
                result = subprocess.run(
                    [str(PREVIEW), "start"],
                    cwd=ROOT,
                    env=env,
                    check=False,
                    text=True,
                    capture_output=True,
                    timeout=15,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"Port {port} is busy; selected", result.stdout)


if __name__ == "__main__":
    unittest.main()
