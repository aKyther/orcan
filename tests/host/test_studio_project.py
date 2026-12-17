"""Reviewed Studio project operations against a disposable Git remote."""

import argparse
import json
import subprocess
from dataclasses import replace

import pytest

from ._scripts_loader import load_script

project = load_script("studio-project.py")
pytestmark = pytest.mark.integration


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    projects = tmp_path / "sandbox"
    repo = projects / "P"
    repo.mkdir(parents=True)
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "--bare", str(remote))
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.email", "fixture@example.test")
    git(repo, "config", "user.name", "Fixture")
    git(repo, "commit", "--allow-empty", "-m", "original")
    original = git(repo, "rev-parse", "HEAD")
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "commit", "--allow-empty", "-m", "reviewed")
    commit = git(repo, "rev-parse", "HEAD")
    git(repo, "push", "origin", "HEAD:refs/heads/topic")
    git(repo, "reset", "--hard", original)
    home = tmp_path / "instances" / "fixture"
    home.mkdir(parents=True)
    config = home / "orcan.config.json"
    config.write_text(
        json.dumps(
            {
                "workspaces": [
                    {
                        "name": "populated",
                        "projects": [{"name": "original", "path": str(repo)}],
                    }
                ]
            }
        )
    )
    monkeypatch.setenv("ORCAN_PROJECTS_ROOT", str(projects))
    monkeypatch.setenv("ORCAN_NAMED_INSTANCE", "fixture")

    def invoke(action, **fields):
        request = {
            "version": 1,
            "repository": str(repo),
            "workspace": "review",
            "project": "P",
            "new_workspace": True,
            **fields,
        }
        return project.execute(
            argparse.Namespace(
                action=action,
                request=json.dumps(request),
                projects=str(projects),
                home=str(home),
                instance="fixture",
                config=str(config),
            )
        )

    return invoke, repo, config, original, commit


def test_pr_creates_trackable_checkout_and_attaches_to_populated_workspace(
    checkout, monkeypatch
):
    invoke, repo, config, original, commit = checkout
    resolver = project.resolve_remote
    monkeypatch.setattr(
        project,
        "resolve_remote",
        lambda *args, **kwargs: replace(
            resolver(*args, **kwargs), github=("github.com", "fixture", "P")
        ),
    )
    same = {
        "id": 12,
        "full_name": "fixture/P",
        "html_url": "https://github.com/fixture/P",
    }
    fork = {**same, "id": 99}
    row = {
        "number": 42,
        "title": "Synthetic",
        "state": "open",
        "html_url": "https://github.com/fixture/P/pull/42",
        "user": {"login": "fixture"},
        "base": {"repo": same},
        "head": {"repo": same, "ref": "topic", "sha": commit},
    }
    monkeypatch.setattr(
        project,
        "github_api",
        lambda remote, enterprise, suffix: (
            row
            if suffix == "/42"
            else [
                row,
                {**row, "number": 43, "head": {**row["head"], "repo": fork}},
                {**row, "number": 44, "head": {**row["head"], "repo": None}},
            ]
        ),
    )
    found = invoke("sources", remote="origin", pulls=True)
    assert [pull["number"] for pull in found["pulls"]] == [42]
    fields = {"mode": "pull", "remote": "origin", "pull": 42}
    preview = invoke("plan", **fields)["plan"]
    assert preview["commit"] == commit
    assert preview["upstream"] == "origin/topic"
    applied = invoke("apply", review=preview["review"], **fields)
    path = applied["result"]["path"]
    assert git(path, "rev-parse", "HEAD") == commit
    assert git(path, "rev-parse", "--abbrev-ref", "@{upstream}") == "origin/topic"
    assert git(repo, "branch", "--show-current") == "main"
    assert git(repo, "rev-parse", "HEAD") == original
    assert invoke("apply", review=preview["review"], **fields)["outcome"] == "complete"
    fields.update(workspace="populated", new_workspace=False, reuse=True, project="PR")
    preview = invoke("plan", **fields)["plan"]
    assert preview["destination"] == path
    assert invoke("apply", review=preview["review"], **fields)["outcome"] == "complete"
    workspaces = json.loads(config.read_text())["workspaces"]
    assert workspaces[0]["projects"] == [
        {"name": "original", "path": str(repo)},
        {"name": "PR", "path": path},
    ]


def test_changed_remote_and_partial_attach_retry(checkout, monkeypatch):
    invoke, repo, _, original, _ = checkout
    fields = {"mode": "remote", "remote": "origin", "branch": "topic"}
    old = invoke("plan", **fields)["plan"]
    git(repo, "push", "--force", "origin", "HEAD:refs/heads/topic")
    with pytest.raises(project.Refusal, match="changed"):
        invoke("apply", review=old["review"], **fields)
    git(repo, "branch", "topic", old["commit"])
    with pytest.raises(project.Refusal, match="differs"):
        invoke("plan", **fields)
    git(repo, "branch", "-D", "topic")
    current = invoke("plan", **fields)["plan"]
    with monkeypatch.context() as local:

        def fail(*args):
            raise OSError("fixture attachment failure")

        local.setattr(project, "dump_config", fail)
        partial = invoke("apply", review=current["review"], **fields)
    assert partial["outcome"] == "partial"
    path = partial["result"]["path"]
    assert git(path, "rev-parse", "HEAD") == original
    retry = {**fields, "mode": "retry", "checkout": path, "commit": original}
    reviewed = invoke("plan", **retry)["plan"]
    assert invoke("apply", review=reviewed["review"], **retry)["outcome"] == "complete"
    git(repo, "push", "origin", ":refs/heads/topic")
    with pytest.raises(project.Refusal, match="disappeared"):
        invoke("plan", **fields)


