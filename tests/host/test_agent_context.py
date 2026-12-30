"""Selected clients own only their own generated context and global settings."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "docker/rootfs/usr/local/lib"))
from orcan import agent_context, memory
from orcan.publication import PUBLICATION
from orcan.reconcile import apply_workspaces
from orcan.workspaces import format_status, project_needs_init

TEMPLATES = ROOT / "docker/rootfs/opt/cursor-defaults/templates/workspace"


def apply(tmp_path, selected):
    root = tmp_path / "workspaces/demo"
    cfg = {"workspaces": [{"name": "demo", "root": str(root), "projects": []}]}
    apply_workspaces(cfg, TEMPLATES, tmp_path / "workspaces", agents=set(selected))
    return root


@pytest.mark.parametrize(
    "selected",
    [
        [],
        ["codex"],
        ["claude"],
        ["cursor"],
        ["cursor", "claude"],
        ["gemini", "copilot"],
    ],
)
def test_workspace_matrix(tmp_path, selected):
    root = apply(tmp_path, selected)
    agents = (root / "AGENTS.md").read_text()
    assert PUBLICATION in agents
    assert "## Orcan project environments" in agents
    assert "UV_PROJECT_ENVIRONMENT" in agents
    assert "recap --file -" in agents
    review = agents.split("## Agent review", 1)[1].split("\n## ", 1)[0]
    assert (
        "directs a message, work assignment, or review request to an agent named by role "
        "or exact tab name, that request authorizes sending it in the same turn"
    ) in review
    assert "instructions to coordinate with another agent" in review
    assert "If there is no unique match, ask which tab to use" in review
    assert "Check that the selected pane is ready" in review
    assert "message command below, and report delivery" in review
    assert "draft or copy-ready prompt in chat" in review
    assert "one owner for each deliverable" in agents
    assert "implementation request itself authorizes the coder handoff" in agents
    assert "Review, publication and deployment require separate authorization" in agents
    assert "APPROVED, CHANGES_REQUESTED or BLOCKED" in review
    assert "APPROVE, CHANGES_REQUESTED or an authorized QUESTION" in review
    assert "PENDING_FINAL_REVIEW" in review and "reviewed and current SHAs" in review
    assert "tracked request, use the supplied reply command once" in review
    assert "Never extend the round limit yourself" in review
    assert "A single tab review stays single" in review
    assert "authorized tab fix cycle has no default round limit" in review
    assert "No round count is required" in review
    assert "Stop on APPROVED, BLOCKED, no new diff, reaching the user’s limit" in review
    assert "withdrawn authorization or repeated disagreement without progress" in review
    assert "only confirmed blockers and regressions" in review
    assert "stop before editing and report the blocker" in review
    assert "sends each ready revision to the reviewer and waits for the verdict" in review
    assert "reviewer independently checks each new revision" in review
    assert "Stop edits and publication" in review
    assert "These caps never authorize extra paid calls" in review
    assert "Managed `start` defaults to one round" in review
    for name in ["CLAUDE.md", ".claudeignore", ".claude/settings.json"]:
        assert (root / name).is_file() == ("claude" in selected), name
    for name in [
        ".cursorignore",
        ".cursorindexingignore",
        ".cursor/rules/workspace-context.mdc",
    ]:
        assert (root / name).is_file() == ("cursor" in selected), name
    if "claude" in selected:
        assert (root / "CLAUDE.md").read_text() == (root / "AGENTS.md").read_text()


@pytest.mark.integration
def test_claude_hook_resumes_from_brief_and_preserves_custom_settings(tmp_path, monkeypatch):
    root = apply(tmp_path, ["claude", "codex"])
    settings = root / ".claude/settings.json"
    previous = json.loads(settings.read_text())
    previous.pop("hooks")
    settings.write_text(json.dumps(previous))
    record = root / ".orcan/agent-context.json"
    state = json.loads(record.read_text())
    state[".claude/settings.json"] = hashlib.sha256(settings.read_bytes()).hexdigest()
    record.write_text(json.dumps(state))
    apply(tmp_path, ["claude", "codex"])
    command = json.loads(settings.read_text())["hooks"]["SessionStart"][0]["hooks"][0]["command"]
    hook = ROOT / "docker/rootfs/usr/local/bin" / Path(command).name
    monkeypatch.setenv("ORCAN_WORKSPACE_ROOT", str(root))

    def resume():
        return subprocess.run(
            [sys.executable, str(hook)], input='{"hook_event_name":"SessionStart","source":"resume"}',
            text=True, capture_output=True, check=True,
        ).stdout

    assert not resume()
    brief = root / ".orcan/session-brief.md"
    brief.write_text("Goal: verify the current handoff.")
    assert brief.read_text() in json.loads(resume())["hookSpecificOutput"]["additionalContext"]
    brief.write_text("x" * 8001)
    assert "exceeds its budget" in json.loads(resume())["hookSpecificOutput"]["additionalContext"]
    settings.write_text('{"custom":true}')
    apply(tmp_path, ["claude", "codex"])
    assert settings.read_text() == '{"custom":true}'


@pytest.mark.integration
def test_prompt_hook_uses_only_the_identified_project(tmp_path, monkeypatch):
    root = apply(tmp_path, ["claude"])
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    manifest = root / ".manifest.json"
    values = json.loads(manifest.read_text())
    values["projects"] = [{"path": str(first)}, {"path": str(second)}]
    manifest.write_text(json.dumps(values))
    monkeypatch.setenv("ORCAN_WORKSPACE_ROOT", str(root))
    for project in (first, second):
        subprocess.run(["git", "init", "-q", str(project)], check=True)
    memory.remember(memory.project_store(first), "pty", "PTY setup", "Use an isolated terminal for PTY tests.", [], ["README.md"])
    settings = json.loads((root / ".claude/settings.json").read_text())
    command = settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"]
    hook = ROOT / "docker/rootfs/usr/local/bin" / Path(command).name

    def submit(cwd, prompt):
        return subprocess.run(
            [sys.executable, str(hook)],
            input=json.dumps({"hook_event_name": "UserPromptSubmit", "cwd": str(cwd), "prompt": prompt}),
            text=True, capture_output=True, check=True,
        ).stdout

    assert not submit(root, "Run PTY tests")
    assert not submit(second, "Run PTY tests")
    assert not (memory.project_store(second) / ".orcan").exists()
    assert not submit(first, "checksum")
    result = submit(first, "Run PTY tests")
    assert "README.md" in result and "isolated terminal" in result
    assert "Run PTY tests" not in result
    values["projects"].pop()
    manifest.write_text(json.dumps(values))
    assert "isolated terminal" in submit(root, "Run PTY tests")


def test_switch_removes_owned_defaults_but_preserves_custom_rules(tmp_path):
    root = apply(tmp_path, ["cursor", "claude"])
    custom = root / ".cursor/rules/custom.mdc"
    custom.write_text("User rules")
    (root / ".claudeignore").write_text("custom exclusions")
    apply(tmp_path, ["codex"])
    assert not (root / "CLAUDE.md").exists()
    assert not (root / ".cursorignore").exists()
    assert not (root / ".claude/settings.json").exists()
    assert custom.read_text() == "User rules"
    assert (root / ".claudeignore").read_text() == "custom exclusions"
    apply(tmp_path, ["claude"])
    assert (root / "CLAUDE.md").exists()
    assert (root / ".claudeignore").read_text() == "custom exclusions"
    assert not (root / ".cursorignore").exists()


def test_reconcile_shares_templates_only_within_one_pass(tmp_path, monkeypatch):
    parent = tmp_path / "workspaces"
    one, two = parent / "one", parent / "two"
    cfg = {"workspaces": [{"name": p.name, "root": str(p)} for p in (one, two)]}
    source = tmp_path / "templates/claude/settings.json"
    source.parent.mkdir(parents=True)
    source.write_text('{"revision":1}')
    read = Path.read_bytes
    reads = []

    def counted(path):
        if path == source:
            reads.append(path)
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", counted)

    def sync():
        reads.clear()
        apply_workspaces(cfg, tmp_path / "templates/workspace", parent, agents={"claude"})
        assert reads == [source]

    sync()
    stable = two / "AGENTS.md"
    stamp = stable.stat().st_mtime_ns
    (one / "AGENTS.md").write_text("drift")
    (one / ".manifest.json").unlink()
    (two / "CLAUDE.md").write_text("custom")
    (two / ".claude/settings.json").write_text('{"custom":true}')
    source.write_text('{"revision":2}')
    sync()
    assert "Generated by orcan" in (one / "AGENTS.md").read_text()
    assert (one / ".manifest.json").is_file()
    assert (one / ".claude/settings.json").read_text() == source.read_text()
    assert (two / ".claude/settings.json").read_text() == '{"custom":true}'
    assert (two / "CLAUDE.md").read_text() == "custom"
    assert stable.stat().st_mtime_ns == stamp


def test_custom_claude_and_symlink_are_preserved(tmp_path):
    root = apply(tmp_path, ["claude"])
    (root / "CLAUDE.md").write_text("Custom instructions")
    apply(tmp_path, ["codex"])
    assert (root / "CLAUDE.md").read_text() == "Custom instructions"
    (root / "CLAUDE.md").unlink()
    external = tmp_path / "external"
    external.write_text("External instructions")
    (root / "CLAUDE.md").symlink_to(external)
    apply(tmp_path, ["claude"])
    assert external.read_text() == "External instructions"


def test_existing_legacy_defaults_can_be_cleaned_without_journal(tmp_path):
    root = apply(tmp_path, ["claude", "cursor"])
    (root / ".orcan/agent-context.json").unlink()
    apply(tmp_path, ["codex"])
    assert not (root / ".claudeignore").exists()
    assert not (root / ".cursorignore").exists()


def test_manifest_is_authoritative_and_accepts_baked_numeric_flags(
    tmp_path, monkeypatch
):
    manifest = tmp_path / "agents.json"
    manifest.write_text(
        json.dumps(
            {"agents": {"cursor": 0, "claude": False, "codex": 1, "gemini": True}}
        )
    )
    monkeypatch.setenv("ORCAN_AGENTS_FILE", str(manifest))
    monkeypatch.setattr(
        agent_context.shutil, "which", lambda _: "/installed/any-client"
    )
    assert agent_context.enabled_agents() == {"codex", "gemini"}
    manifest.write_text("invalid")
    assert agent_context.enabled_agents() == set()


def test_status_does_not_request_disabled_agent_files(tmp_path, monkeypatch):
    manifest = tmp_path / "agents.json"
    manifest.write_text('{"agents":{"codex":true}}')
    monkeypatch.setenv("ORCAN_AGENTS_FILE", str(manifest))
    root = apply(tmp_path, ["codex"])
    assert not project_needs_init(root)
    text = format_status(
        {"name": "demo", "root": str(root), "tmux_session": "demo", "projects": []}
    )
    assert "CLAUDE.md" not in text and ".cursorignore" not in text


def test_disabled_executor_guidance_stays_short_and_does_not_dump_instructions(
    tmp_path,
):
    from orcan.reconcile import executor_guidance

    disabled = executor_guidance(False)
    assert len(disabled.encode()) < 300
    assert "submit --repo" not in disabled
