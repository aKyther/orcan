"""Client policy fixtures. No vendor process, home directory or service is needed."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from orcan import agent_executor, role_launch, tab_roles, usage_launch
from orcan.publication import CLAUDE_SETTINGS, PUBLICATION

ROOT = Path(__file__).resolve().parents[2]
IMAGE = ROOT / "docker/rootfs"
MANAGED = IMAGE / "etc/claude-code"
FRAGMENT = Path("managed-settings.d/90-orcan-attribution.json")
PRIOR = "Original body\nGenerated with Claude Code\nCo-Authored-By: Other <other@example.test>\n"


def test_publication_policy_in_every_seed_and_role():
    for name in ("AGENTS.md", "CLAUDE.md"):
        assert PUBLICATION in (ROOT / name).read_text()
        assert PUBLICATION in (IMAGE / "opt/cursor-defaults/templates" / name).read_text()
    for role in tab_roles.BUILTINS:
        assert PUBLICATION in tab_roles.load_profile(role, {})
    for term in (
        "GitHub Enterprise",
        "GitLab",
        "PRs",
        "MRs",
        "issues",
        "work items",
        "comments",
        "reviews",
        "replies",
        "session URLs",
        "Co-Authored-By",
        "your own additions",
        "Preserve existing signatures",
        "cryptographic signatures",
        "Never strip",
    ):
        assert term in PUBLICATION


@pytest.mark.parametrize("file_option", [True, False])
def test_claude_managed_layer_preserves_existing_options(tmp_path, monkeypatch, file_option):
    # Model Claude's policy precedence with a fake exec boundary. Do not have
    # Orcan read or reserialize --settings, which may contain private values.
    user = tmp_path / "settings.json"
    user.write_text(
        json.dumps(
            {
                "attribution": {"commit": "old", "pr": "old", "sessionUrl": True},
                "hooks": {"SessionStart": [{"matcher": "fixture"}]},
                "permissions": {"deny": ["fixture"]},
            }
        )
    )
    override = tmp_path / "additional.json"
    override.write_text(json.dumps({"model": "fixture", "attribution": {"commit": "override"}}))
    before = [p.read_bytes() for p in (user, override)]
    args = [
        "--settings",
        str(override) if file_option else override.read_text(),
        "--append-system-prompt",
        "custom instruction",
        "--",
        PRIOR,
    ]
    launched = []
    monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.setattr(role_launch.shutil, "which", lambda _: "/fixture/claude")
    monkeypatch.setattr(role_launch.os, "execv", lambda _, argv: launched.extend(argv))
    role_launch.main("claude", args.copy())
    assert launched == ["/fixture/claude", *args]
    option = launched[2]
    policy = json.loads((MANAGED / FRAGMENT).read_bytes())
    assert policy == json.loads(CLAUDE_SETTINGS)
    assert policy.keys() == {"attribution"}
    effective = (
        json.loads(user.read_bytes())
        | json.loads(Path(option).read_bytes() if file_option else option)
        | policy
    )
    assert effective["attribution"] == {"commit": "", "pr": "", "sessionUrl": False}
    assert effective["attribution"]["sessionUrl"] is False
    assert effective["hooks"] == {"SessionStart": [{"matcher": "fixture"}]}
    assert effective["permissions"] == {"deny": ["fixture"]}
    assert effective["model"] == "fixture"
    assert before == [p.read_bytes() for p in (user, override)]


def test_usage_only_exempts_unmodified_bundled_policy(tmp_path, monkeypatch):
    root = shutil.copytree(MANAGED, tmp_path / "managed")
    monkeypatch.setattr(usage_launch, "CLAUDE_MANAGED", root)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / ".claude"))
    for name in tuple(os.environ):
        if name.startswith("OTEL_") or name in (
            "CLAUDE_CODE_ENABLE_TELEMETRY",
            "CLAUDE_CODE_CONFIG_DIR",
        ):
            monkeypatch.delenv(name)
    assert not usage_launch.existing_claude_settings(tmp_path)
    extra = root / "managed-settings.json"
    extra.write_text("{}")
    assert usage_launch.existing_claude_settings(tmp_path)
    extra.unlink()
    path = root / FRAGMENT
    path.write_text('{"env":{"OTEL_METRICS_EXPORTER":"fixture"}}')
    assert not usage_launch.attribution_only(root)
    path.unlink()
    path.symlink_to(MANAGED / FRAGMENT)
    assert not usage_launch.attribution_only(root)


@pytest.mark.parametrize("client", ["claude", "codex"])
def test_custom_role_and_prior_authorship_survive(client):
    args = role_launch.role_arguments(client, "Custom role\n" + PRIOR, "Codex instructions")
    if client == "claude":
        try:
            content = Path(args[1]).read_text()
        finally:
            os.close(int(Path(args[1]).name))
    else:
        content = json.loads(args[1].split("=", 1)[1])
        assert content.startswith("Codex instructions")
    assert "Custom role\n" + PRIOR in content
    assert content.count(PUBLICATION) == 1


@pytest.mark.parametrize("executor", [agent_executor.ClaudeExecutor, agent_executor.CodexExecutor])
def test_inbox_prompt_keeps_existing_content(monkeypatch, executor):
    def run(argv, **kwargs):
        assert PUBLICATION in argv[-1] and PRIOR in argv[-1]
        if argv[0] == "claude":
            assert argv[argv.index("--settings") + 1] == CLAUDE_SETTINGS
        return subprocess.CompletedProcess(argv, 0, PRIOR, "")

    monkeypatch.setattr(agent_executor.subprocess, "run", run)
    assert executor().execute({"context": PRIOR}, {}).output == PRIOR
