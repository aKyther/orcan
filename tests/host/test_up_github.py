"""Runtime access flags and host-specific GitHub credentials; all tokens are fixtures."""

from __future__ import annotations

import json
import shlex
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

from ._plugin_shell import shell as shell  # noqa: PLC0414


@pytest.mark.parametrize(
    "hostname,variable",
    [
        ("github.com", "GH_TOKEN"),
        ("company.ghe.com", "GH_TOKEN"),
        ("github.company.test", "GH_ENTERPRISE_TOKEN"),
    ],
)
def test_matching_token_is_not_written_to_runtime_files(
    shell, tmp_path, hostname, variable
):
    result = shell(
        f"orcan_cmd_up --github --github-hostname {hostname}",
        **{variable: "fixture-right-token", "GH_SAVED_FIXTURE": "fixture-saved-token"},
    )
    assert result.returncode == 0, result.stderr
    assert "RUN 0 0 0 0 1 up" in result.stdout
    files = list((tmp_path / "mounts").iterdir())
    for file in files:
        assert "fixture-right-token" not in file.read_text()
    overlay = (tmp_path / "mounts/compose-github.generated.yml").read_text()
    assert f'{variable}: "${{ORCAN_GITHUB_TOKEN:-}}"' in overlay
    assert f'GH_HOST: "{hostname}"' in overlay
    assert not (tmp_path / "gh-calls").exists()
    assert "fixture-right-token" not in result.stdout + result.stderr


def test_wrong_token_family_is_not_reused_and_missing_auth_does_not_stop(
    shell, tmp_path
):
    result = shell(
        "orcan_cmd_up --github --github-hostname github.company.test",
        GH_TOKEN="fixture-cloud-token",
    )
    assert result.returncode != 0
    assert "GH_ENTERPRISE_TOKEN" in result.stderr
    assert "RUN " not in result.stdout
    assert not (tmp_path / "mounts").exists()
    assert (
        tmp_path / "gh-calls"
    ).read_text().strip() == "auth token --hostname github.company.test"


def test_saved_login_and_resume_resolve_the_exact_host_again(shell, tmp_path):
    result = shell(
        "orcan_cmd_up --github --github-hostname GITHUB.COMPANY.TEST\n"
        "orcan_cmd_up --resume\n",
        GH_SAVED_FIXTURE="fixture-saved-token",
    )
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "gh-calls").read_text().splitlines() == [
        "auth token --hostname github.company.test",
        "auth token --hostname github.company.test",
    ]
    assert (
        '"GITHUB_HOSTNAME": "github.company.test"'
        in (tmp_path / "mounts/last-up.json").read_text()
    )
    assert "fixture-saved-token" not in result.stdout + result.stderr


def test_enterprise_token_is_not_used_for_github_com(shell):
    result = shell("orcan_cmd_up --github", GH_ENTERPRISE_TOKEN="fixture-enterprise")
    assert result.returncode != 0
    assert "set GH_TOKEN" in result.stderr
    assert "RUN " not in result.stdout


def test_resume_skips_compose_if_saved_login_is_no_longer_available(shell):
    result = shell(
        "orcan_cmd_up --github\nunset GH_TOKEN\norcan_cmd_up --resume\n",
        GH_TOKEN="fixture-token",
    )
    assert result.returncode != 0
    assert [line for line in result.stdout.splitlines() if line.startswith("RUN ")] == [
        "RUN 0 0 0 0 1 config",
        "RUN 0 0 0 0 1 up",
    ]
    assert "set GH_TOKEN" in result.stderr


def test_compose_receives_the_selected_token_without_literal_overlay_values(
    shell, tmp_path
):
    # Real Compose config only; no Docker daemon access or container lifecycle.
    base = tmp_path / "compose.yml"
    base.write_text("services:\n  orcan:\n    image: busybox\n")
    result = shell(
        "orcan_prepare_github github.company.test\n"
        "command docker compose --env-file /dev/null -f "
        + shlex.quote(str(base))
        + ' -f "$(orcan_compose_github_file)" config --format json',
        GH_ENTERPRISE_TOKEN="fixture-enterprise-token",
        GH_TOKEN="fixture-cloud-token",
    )
    assert result.returncode == 0, result.stderr
    environment = json.loads(result.stdout)["services"]["orcan"]["environment"]
    assert environment["GH_HOST"] == "github.company.test"
    assert environment["GH_ENTERPRISE_TOKEN"] == "fixture-enterprise-token"
    assert environment["GH_TOKEN"] == ""
    assert (
        "fixture-enterprise-token"
        not in (tmp_path / "mounts/compose-github.generated.yml").read_text()
    )


