"""GitLab runtime access uses fixture credentials, never a real host login."""

import json
import shlex

import pytest

from ._plugin_shell import shell as shell  # noqa: PLC0414

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("hostname", ["gitlab.com", "gitlab.company.test"])
def test_gitlab_token_works_for_public_and_company_hosts(shell, tmp_path, hostname):
    result = shell(
        f"orcan_cmd_up --gitlab --gitlab-hostname {hostname}",
        GITLAB_TOKEN="fixture-gitlab",
    )
    assert result.returncode == 0, result.stderr
    overlay = (tmp_path / "mounts/compose-gitlab.generated.yml").read_text()
    assert f'GITLAB_HOST: "{hostname}"' in overlay
    assert 'GITLAB_TOKEN: "${ORCAN_GITLAB_TOKEN:-}"' in overlay
    assert json.loads((tmp_path / "mounts/last-up.json").read_text())["WITH_GITLAB"] == "1"
    for file in (tmp_path / "mounts").iterdir():
        assert "fixture-gitlab" not in file.read_text()
    assert "fixture-gitlab" not in result.stdout + result.stderr
    assert not (tmp_path / "glab-calls").exists()


def test_saved_login_is_selected_by_host_and_resolved_again_on_resume(shell, tmp_path):
    result = shell(
        "orcan_cmd_up --gitlab --gitlab-hostname GITLAB.COMPANY.TEST\norcan_cmd_up --resume",
        GLAB_SAVED_FIXTURE="fixture-saved-gitlab",
    )
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "glab-calls").read_text().splitlines() == [
        "config get token --host gitlab.company.test",
        "config get token --host gitlab.company.test",
    ]


def test_github_and_ci_job_tokens_are_not_used_for_gitlab(shell):
    result = shell(
        "orcan_cmd_up --gitlab", GH_TOKEN="fixture-github", CI_JOB_TOKEN="fixture-job"
    )
    assert result.returncode != 0
    assert "set GITLAB_TOKEN" in result.stderr
    assert "RUN " not in result.stdout


def test_missing_gitlab_auth_prevents_compose_when_github_is_also_enabled(shell):
    result = shell("orcan_cmd_up --github --gitlab", GH_TOKEN="fixture-github")
    assert result.returncode != 0
    assert "set GITLAB_TOKEN" in result.stderr
    assert "RUN " not in result.stdout


def test_legacy_resume_and_plain_start_keep_both_providers_disabled(shell, tmp_path):
    runtime = tmp_path / "mounts"
    runtime.mkdir()
    record = runtime / "last-up.json"
    record.write_text(json.dumps({"WITH_GIT": "0", "WITH_TTYD": "0"}))
    for command in ("orcan_cmd_up --resume", "orcan_cmd_up"):
        result = shell(
            command, GH_TOKEN="fixture-github", GITLAB_TOKEN="fixture-gitlab"
        )
        assert result.returncode == 0, result.stderr
        assert "RUN 0 0 0 0 0 up" in result.stdout
        state = json.loads(record.read_text())
        assert state["WITH_GITHUB"] == state["WITH_GITLAB"] == "0"
        for provider, client in (("github", "gh"), ("gitlab", "glab")):
            assert not (runtime / f"compose-{provider}.generated.yml").exists()
            assert not (tmp_path / f"{client}-calls").exists()


def test_plain_start_resets_provider_flags_from_previous_start(shell, tmp_path):
    record = tmp_path / "mounts/last-up.json"
    enabled = shell(
        "set -x\norcan_cmd_up --github --gitlab",
        GH_TOKEN="fixture-github",
        GITLAB_TOKEN="fixture-gitlab",
    )
    assert enabled.returncode == 0, enabled.stderr
    for token in ("fixture-github", "fixture-gitlab"):
        assert token not in enabled.stdout + enabled.stderr
    state = json.loads(record.read_text())
    assert state["WITH_GITHUB"] == state["WITH_GITLAB"] == "1"

    plain = shell("orcan_cmd_up")
    assert plain.returncode == 0, plain.stderr
    state = json.loads(record.read_text())
    assert state["WITH_GITHUB"] == state["WITH_GITLAB"] == "0"


def test_github_and_gitlab_overlays_compose_together_with_distinct_tokens(
    shell, tmp_path
):
    base = tmp_path / "compose.yml"
    base.write_text("services:\n  orcan:\n    image: busybox\n")
    result = shell(
        "orcan_prepare_github github.com\norcan_prepare_gitlab gitlab.company.test\n"
        "command docker compose --env-file /dev/null -f "
        + shlex.quote(str(base))
        + ' -f "$(orcan_compose_github_file)" -f "$(orcan_compose_gitlab_file)" config --format json',
        GH_TOKEN="fixture-github",
        GITLAB_TOKEN="fixture-gitlab",
    )
    assert result.returncode == 0, result.stderr
    values = json.loads(result.stdout)["services"]["orcan"]["environment"]
    assert values["GH_TOKEN"] == "fixture-github"
    assert values["GITLAB_TOKEN"] == "fixture-gitlab"
    assert values["GITLAB_HOST"] == "gitlab.company.test"
    assert values["CI_JOB_TOKEN"] == ""
    assert values["GLAB_ENABLE_CI_AUTOLOGIN"] == "false"


@pytest.mark.parametrize(
    "github, gitlab, expected",
    [
        (0, 0, set()),
        (1, 0, {"compose-github.generated.yml"}),
        (0, 1, {"compose-gitlab.generated.yml"}),
        (1, 1, {"compose-github.generated.yml", "compose-gitlab.generated.yml"}),
    ],
    ids=["neither", "github", "gitlab", "both"],
)
def test_compose_wrapper_selects_requested_provider_overlays(shell, github, gitlab, expected):
    result = shell(
        'source cli/lib/compose.sh\ndocker() { printf "%s\\n" "$@"; }\n'
        f"orcan_compose_up_run 0 0 0 0 {github} {gitlab} up -d"
    )
    assert result.returncode == 0, result.stderr
    arguments = result.stdout.splitlines()
    overlays = [
        argument.rsplit("/", 1)[-1]
        for argument in arguments
        if argument.endswith(("compose-github.generated.yml", "compose-gitlab.generated.yml"))
    ]
    assert sorted(overlays) == sorted(expected)
    assert arguments[-2:] == ["up", "-d"]