def test_api_is_optional_and_unapproved_hosts_never_receive_an_api_request(
    checkout, monkeypatch
):
    from studio_project_sources import Remote, github_api

    invoke, repo, _, _, commit = checkout
    calls = []

    def unexpected_http(*args, **kwargs):
        calls.append("HTTP")
        raise AssertionError("an unapproved host must not receive a request")

    monkeypatch.setitem(github_api.__globals__, "build_opener", unexpected_http)
    with pytest.raises(
        project.Refusal, match="Authorize this exact Enterprise hostname"
    ):
        github_api(
            Remote("origin", "", ("wrong.example", "fixture", "P")), "", "?state=open"
        )
    result = invoke("sources", remote="origin", pulls=True)
    assert result["github_error"]["code"] == "bad_remote"
    assert result["branches"] == [{"branch": "topic", "commit": commit}]
    remote_url = git(repo, "remote", "get-url", "origin")
    git(repo, "config", "url.https://wrong.example/fake.insteadOf", remote_url)
    with pytest.raises(project.Refusal, match="rewritten"):
        invoke("sources", remote="origin", pulls=True)
    assert not calls


def test_host_token_is_used_only_for_approved_authority(monkeypatch):
    from studio_project_sources import Remote, github_api

    observed = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return None

        def read(self, _limit):
            return b"[]"

    class Opener:
        def open(self, request, timeout):
            observed.append(
                (request.full_url, request.get_header("Authorization"), timeout)
            )
            return Response()

    monkeypatch.setenv("GH_ENTERPRISE_TOKEN", "synthetic-host-token")
    monkeypatch.setitem(
        github_api.__globals__, "build_opener", lambda redirect: Opener()
    )
    remote = Remote(
        "origin", "git@approved.example:fixture/P", ("approved.example", "fixture", "P")
    )
    result = github_api(remote, "approved.example", "?state=open&per_page=50&page=1")
    assert result == []
    assert observed == [
        (
            "https://approved.example/api/v3/repos/fixture/P/pulls?state=open&per_page=50&page=1",
            "Bearer synthetic-host-token",
            8,
        )
    ]
    assert "synthetic-host-token" not in repr(result)


def test_named_instance_cli_route_is_read_only(checkout, monkeypatch):
    from pathlib import Path

    _, repo, config, _, commit = checkout
    base = config.parent.parent.parent
    cli = Path(__file__).resolve().parents[2] / "bin" / "orcan"
    monkeypatch.setenv("ORCAN_INSTANCES_ROOT", str(base))
    monkeypatch.setenv("ORCAN_DATA", str(base))
    monkeypatch.setenv("ORCAN_PROJECTS_ROOT", str(repo.parent))
    monkeypatch.delenv("ORCAN_NAMED_INSTANCE", raising=False)
    monkeypatch.delenv("ORCAN_INSTANCE", raising=False)
    monkeypatch.delenv("ORCAN_READ_ONLY", raising=False)
    before = config.read_bytes()
    result = subprocess.check_output(
        [
            str(cli),
            "--instance",
            "fixture",
            "studio",
            "project",
            "sources",
            "--request",
            json.dumps({"version": 1, "repository": str(repo), "remote": "origin"}),
        ],
        cwd=base,
        text=True,
    )
    response = json.loads(result)
    assert response["ok"], response
    assert response["branches"] == [{"branch": "topic", "commit": commit}]
    assert config.read_bytes() == before
    assert not (repo.parent / ".worktrees").exists()


def test_mount_local_branch_new_branch_and_attach(checkout):
    invoke, repo, config, original, commit = checkout
    git(repo, "branch", "local-topic", commit)

    def apply(**fields):
        plan = invoke("plan", **fields)["plan"]
        return invoke("apply", review=plan["review"], **fields)["result"]["path"]

    mounted = apply(mode="mount", workspace="mount", project="mount")
    assert mounted == str(repo)
    selected = apply(
        mode="local", branch="local-topic", workspace="local", project="local"
    )
    assert git(selected, "rev-parse", "HEAD") == commit
    created = apply(
        mode="new",
        branch="explicit",
        start="local-topic",
        workspace="new",
        project="new",
    )
    assert git(created, "rev-parse", "HEAD") == commit
    attached = apply(
        mode="attach", repository=created, workspace="attach", project="attach"
    )
    assert attached == created
    assert git(repo, "rev-parse", "HEAD") == original
    assert {
        workspace["name"] for workspace in json.loads(config.read_text())["workspaces"]
    } == {"populated", "mount", "local", "new", "attach"}