def test_network_overlay_still_joins_both_networks(shell, tmp_path):
    base = tmp_path / "compose.yml"
    base.write_text("services:\n  orcan:\n    image: busybox\n")
    result = shell(
        "orcan_write_network_overlay fixture-network >/dev/null\n"
        "command docker compose --env-file /dev/null -f "
        + shlex.quote(str(base))
        + ' -f "$(orcan_compose_network_file)" config --format json'
    )
    assert result.returncode == 0, result.stderr
    config = json.loads(result.stdout)
    assert set(config["services"]["orcan"]["networks"]) == {"default", "orcan_ext"}
    assert config["networks"]["orcan_ext"]["name"] == "fixture-network"
    assert config["networks"]["orcan_ext"]["external"] is True


def test_redis_flag_resume_and_plain_reset(shell, tmp_path):
    result = shell("orcan_cmd_up --with-redis\norcan_cmd_up --resume\n")
    assert result.returncode == 0, result.stderr
    assert json.loads((tmp_path / "mounts/last-up.json").read_text())["WITH_REDIS"] == "1"
    assert json.loads((tmp_path / "mounts/up-state.json").read_text())["WITH_REDIS"] == "1"
    result = shell("orcan_cmd_up\n")
    assert result.returncode == 0, result.stderr
    assert json.loads((tmp_path / "mounts/last-up.json").read_text())["WITH_REDIS"] == "0"


def test_redis_compose_overlay_is_opt_in(shell):
    script = 'unset -f orcan_compose_up_run\nsource cli/lib/compose.sh\norcan_compose_project_args() { local -n out="$1"; out=(); }\ndocker() { printf "%s\\n" "$*"; }\norcan_compose_up_run 0 0 0 0 0 0 config\n'
    enabled = shell(script, ORCAN_REDIS_ENABLED="1")
    assert enabled.returncode == 0, enabled.stderr
    assert "plugins/redis/compose.yml" in enabled.stdout
    disabled = shell(script, ORCAN_REDIS_ENABLED="0")
    assert disabled.returncode == 0, disabled.stderr
    assert "plugins/redis/compose.yml" not in disabled.stdout


def test_plain_up_uses_plugin_settings_without_rewriting_configuration(shell, tmp_path):
    config = tmp_path / "orcan.config.json"
    data = {"workspaces": [], "plugins": {
        "github": {"enabled": True, "hostname": "github.company.test"},
        "redis": {"enabled": True, "workers": 5, "max_running": 5},
    }}
    config.write_text(json.dumps(data))
    original = config.read_bytes()
    result = shell("orcan_cmd_up", GH_SAVED_FIXTURE="fixture-plugin-token")
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "gh-calls").read_text().strip() == "auth token --hostname github.company.test"
    record = json.loads((tmp_path / "mounts/last-up.json").read_text())
    assert record["plugins"]["redis"]["workers"] == 5
    assert record["plugins"]["github"]["enabled"] is True
    assert "fixture-plugin-token" not in (tmp_path / "mounts/last-up.json").read_text()
    assert config.read_bytes() == original


def test_one_start_disable_does_not_acquire_configured_host_token(shell, tmp_path):
    (tmp_path / "orcan.config.json").write_text(json.dumps({"plugins": {"github": {"enabled": True}}}))
    result = shell("orcan_cmd_up --without github", GH_SAVED_FIXTURE="fixture-unused")
    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "gh-calls").exists()
    assert not (tmp_path / "mounts/compose-github.generated.yml").exists()


def test_file_profile_is_private_and_resume_does_not_inject_tokens(shell, tmp_path):
    config = tmp_path / "orcan.config.json"
    config.write_text(json.dumps({"plugins": {"github": {"enabled": True, "file_profile": True}}}))
    original = config.read_bytes()
    result = shell(
        'docker() { id -u; }\norcan_cmd_up\norcan_cmd_up --resume\n',
        GH_TOKEN="fixture-global", GH_ENTERPRISE_TOKEN="fixture-enterprise",
    )
    assert result.returncode == 0, result.stderr
    profile = tmp_path / "auth/github"
    assert profile.stat().st_mode & 0o777 == 0o700
    assert profile.parent.stat().st_mode & 0o777 == 0o700
    assert not (tmp_path / "gh-calls").exists()
    overlay = json.loads((tmp_path / "mounts/compose-github.generated.yml").read_text())
    service = overlay["services"]["orcan"]
    assert service["volumes"] == [{
        "type": "bind", "source": str(profile), "target": "/run/orcan/github-profile",
        "bind": {"create_host_path": False},
    }]
    for key in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN", "GH_HOST"):
        assert service["environment"][key] == ""
    saved = json.loads((tmp_path / "mounts/last-up.json").read_text())
    assert saved["plugins"]["github"]["file_profile"] is True
    assert "fixture-global" not in result.stdout + result.stderr
    assert "fixture-enterprise" not in result.stdout + result.stderr
    assert config.read_bytes() == original


@pytest.mark.parametrize("blocker", ["old-image", "symlink", "public-file", "overlapping-mount"])
def test_file_profile_blocks_unsafe_start_before_compose(shell, tmp_path, blocker):
    (tmp_path / "orcan.config.json").write_text(json.dumps({
        "plugins": {"github": {"enabled": True, "file_profile": True}},
    }))
    auth = tmp_path / "auth"
    if blocker == "symlink":
        other = tmp_path / "elsewhere"
        other.mkdir(mode=0o700)
        auth.symlink_to(other, target_is_directory=True)
    if blocker == "public-file":
        auth.mkdir(mode=0o700)
        profile = auth / "github"
        profile.mkdir(mode=0o700)
        fixture = profile / "hosts.yml"
        fixture.write_text("fixture, never read")
        fixture.chmod(0o644)
    result = shell(
        "orcan_cmd_up" if blocker == "old-image" else "docker() { id -u; }\norcan_cmd_up",
        ORCAN_PROJECTS_ROOT=str(tmp_path) if blocker == "overlapping-mount" else "",
    )
    assert result.returncode != 0
    assert "RUN " not in result.stdout
    assert not (tmp_path / "gh-calls").exists()
    if blocker in {"old-image", "overlapping-mount"}:
        assert not auth.exists()
    if blocker == "public-file":
        assert fixture.stat().st_mode & 0o777 == 0o644


def check_host_job_control(command, env):
    import os
    import pty
    import select
    import signal
    from contextlib import suppress

    shell, terminal = pty.fork()
    if shell == 0:
        os.execvpe("bash", ["bash", "--noprofile", "--norc", "-i"], env | {"PS1": "fixture-shell> "})

    def wait_for(marker):
        response = b""
        while marker not in response:
            assert select.select([terminal], [], [], 5)[0], response
            chunk = os.read(terminal, 4096)
            assert chunk, response
            response += chunk
            assert len(response) < 32768
        return response

    try:
        wait_for(b"fixture-shell> ")
        os.write(terminal, (shlex.join(command) + "\n").encode())
        wait_for(b"fixture prompt: ")
        os.write(terminal, b"\x1a")
        assert b"Stopped" in wait_for(b"fixture-shell> ")
        os.write(terminal, b"fg\n")
        wait_for(b"gh tty")
        os.write(terminal, b"typed answer\n")
        wait_for(b"fixture-shell> ")
        os.write(terminal, b'printf "fixture exit %s\\n" "$?"\n')
        wait_for(b"fixture exit 37")
    finally:
        os.close(terminal)
        with suppress(ProcessLookupError):
            os.kill(shell, signal.SIGKILL)
        os.waitpid(shell, 0)


def test_host_profile_uses_selected_config_and_cleans_up_on_sigterm():
    import os
    import signal
    import tempfile
    import time

    root = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory(prefix=".orcan-gh-cli-test-", dir=root) as temporary:
        fixture = Path(temporary)
        tools = fixture / "bin"
        tools.mkdir()
        gh = tools / "gh"
        gh.write_text('''#!/usr/bin/env python3
import json
import os
import subprocess
import sys
import time
from pathlib import Path
if sys.argv[1:] == ["--version"]:
    print("gh version 2.96.0")
    raise SystemExit(0)
assert "GH_TOKEN" not in os.environ
assert os.environ["DBUS_SESSION_BUS_ADDRESS"] == "unix:path=/dev/null"
git = Path(os.environ["GIT_CONFIG_GLOBAL"])
git.write_text("fixture changes only")
receipt = Path(os.environ["FIXTURE_RESULT"])
if "tty" in sys.argv[1:]:
    assert os.isatty(0) and os.tcgetpgrp(0) == os.getpgrp()
    assert input("fixture prompt: ") == "typed answer"
child = None
if "wait" in sys.argv[1:]:
    child = subprocess.Popen([sys.executable, "-c", """
import os
import signal
import sys
import time
from pathlib import Path
marker = Path(os.environ["FIXTURE_RESULT"])
def terminate(_signum, _frame):
    marker.with_suffix(".terminated").touch()
    sys.exit(0)
signal.signal(signal.SIGTERM, terminate)
marker.with_suffix(".ready").touch()
time.sleep(60)
"""])
    while not receipt.with_suffix(".ready").exists():
        time.sleep(0.01)
pending = receipt.with_suffix(".tmp")
pending.write_text(json.dumps({
    "args": sys.argv[1:], "pid": os.getpid(),
    "profile": os.environ["GH_CONFIG_DIR"], "git": str(git),
    "child": child.pid if child else None,
}))
pending.replace(receipt)
if "wait" in sys.argv[1:]:
    time.sleep(60)
raise SystemExit(37)
''')
        gh.chmod(0o755)
        homes = fixture / "config/instances"
        for name, enabled in (("chosen", True), ("disabled", False)):
            home = homes / name
            home.mkdir(parents=True)
            (home / "auth").mkdir(mode=0o700)
            (home / "auth/github").mkdir(mode=0o700)
            (home / "orcan.config.json").write_text(json.dumps({
                "plugins": {"github": {"enabled": enabled, "file_profile": enabled}},
            }))
        receipt = fixture / "receipt.json"
        environment = {
            "PATH": f"{tools}:{os.environ['PATH']}", "HOME": str(fixture),
            "ORCAN_INSTANCES_ROOT": str(homes.parent), "ORCAN_DATA": str(fixture / "data"),
            "FIXTURE_RESULT": str(receipt), "GH_TOKEN": "fixture-ambient",
        }

        def command(name, *args):
            return [str(root / "bin/orcan"), "--instance", name, "gh", *args]

        denied = subprocess.run(
            command("disabled", "api"),
            env=environment | {"CONFIG": str(homes / "chosen/orcan.config.json")},
            capture_output=True, timeout=10,
        )
        assert denied.returncode != 0
        assert not receipt.exists()
        allowed = environment | {"CONFIG": str(homes / "disabled/orcan.config.json")}
        normal = subprocess.run(command("chosen", "api", "spaced arg"), env=allowed,
                                capture_output=True, timeout=10)
        assert normal.returncode == 37, normal.stderr
        result = json.loads(receipt.read_text())
        assert result["args"] == ["api", "spaced arg"]
        assert result["profile"] == str(homes / "chosen/auth/github")
        assert not Path(result["git"]).exists()
        receipt.unlink()

        check_host_job_control(command("chosen", "tty"), allowed)
        receipt.unlink()

        with subprocess.Popen(command("chosen", "wait"), env=allowed) as parent:
            try:
                for _ in range(100):
                    if receipt.exists():
                        break
                    time.sleep(0.05)
                result = json.loads(receipt.read_text())
                parent.send_signal(signal.SIGTERM)
                assert parent.wait(timeout=10) == 143
                assert not Path(result["git"]).exists()
                with pytest.raises(ProcessLookupError):
                    os.kill(result["pid"], 0)
                assert receipt.with_suffix(".terminated").exists()
                stat_file = Path(f"/proc/{result['child']}/stat")
                if stat_file.exists():
                    assert stat_file.read_text().split(") ", 1)[1][0] == "Z"
            finally:
                if parent.poll() is None:
                    parent.kill()

def test_configured_basic_terminal_auth_fails_before_compose_without_credential(shell, tmp_path):
    (tmp_path / "orcan.config.json").write_text(json.dumps({"plugins": {"ttyd": {"enabled": True, "authentication": "basic"}}}))
    result = shell("orcan_cmd_up", TTYD_CREDENTIAL="")
    assert result.returncode != 0
    assert "RUN " not in result.stdout
    assert "requires process TTYD_CREDENTIAL" in result.stderr
