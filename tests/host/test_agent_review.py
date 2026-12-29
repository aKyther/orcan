"""Verify review budgets and delivery without invoking a paid client."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.integration


@pytest.fixture
def checkout(tmp_path):
    repo = tmp_path / "project"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    env = os.environ | {
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.org",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.org",
    }

    def commit(contents):
        (repo / "app.txt").write_text(contents)
        subprocess.run(["git", "add", "app.txt"], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-qm", "Fixture revision"], cwd=repo, env=env, check=True)

    (repo / "unchanged.txt").write_text("unchanged\n")
    subprocess.run(["git", "add", "unchanged.txt"], cwd=repo, check=True)
    commit("base\n")
    subprocess.run(["git", "branch", "review-base"], cwd=repo, check=True)
    commit("first change\n")
    return repo, commit


@pytest.fixture
def executable_bin():
    # Keep executable fixtures on the same filesystem as the checked-out CLI.
    with tempfile.TemporaryDirectory(prefix=".orcan-test.review-", dir=ROOT) as directory:
        yield Path(directory)


@pytest.fixture
def invoke(tmp_path, checkout, executable_bin):
    repo, _ = checkout
    config = tmp_path / "orcan.config.json"
    config.write_text(json.dumps({"workspaces": [], "review": {"max_rounds": 2, "max_questions": 2}}))
    calls = tmp_path / "calls.jsonl"
    fake_bin = executable_bin
    for client in ("claude", "codex"):
        executable = fake_bin / client
        executable.write_text(
            f"#!{sys.executable}\n"
            "import json, os, subprocess, sys\n"
            "from pathlib import Path\n"
            "from time import sleep\n"
            "if '--version' in sys.argv:\n"
            "    print(os.environ.get('FAKE_VERSION', 'fixture unsupported'))\n"
            "    sys.exit(0)\n"
            "with Path(os.environ['FAKE_CALLS']).open('a') as log:\n"
            "    print(json.dumps([Path(sys.argv[0]).name, sys.argv[1:], sys.stdin.read()]), file=log)\n"
            "if 'FAKE_RELEASE' in os.environ:\n"
            "    while not Path(os.environ['FAKE_RELEASE']).exists():\n"
            "        sleep(0.02)\n"
            "if 'FAKE_ERROR' in os.environ:\n"
            "    print(os.environ['FAKE_ERROR'], file=sys.stderr)\n"
            "    sys.exit(1)\n"
            "if 'FAKE_RENAME' in os.environ:\n"
            "    subprocess.run(['tmux', 'rename-window', '-t', *json.loads(os.environ['FAKE_RENAME'])], check=True)\n"
            "if 'FAKE_GIT_CONFIG_REPO' in os.environ:\n"
            "    subprocess.run(['git', '-C', os.environ['FAKE_GIT_CONFIG_REPO'], 'config', 'diff.noprefix', 'false'], check=True)\n"
            "answer = os.environ.get('FAKE_VERDICT', 'CHANGES_REQUESTED') + '\\napp.txt:1 Check edge case\\n'\n"
            "if 'FAKE_MEMORY' in os.environ:\n"
            "    answer += 'ORCAN_MEMORY ' + os.environ['FAKE_MEMORY'] + '\\n'\n"
            "if '--output-format' in sys.argv and 'FAKE_USAGE' in os.environ:\n"
            "    print(json.dumps({'type':'result','subtype':'success','is_error':False,'result':answer,'usage':json.loads(os.environ['FAKE_USAGE'])}))\n"
            "    sys.exit(0)\n"
            "if '--output-last-message' in sys.argv:\n"
            "    Path(sys.argv[sys.argv.index('--output-last-message') + 1]).write_text(answer)\n"
            "    if '--json' in sys.argv and 'FAKE_USAGE' in os.environ:\n"
            "        print(json.dumps({'type': []}))\n"
            "        print(json.dumps({'type':'turn.completed','usage':json.loads(os.environ['FAKE_USAGE'])}))\n"
            "    else:\n"
            "        print('Codex progress output is not the final verdict')\n"
            "else:\n"
            "    print(answer, end='')\n"
        )
        executable.chmod(0o700)
        # Fail before invoking Orcan if this mount cannot run the test double.
        subprocess.run(
            [str(executable)], input=b"", stdout=subprocess.DEVNULL,
            env=os.environ | {"FAKE_CALLS": str(calls)}, check=True,
        )
    calls.unlink()

    def call(*args, background=False, runtime_state=None, **overrides):
        env = os.environ | {
            "ORCAN_HOME": str(tmp_path),
            "ORCAN_CONFIG_FILE": str(config),
            "PATH": str(fake_bin) + os.pathsep + os.environ["PATH"],
            "FAKE_CALLS": str(calls),
            "CONFIG": "",
        } | overrides
        if background:
            return subprocess.Popen(
                [sys.executable, str(ROOT / "scripts/repository/review-run.py"), "--config", str(config), *args],
                cwd=repo, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        command = [str(ROOT / "bin/orcan"), "settings", "review"]
        if runtime_state is not None:
            command = [
                sys.executable, "-c",
                (
                    "import sys; from pathlib import Path; sys.path.insert(0, sys.argv.pop(1)); "
                    "from orcan.review import main; "
                    "main(runtime_config=Path(sys.argv.pop(1)), state_dir=Path(sys.argv.pop(1)))"
                ),
                str(ROOT / "docker/rootfs/usr/local/lib"), str(config), str(runtime_state),
            ]
        return subprocess.run(
            [*command, *args],
            cwd=repo, env=env, capture_output=True, text=True, timeout=10, check=False,
        )

    return call, calls


def test_review_config_override_uses_the_selected_model(tmp_path, invoke):
    call, calls = invoke
    override = tmp_path / "override.json"
    override.write_text(json.dumps({"workspaces": [], "review": {"codex_model": "alternate-sol"}}))
    result = call(
        "start", "--base", "review-base", "--client", "codex",
        CONFIG=str(override), FAKE_VERDICT="APPROVE",
    )
    assert result.returncode == 0, result.stderr
    client, args, _ = json.loads(calls.read_text().splitlines()[0])
    assert client == "codex"
    assert args[args.index("--model") + 1] == "alternate-sol"


def test_runtime_state_isolated_for_named_instances(tmp_path, invoke):
    call, _ = invoke
    cache = tmp_path / "shared-review-cache"
    start = ("start", "--base", "review-base", "--rounds", "2")
    for instance in ("", "alpha", "beta"):
        result = call(*start, runtime_state=cache, ORCAN_NAMED_INSTANCE=instance)
        assert result.returncode == 0, result.stderr
    result = call("close", runtime_state=cache, ORCAN_NAMED_INSTANCE="beta")
    assert result.returncode == 0, result.stderr
    for directory, status in (
        (cache, "changes_requested"),
        (cache / "instances/alpha", "changes_requested"),
        (cache / "instances/beta", "closed"),
    ):
        state, = directory.glob("*.json")
        assert json.loads(state.read_text())["status"] == status


@pytest.mark.parametrize(("options", "limit"), [((), 1), (("--rounds", "5"), 5)])
def test_managed_round_ceiling_is_not_the_start_default(tmp_path, invoke, options, limit):
    call, calls = invoke
    (tmp_path / "orcan.config.json").write_text('{"workspaces": []}')
    cache = tmp_path / "state"
    result = call("start", "--base", "review-base", *options, runtime_state=cache)
    assert result.returncode == 0, result.stderr
    state, = cache.glob("*.json")
    assert json.loads(state.read_text())["limit"] == limit
    assert len(calls.read_text().splitlines()) == 1


def test_cycle_keeps_model_and_requires_new_diff(invoke, checkout):
    call, calls = invoke
    _, commit = checkout
    excess = call("start", "--base", "review-base", "--rounds", "3")
    assert excess.returncode == 1
    assert not calls.exists()

    first = call("start", "--base", "review-base", "--rounds", "2",
                 "--client", "codex", "--model", "test-sol", "--notes", "Initial intent")
    assert first.returncode == 0, first.stderr
    duplicate = call("next")
    assert duplicate.returncode == 1
    assert "already been reviewed" in duplicate.stderr
    commit("second change\n")
    second = call("next", "--notes", "Fixed edge case")
    assert second.returncode == 0, second.stderr
    assert "Review round limit reached" in second.stdout
    assert call("next").returncode == 1

    initial, followup = map(json.loads, calls.read_text().splitlines())
    assert initial[0] == "codex"
    for client, args, _ in (initial, followup):
        assert client == "codex"
        assert args[args.index("--model") + 1] == "test-sol"
        assert "--ignore-user-config" in args
        assert "shell_tool" in args
    assert "Initial intent" in initial[2]
    assert "Fixed edge case" in followup[2]
    assert "Previous findings" in followup[2]
    assert "-first change" in followup[2]


def test_claude_defaults_and_failed_round_is_reserved(invoke):
    call, calls = invoke
    invalid = call("start", "--base", "review-base", FAKE_VERDICT="Unexpected output")
    assert invalid.returncode == 1
    assert call("start", "--base", "review-base").returncode == 1
    [(client, args, prompt)] = list(map(json.loads, calls.read_text().splitlines()))
    assert client == "claude"
    assert "Never add your own AI attribution" in prompt
    assert json.loads(args[args.index("--settings") + 1]) == {
        "attribution": {"commit": "", "pr": "", "sessionUrl": False}
    }
    assert args[args.index("--model") + 1] == "sonnet"
    assert args[args.index("--max-budget-usd") + 1] == "0.5"
    assert call("close").returncode == 0


def test_clarifications_pin_revision_and_share_a_separate_budget(invoke, checkout):
    call, calls = invoke
    _, commit = checkout
    rejected = call("start", "--base", "review-base", "--questions", "3")
    assert rejected.returncode == 1
    assert not calls.exists()

    start = call(
        "start", "--base", "review-base", "--questions", "2",
        "--model", "opus", "--notes", "Initial notes", FAKE_VERDICT="QUESTION\nWhy?",
    )
    assert start.returncode == 0, start.stderr
    assert "question replies 0/2" in start.stdout
    assert call("next").returncode == 1
    commit("another revision\n")
    first = call("answer", "--text", "First answer", FAKE_VERDICT="QUESTION\nWhat about the fallback?")
    assert first.returncode == 0, first.stderr
    second = call("answer", "--text", "Second answer", FAKE_VERDICT="APPROVE")
    assert second.returncode == 0, second.stderr
    assert "Review 1/1" in second.stdout
    assert "question replies 2/2" in second.stdout
    assert call("answer", "--text", "Extra answer").returncode == 1

    invocations = list(map(json.loads, calls.read_text().splitlines()))
    assert len(invocations) == 3
    for client, args, prompt in invocations:
        assert client == "claude"
        assert args[args.index("--model") + 1] == "opus"
        assert "+first change" in prompt
        assert "+another revision" not in prompt
        assert "Initial notes" in prompt
    assert "Why?" in invocations[-1][2]
    assert "First answer" in invocations[-1][2]
    assert "Second answer" in invocations[-1][2]
    assert "Clarifications are unavailable" in invocations[-1][2]


def test_reviewer_cannot_open_an_unapproved_question(invoke):
    call, calls = invoke
    start = call("start", "--base", "review-base", FAKE_VERDICT="QUESTION\nWhy?")
    assert start.returncode == 1
    assert "after the question limit" in start.stderr
    assert call("answer", "--text", "An answer").returncode == 1
    assert len(calls.read_text().splitlines()) == 1


def test_codex_launch_error_does_not_echo_client_diagnostics(invoke):
    call, _ = invoke
    result = call(
        "start", "--base", "review-base", "--client", "codex",
        FAKE_ERROR="unsupported model; private patch details",
    )
    assert result.returncode == 1
    assert "check whether the selected model is available" in result.stderr
    assert "private patch details" not in result.stderr


def test_full_revert_reviews_delta_from_previous_revision(invoke, checkout):
    call, calls = invoke
    _, commit = checkout
    assert call("start", "--base", "review-base", "--rounds", "2").returncode == 0
    commit("base\n")
    result = call("next", FAKE_VERDICT="APPROVE")
    assert result.returncode == 0, result.stderr
    _, _, prompt = json.loads(calls.read_text().splitlines()[-1])
    assert "-first change" in prompt
    assert "+base" in prompt


def test_default_patch_limit_accepts_more_than_96_kib(invoke, checkout):
    call, calls = invoke
    _, commit = checkout
    commit("base\n" + ("x" * 220 + "\n") * 520)
    result = call("start", "--base", "review-base", FAKE_VERDICT="APPROVE")
    assert result.returncode == 0, result.stderr
    _, _, prompt = json.loads(calls.read_text().splitlines()[0])
    assert len(prompt.encode()) > 96 * 1024


def test_configured_cap_applies_to_sent_patch_not_cumulative_diff(invoke, checkout, tmp_path):
    call, calls = invoke
    _, commit = checkout
    config = tmp_path / "orcan.config.json"
    config.write_text(json.dumps({"workspaces": [], "review": {"max_rounds": 2, "max_diff_kib": 16}}))
    first = "base\n" + ("a" * 100 + "\n") * 100
    second = first + ("b" * 100 + "\n") * 100
    commit(first)
    assert call("start", "--base", "review-base", "--rounds", "2").returncode == 0
    commit(second)
    assert call("next", FAKE_VERDICT="APPROVE").returncode == 0
    _, _, prompt = json.loads(calls.read_text().splitlines()[-1])
    assert "+bbbb" in prompt and "+aaaa" not in prompt
    refused = call("start", "--base", "review-base")
    assert refused.returncode == 1
    assert "Review patch exceeds 16 KiB" in refused.stderr
    assert len(calls.read_text().splitlines()) == 2


def test_client_holds_checkout_lock_if_supervisor_is_killed(invoke, tmp_path):
    call, calls = invoke
    release = tmp_path / "release"
    process = call("start", "--base", "review-base", background=True, FAKE_RELEASE=str(release))
    try:
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and not calls.exists():
            time.sleep(0.02)
        assert calls.exists(), "The client did not start"
        process.kill()
        process.wait(timeout=3)
        result = call("close")
        assert result.returncode == 1
        assert "already running" in result.stderr
        assert call("start", "--base", "review-base").returncode == 1
        assert len(calls.read_text().splitlines()) == 1
    finally:
        release.touch()
        if process.poll() is None:
            process.kill()
            process.wait(timeout=3)
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        if call("close").returncode == 0:
            break
        time.sleep(0.02)
    else:
        pytest.fail("The checkout lock remained held after the client exited")


@pytest.mark.skipif(not shutil.which("tmux") or not sys.platform.startswith("linux"), reason="requires tmux with Linux pane process detection")
def fake_review_receiver(tmp_path, executable_bin):
    receiver = tmp_path / "receiver.py"
    pane_bin = executable_bin / "pane"
    pane_bin.mkdir(exist_ok=True)
    pane_client = pane_bin / "codex"
    pane_client.symlink_to(Path(sys.executable).resolve())
    receiver.write_text(
        "import os, sys, tty\n"
        "from pathlib import Path\n"
        "tty.setraw(0)\n"
        "os.write(1, b'\\x1b[?2004h')\n"
        "Path(sys.argv[1]).touch()\n"
        "data = bytearray()\n"
        "while not data.endswith(b'\\x1b[201~\\r'):\n"
        "    data.extend(os.read(0, 4096))\n"
        "Path(sys.argv[2]).write_bytes(data)\n"
    )
    return pane_client, receiver


def test_tmux_submits_reply_with_enter(tmp_path, invoke, executable_bin):
    call, calls = invoke
    socket = tmp_path / "tmux.sock"
    tmux = shutil.which("tmux")
    endpoint = [tmux, "-S", str(socket)]
    wrapper = executable_bin / "tmux"
    wrapper.write_text(
        f"#!{sys.executable}\n"
        "import os, subprocess, sys\n"
        f"tmux = {tmux!r}\n"
        "race = os.environ.get('FAKE_TMUX_BEFORE_PASTE')\n"
        "if race and sys.argv[1] == 'set-option' and any(a.startswith('paste-buffer ') for a in sys.argv):\n"
        "    if race == 'rename':\n"
        "        subprocess.run([tmux, 'rename-window', '-t', 'review:coder', 'renamed-in-race'], check=True)\n"
        "    elif race == 'mode':\n"
        "        subprocess.run([tmux, 'copy-mode', '-t', 'review:coder'], check=True)\n"
        "os.execv(tmux, [tmux, *sys.argv[1:]])\n"
    )
    wrapper.chmod(0o700)
    output = tmp_path / "received"
    ready = tmp_path / "receiver-ready"
    pane_client, receiver = fake_review_receiver(tmp_path, executable_bin)
    subprocess.run([*endpoint, "-f", "/dev/null", "new-session", "-d", "-s", "review", "-n", "reviewer"], check=True)
    try:
        subprocess.run([
            *endpoint, "new-window", "-t", "review:1", "-n", "coder",
            str(pane_client), str(receiver), str(ready), str(output),
        ], check=True)
        pane = subprocess.check_output(
            [*endpoint, "display-message", "-p", "-t", "review:reviewer", "#{pane_id}"],
            text=True,
        ).strip()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and not ready.exists():
            time.sleep(0.02)
        assert ready.exists()
        env = {"TMUX": f"{socket},0,0", "TMUX_PANE": pane}
        missing_name = call("start", "--base", "review-base", "--reply-to", "tab-1", **env)
        assert missing_name.returncode == 1
        assert "Window #1 is currently named 'coder'; use its exact name" in missing_name.stderr
        assert not calls.exists(), "A missing exact name must be rejected before the client launches"
        assert not output.exists()
        subprocess.run([*endpoint, "new-window", "-t", "review:2", "-n", "shell-only", "bash"], check=True)
        refusal = call("message", "--to", "shell-only", "--text", "echo unsafe", **env)
        assert refusal.returncode == 1
        assert "must have Claude or Codex in the foreground" in refusal.stderr
        blocked_review = call("start", "--base", "review-base", "--reply-to", "shell-only", **env)
        assert blocked_review.returncode == 1
        assert "must have Claude or Codex in the foreground" in blocked_review.stderr
        assert not calls.exists(), "A shell destination must be rejected before the client launches"
        subprocess.run([*endpoint, "copy-mode", "-t", "review:coder"], check=True)
        copy_mode = call("start", "--base", "review-base", "--reply-to", "coder", **env)
        assert copy_mode.returncode == 1
        assert "leave it before sending" in copy_mode.stderr
        assert not calls.exists(), "Copy-mode must be rejected before the client launches"
        subprocess.run([*endpoint, "send-keys", "-t", "review:coder", "-X", "cancel"], check=True)
        result = call(
            "start", "--base", "review-base", "--reply-to", "coder",
            FAKE_VERDICT="APPROVE", FAKE_RENAME=json.dumps(["review:coder", "renamed"]), **env,
        )
        assert result.returncode == 1
        assert "Expected exactly one pane" in result.stderr
        assert "APPROVE\napp.txt:1 Check edge case" in result.stdout
        assert not output.exists()
        subprocess.run([*endpoint, "rename-window", "-t", "review:renamed", "coder"], check=True)
        rename_race = call(
            "message", "--to", "coder", "--text", "Do not deliver after a rename",
            FAKE_TMUX_BEFORE_PASTE="rename", **env,
        )
        assert rename_race.returncode == 1
        assert "stopped accepting review messages" in rename_race.stderr
        assert not output.exists()
        subprocess.run([*endpoint, "rename-window", "-t", "review:renamed-in-race", "coder"], check=True)
        mode_race = call(
            "message", "--to", "coder", "--text", "Do not deliver in copy-mode",
            FAKE_TMUX_BEFORE_PASTE="mode", **env,
        )
        assert mode_race.returncode == 1
        assert "stopped accepting review messages" in mode_race.stderr
        assert not output.exists()
        subprocess.run([*endpoint, "send-keys", "-t", "review:coder", "-X", "cancel"], check=True)
        delivery = call("message", "--to", "coder", "--text", result.stdout.rstrip(), **env)
        assert delivery.returncode == 0, delivery.stderr
        assert len(calls.read_text().splitlines()) == 1
        deadline = time.monotonic() + 3
        expected = b"APPROVE\napp.txt:1 Check edge case\x1b[201~\r"
        while time.monotonic() < deadline:
            if output.exists() and expected in output.read_bytes():
                break
            time.sleep(0.05)
        else:
            pytest.fail("The destination did not receive and submit the review")

        ready.unlink()
        output.unlink()
        subprocess.run([
            *endpoint, "new-window", "-t", "review:3", "-n", "memory-recipient",
            str(pane_client), str(receiver), str(ready), str(output),
        ], check=True)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and not ready.exists():
            time.sleep(0.02)
        assert ready.exists()
        result = call(
            "start", "--base", "review-base", "--reply-to", "memory-recipient", FAKE_VERDICT="APPROVE",
            FAKE_MEMORY=json.dumps([{
                "id": "test-evidence", "title": "Evidence", "text": "Useful project detail.", "source": "app.txt", "line": 1,
            }]),
            **env,
        )
        assert result.returncode == 0, result.stderr
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if output.exists():
                received = output.read_bytes()
                if received.endswith(b"\x1b[201~\r"):
                    break
            time.sleep(0.02)
        else:
            pytest.fail("The destination did not receive and submit the review memory hint")
        assert b"use memory list in the checkout that ran the review" in received
        assert b"Useful project detail" not in received
    finally:
        subprocess.run([*endpoint, "kill-server"], check=False)


@pytest.mark.parametrize("runtime", [False, True])
def test_review_memory_requires_exact_approval_and_recalls_saved_note(tmp_path, invoke, runtime):
    call, calls = invoke
    state = {"runtime_state": tmp_path / "runtime"} if runtime else {}
    start = ("start", "--base", "review-base", "--client", "codex")
    candidate = {
        "id": "routing-contract", "title": "Routing contract",
        "text": "Outbound routing uses the configured default.", "source": "app.txt", "line": 1,
    }
    result = call(
        *start, "--rounds", "2", FAKE_MEMORY=json.dumps([candidate]), **state,
    )
    assert result.returncode == 0, result.stderr
    assert "ORCAN_MEMORY" not in result.stdout
    assert json.loads(call("memory", "list", **state).stdout) == []
    assert call("close", **state).returncode == 0

    result = call("memory", "list", **state)
    assert result.returncode == 0, result.stderr
    note, = json.loads(result.stdout)
    assert note["sources"] == [f"{note['revision']}:\"app.txt\":1"]
    assert call("memory", "save", "bad-token", **state).returncode == 1
    assert len(calls.read_text().splitlines()) == 1

    result = call(*start, "--recall", "routing", FAKE_VERDICT="APPROVE", FAKE_MEMORY=json.dumps([candidate]), **state)
    assert result.returncode == 0, result.stderr
    assert candidate["text"] not in json.loads(calls.read_text().splitlines()[-1])[2]
    result = call("memory", "save", note["token"], **state)
    assert result.returncode == 0, result.stderr
    saved_hash = json.loads(result.stdout)["sha256"]
    assert call("memory", "save", note["token"], **state).returncode == 1
    assert len(calls.read_text().splitlines()) == 2

    updated = candidate | {"text": "Outbound routing uses the active profile."}
    result = call(*start, "--recall", "routing", FAKE_VERDICT="APPROVE", FAKE_MEMORY=json.dumps([updated]), **state)
    assert result.returncode == 0, result.stderr
    assert candidate["text"] in json.loads(calls.read_text().splitlines()[-1])[2]
    assert call("memory", "save", note["token"], **state).returncode == 1
    updated_note, = json.loads(call("memory", "list", **state).stdout)
    assert call("memory", "save", updated_note["token"], "--expected-sha256", "stale", **state).returncode == 1

    directory = tmp_path / ("runtime" if runtime else ".review-runs")
    state_path, = directory.glob("*.json")
    original = state_path.read_text()
    modified = json.loads(original)
    modified["memory_proposals"][0]["text"] = "Unapproved change."
    state_path.write_text(json.dumps(modified))
    assert call("memory", "save", updated_note["token"], "--expected-sha256", saved_hash, **state).returncode == 1
    state_path.write_text(original)
    result = call("memory", "save", updated_note["token"], "--expected-sha256", saved_hash, **state)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["sha256"] != saved_hash
    assert len(calls.read_text().splitlines()) == 3


@pytest.mark.parametrize("trailer", [
    "not-json",
    '[\n  {"id":"multiline","text":"UNPUBLISHED NOTE BODY"}\n]',
    "[" * 1100 + "]" * 1100,
    json.dumps([{"id": "note", "title": "Note", "text": "Review fact", "source": "../app.txt"}]),
    json.dumps([{"id": "note", "title": "Note", "text": "Review fact", "source": "missing.txt"}]),
    json.dumps([{"id": "note", "title": "Note", "text": "Review fact", "source": "unchanged.txt", "line": 1}]),
    json.dumps([{"id": "note", "title": "Note", "text": "Review fact", "source": "app.txt", "line": 99}]),
    json.dumps([{"id": "note", "title": "Note", "text": "\ud800", "source": "app.txt"}]),
])
def test_invalid_memory_proposal_preserves_verdict(invoke, trailer):
    call, _ = invoke
    result = call("start", "--base", "review-base", FAKE_VERDICT="APPROVE", FAKE_MEMORY=trailer)
    assert result.returncode == 0, result.stderr
    assert "APPROVE\napp.txt:1" in result.stdout
    assert "ORCAN_MEMORY" not in result.stdout
    assert "UNPUBLISHED NOTE BODY" not in result.stdout
    assert trailer not in result.stdout
    assert json.loads(call("memory", "list").stdout) == []


def test_memory_trailer_does_not_count_toward_question_length(invoke):
    call, calls = invoke
    trailer = "broken" * 1500
    result = call(
        "start", "--base", "review-base", "--questions", "1",
        FAKE_VERDICT="QUESTION", FAKE_MEMORY=trailer,
    )
    assert result.returncode == 0, result.stderr
    assert "QUESTION\napp.txt:1 Check edge case" in result.stdout
    assert "ORCAN_MEMORY" not in result.stdout
    result = call("answer", "--text", "An answer", FAKE_VERDICT="APPROVE")
    assert result.returncode == 0, result.stderr
    prompt = json.loads(calls.read_text().splitlines()[-1])[2]
    assert "Reviewer question:\napp.txt:1 Check edge case" in prompt
    assert trailer not in prompt


def test_rename_proposal_requires_line_in_submitted_patch(checkout, invoke):
    repo, _ = checkout
    call, _ = invoke
    subprocess.run(["git", "mv", "app.txt", "renamed file.txt"], cwd=repo, check=True)
    subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "Rename"],
        cwd=repo, check=True,
    )
    proposal = {"id": "renamed", "title": "File moved", "text": "The app file moved."}
    result = call(
        "start", "--base", "HEAD^", FAKE_VERDICT="APPROVE", FAKE_MEMORY=json.dumps([
            proposal | {"source": "renamed file.txt", "line": 1},
            proposal | {"source": "renamed file.txt"},
        ]),
    )
    assert result.returncode == 0, result.stderr
    note, = json.loads(call("memory", "list").stdout)
    assert note["sources"] == [f"{note['revision']}:\"renamed file.txt\""]



def test_memory_evidence_preserves_path_when_git_config_changes(checkout, invoke):
    repo, _ = checkout
    call, calls = invoke
    subprocess.run(["git", "config", "diff.noprefix", "true"], cwd=repo, check=True)
    subprocess.run(["git", "config", "color.diff", "always"], cwd=repo, check=True)
    (repo / "nested").mkdir()
    (repo / "nested" / "app.txt").write_text("New behavior.\n")
    subprocess.run(["git", "add", "nested/app.txt"], cwd=repo, check=True)
    subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "Add nested file"],
        cwd=repo, check=True,
    )
    proposal = {"id": "behavior", "title": "New behavior", "text": "The nested file defines new behavior."}
    result = call(
        "start", "--base", "HEAD^", FAKE_VERDICT="APPROVE", FAKE_GIT_CONFIG_REPO=str(repo),
        FAKE_MEMORY=json.dumps([
            proposal | {"source": "app.txt", "line": 1},
            proposal | {"source": "nested/app.txt", "line": 1},
        ]),
    )
    assert result.returncode == 0, result.stderr
    prompt = json.loads(calls.read_text().splitlines()[-1])[2]
    assert "diff --git a/nested/app.txt b/nested/app.txt" in prompt
    note, = json.loads(call("memory", "list").stdout)
    assert note["sources"] == [f"{note['revision']}:\"nested/app.txt\":1"]


def test_memory_evidence_distinguishes_colon_in_path_from_line(checkout, invoke):
    repo, commit = checkout
    call, _ = invoke
    (repo / "app.txt:1").write_text("Separate file.\n")
    (repo / " app.txt").write_text("Leading space.\n")
    subprocess.run(["git", "add", "app.txt:1", " app.txt"], cwd=repo, check=True)
    commit("Change regular file.\n")
    proposal = {"title": "Project detail", "text": "A useful detail."}
    result = call(
        "start", "--base", "HEAD^", FAKE_VERDICT="APPROVE", FAKE_MEMORY=json.dumps([
            proposal | {"id": "literal", "source": "app.txt:1"},
            proposal | {"id": "line", "source": "app.txt", "line": 1},
            proposal | {"id": "space", "source": " app.txt", "line": 1},
        ]),
    )
    assert result.returncode == 0, result.stderr
    notes = json.loads(call("memory", "list").stdout)
    assert {note["id"]: note["sources"] for note in notes} == {
        "literal": [f"{notes[0]['revision']}:\"app.txt:1\""],
        "line": [f"{notes[0]['revision']}:\"app.txt\":1"],
        "space": [f"{notes[0]['revision']}:\" app.txt\":1"],
    }


def test_memory_evidence_io_failure_preserves_review(checkout, tmp_path, monkeypatch, capsys):
    from argparse import Namespace

    monkeypatch.syspath_prepend(str(ROOT / "docker/rootfs/usr/local/lib"))
    from orcan import review

    repo, _ = checkout
    state_path = tmp_path / "round.json"
    args = Namespace(
        action="start", base="review-base", revision="HEAD", notes="", reply_to=None,
        rounds=1, questions=0, client=None, model=None, recall=None,
    )
    monkeypatch.setattr(review.shutil, "which", lambda _: "/unused")
    monkeypatch.setattr(review, "run_client", lambda *args, **kwargs: "APPROVE\nFindings")

    def unavailable(*args):
        raise OSError("Git validation unavailable")

    monkeypatch.setattr(review.review_memory, "extract", unavailable)
    review.run_round(args, review.resolve_review({}), repo, state_path, None)

    state = json.loads(state_path.read_text())
    output = capsys.readouterr()
    assert "APPROVE\nFindings" in output.out
    assert "could not be verified and were skipped" in output.err
    assert state["status"] == "approved"
    assert state["memory_proposals"] == []


def test_memory_evidence_token_distinguishes_literal_line_suffix(checkout, invoke):
    repo, commit = checkout
    call, _ = invoke
    (repo / "app.txt (line 1)").write_text("Separate file.\n")
    subprocess.run(["git", "add", "app.txt (line 1)"], cwd=repo, check=True)
    commit("Change regular file.\n")
    proposal = {"id": "detail", "title": "Project detail", "text": "A useful detail."}
    notes = []
    for evidence in ({"source": "app.txt", "line": 1}, {"source": "app.txt (line 1)"}):
        result = call(
            "start", "--base", "HEAD^", FAKE_VERDICT="APPROVE",
            FAKE_MEMORY=json.dumps([proposal | evidence]),
        )
        assert result.returncode == 0, result.stderr
        note, = json.loads(call("memory", "list").stdout)
        notes.append(note)
    assert notes[0]["sources"] != notes[1]["sources"]
    assert notes[0]["token"] != notes[1]["token"]
    assert call("memory", "save", notes[0]["token"]).returncode == 1


def test_tracked_review_cross_session_stable_reply_and_ambiguous_retry(tmp_path, invoke, executable_bin, monkeypatch):
    from types import SimpleNamespace
    from orcan import diagnostics, interactive_usage
    from orcan.review_routes import Server

    call, model_calls = invoke
    socket = tmp_path / "route.sock"
    real_tmux = shutil.which("tmux")
    endpoint = [real_tmux, "-S", str(socket)]
    receiver, script = fake_review_receiver(tmp_path, executable_bin)

    def tmux(*args):
        return subprocess.check_output([*endpoint, *args], text=True, timeout=5).strip()

    def wait(path):
        deadline = time.monotonic() + 4
        while not path.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert path.exists()

    def agent(session, name):
        ready, output = tmp_path / f"{session}.ready", tmp_path / f"{session}.input"
        pane = tmux(
            "-f", "/dev/null", "new-session", "-dP", "-F", "#{pane_id}",
            "-s", session, "-n", name, str(receiver), str(script), str(ready), str(output),
        )
        wait(ready)
        return pane, output

    home = tmp_path / "home"
    home.mkdir()
    author, inbox = agent("workspace-a", "coder")
    try:
        # Keep the review process in the responder's pane after receiving the
        # first command, using an explicit shell barrier rather than timing.
        responder_script = script.read_text().replace(
            "Path(sys.argv[2]).write_bytes(data)",
            "Path(sys.argv[2]).write_bytes(data)\nwhile True: os.read(0, 4096)",
        )
        script.write_text(responder_script)
        reviewer, request_inbox = agent("workspace-b", "reviewer")
        wrong, wrong_inbox = agent("workspace-c", "reviewer")
        identity = tmux("display-message", "-p", "#{pid}")

        def invoke_from(pane, *args, **overrides):
            return call(*args, HOME=str(home), ORCAN_DATA=str(home / "data"),
                        TMUX=f"{socket},{identity},0", TMUX_PANE=pane, ORCAN_DIAGNOSTICS_ENABLED="1",
                        ORCAN_DIAGNOSTICS_STATE=str(home / "metrics"), **overrides)

        def pane_facts(pane):
            with monkeypatch.context() as environment:
                environment.setenv("TMUX", f"{socket},{identity},0")
                environment.setenv("TMUX_PANE", pane)
                server = Server()
                return server.telemetry_identity(server.sender)

        initial = pane_facts(author)
        other_window = pane_facts(wrong)
        assert other_window["window_id"] != pane_facts(reviewer)["window_id"]
        assert other_window["server_id"] == initial["server_id"]

        result = invoke_from(author, "request", "--session", "workspace-b", "--to", "reviewer",
                             "--base", "review-base", "--text", "Inspect startup flags — ż.")
        assert result.returncode == 0, result.stderr
        record = json.loads(result.stdout)
        request_id = record["id"]
        assert record["request_delivery"] == "submitted"
        assert "result_delivery" not in record
        wait(request_inbox)
        assert f"orcan-review reply {request_id}".encode() in request_inbox.read_bytes()
        assert request_inbox.read_bytes().endswith(b"\x1b[201~\r")
        assert not wrong_inbox.exists() and not model_calls.exists()
        assert invoke_from(wrong, "reply", request_id, "--text", "Wrong").returncode == 1

        wrong_revision = invoke_from(reviewer, "reply", request_id, "--revision", "0" * 40, "--text", "Wrong")
        assert wrong_revision.returncode == 1 and "does not match" in wrong_revision.stderr
        unknown = invoke_from(reviewer, "reply", "f" * 32, "--text", "Unknown")
        assert unknown.returncode == 1 and "Unknown tracked review request" in unknown.stderr
        tmux("rename-window", "-t", "workspace-a:coder", "return renamed")
        tmux("move-window", "-s", "workspace-a:return renamed", "-t", "workspace-a:5")
        renamed = pane_facts(author)
        assert renamed["window_id"] == initial["window_id"]
        assert renamed["tab_id"] == initial["tab_id"]
        assert (renamed["window_label"], renamed["window_index"]) == ("return renamed", 5)
        split_ready = tmp_path / "split.ready"
        split_input = tmp_path / "split.input"
        split = tmux("split-window", "-dP", "-F", "#{pane_id}", "-t", author,
                     str(receiver), str(script), str(split_ready), str(split_input))
        wait(split_ready)
        sibling = pane_facts(split)
        assert sibling["window_id"] == initial["window_id"]
        assert sibling["tab_id"] != initial["tab_id"]
        resumed = tmux("new-window", "-dP", "-F", "#{pane_id}", "-t", "workspace-a:9", "-n", "resumed", "sleep 30")
        resumed_facts = pane_facts(resumed)
        assert resumed_facts["window_id"] != initial["window_id"]
        tmux("join-pane", "-d", "-s", split, "-t", resumed)
        moved = pane_facts(split)
        assert moved["tab_id"] == sibling["tab_id"]
        assert moved["window_id"] == resumed_facts["window_id"]
        tmux("join-pane", "-d", "-s", split, "-t", author)
        native = "00000000-0000-4000-8000-000000000001"
        separate_native = "00000000-0000-4000-8000-000000000002"
        with diagnostics.connect(home / "metrics") as db:
            for launch_id, facts, conversation, count in (
                ("initial", initial, native, 15),
                ("split", sibling, separate_native, 6),
                ("resumed", resumed_facts, native, 12),
            ):
                launch = SimpleNamespace(id=launch_id, agent="claude", started_ns=100)
                db.execute(
                    "INSERT INTO usage_launches (id, captured, agent, workspace, tab_id, "
                    "server_id, window_id, window_label, window_index) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (launch_id, 100, "claude", "workspace-a", facts["tab_id"], facts["server_id"],
                     facts["window_id"], facts["window_label"], facts["window_index"]),
                )
                observation = interactive_usage.Counter(conversation, "claude-fixture", "new_input", 101, 105, count)
                interactive_usage.store_observations(db, launch, [(conversation, observation)], 105)
            windows = interactive_usage.usage_window(db, 100, 110, group_by="window")["groups"]
            panes = interactive_usage.usage_window(db, 100, 110, group_by="pane")["groups"]
            sessions = interactive_usage.usage_window(db, 100, 110, group_by="session")["groups"]
            assert {row["window_id"]: row["tokens"] for row in windows} == {initial["window_id"]: 21, resumed_facts["window_id"]: 12}
            assert sorted(row["tokens"] for row in panes) == [6, 12, 15]
            assert sorted(row["tokens"] for row in sessions) == [6, 27]
            one_window = interactive_usage.usage_window(db, 100, 110, window_id=initial["window_id"])
            assert {row["pane_id"] for row in one_window["observations"]} == {initial["tab_id"], sibling["tab_id"]}

        wrapper = executable_bin / "tmux"
        wrapper.write_text(
            f"#!{sys.executable}\n"
            "import os, sys\n"
            f"real = {real_tmux!r}\n"
            "if os.environ.get('STOP_BEFORE_ENTER') and any(arg.startswith('send-keys ') for arg in sys.argv):\n"
            "    sys.exit(1)\n"
            "os.execv(real, [real, *sys.argv[1:]])\n"
        )
        wrapper.chmod(0o700)
        response = invoke_from(reviewer, "reply", request_id, "--text", "APPROVE fixture", STOP_BEFORE_ENTER="1")
        assert response.returncode == 0, response.stderr
        assert json.loads(response.stdout)["result_delivery"] == "ambiguous"
        assert not inbox.exists()
        assert invoke_from(reviewer, "retry", request_id).returncode == 1
        replay = invoke_from(reviewer, "reply", request_id, "--text", "APPROVE fixture")
        assert replay.returncode == 0
        assert json.loads(replay.stdout)["result_delivery"] == "ambiguous"
        assert not inbox.exists()
        status = invoke_from(reviewer, "status", request_id, "--result")
        assert json.loads(status.stdout)["result"] == "APPROVE fixture"
        assert invoke_from(reviewer, "reply", request_id, "--text", "APPROVE twice").returncode == 1
        assert not split_input.exists()
        tmux("kill-pane", "-t", split)
        competing = invoke_from(
            wrong, "request", "--session", "workspace-a", "--to", "return renamed",
            "--base", "review-base", "--text", "Competing draft",
        )
        assert competing.returncode == 0, competing.stderr
        assert json.loads(competing.stdout)["request_delivery"] == "pending"
        assert not inbox.exists()
        tmux("send-keys", "-t", author, "Enter")
        wait(inbox)
        delivered = inbox.read_bytes()
        assert delivered.endswith(b"APPROVE fixture\x1b[201~\r")
        assert b"Competing draft" not in delivered
        marked = invoke_from(reviewer, "retry", request_id, "--mark-submitted")
        assert json.loads(marked.stdout)["result_delivery"] == "submitted"
        assert invoke_from(reviewer, "retry", request_id).returncode == 1
        assert inbox.read_bytes() == delivered
        assert not model_calls.exists()
        next_author, next_inbox = agent("new-author", "coder")
        next_reviewer, next_request = agent("new-reviewer", "reviewer")
        replacement, replacement_inbox = agent("replacement", "coder")
        replacement_facts = pane_facts(replacement)
        next_reviewer_facts = pane_facts(next_reviewer)
        requested = invoke_from(next_author, "request", "--session", "new-reviewer", "--to", "reviewer",
                                "--base", "review-base", "--text", "Inspect retry.")
        ticket = json.loads(requested.stdout)
        next_id = ticket["id"]
        wait(next_request)
        tmux("copy-mode", "-t", next_author)
        pending = invoke_from(next_reviewer, "reply", next_id, "--text", "Saved result")
        assert json.loads(pending.stdout)["result_delivery"] == "pending"
        tmux("respawn-pane", "-k", "-t", next_author, "sleep 30")
        assert json.loads(invoke_from(next_reviewer, "retry", next_id).stdout)["result_delivery"] == "pending"
        assert not next_inbox.exists()
        assert invoke_from(next_reviewer, "retry", next_id, "--session", "replacement", "--to", "coder").returncode == 1
        redirected = invoke_from(
            next_reviewer, "retry", next_id, "--session", "replacement", "--to", "coder",
            "--author-key", ticket["author_key"],
        )
        redirected_record = json.loads(redirected.stdout)
        assert redirected_record["result_delivery"] == "submitted"
        assert redirected_record["author"]["pane"] == next_author
        assert redirected_record["return_to"]["pane"] == replacement
        wait(replacement_inbox)
        assert replacement_inbox.read_bytes().endswith(b"Saved result\x1b[201~\r")
        with diagnostics.connect(home / "metrics", readonly=True) as db:
            events = diagnostics.recent(db)["review_events"]
            for target_facts, output, observed_id in (
                (pane_facts(reviewer), request_inbox, request_id),
                (next_reviewer_facts, next_request, next_id),
                (replacement_facts, replacement_inbox, next_id),
            ):
                activity = diagnostics.activity_window(db, 0, time.time() + 1, window_id=target_facts["window_id"])
                framed = output.read_bytes()
                assert activity["submitted_messages"] == 1
                assert activity["payload_bytes"] == len(framed.removeprefix(b"\x1b[200~").removesuffix(b"\x1b[201~\r"))
                assert activity["points"][0]["request_id"] == observed_id
                assert activity["points"][0]["pane_id"] == target_facts["tab_id"]
        delivered_request = next(row for row in events if row["request_id"] == request_id and row["kind"] == "request_submitted")
        text_bytes = request_inbox.read_bytes().removeprefix(b"\x1b[200~").removesuffix(b"\x1b[201~\r")
        assert delivered_request["payload_bytes"] == len(text_bytes)
        assert delivered_request["tab_id"] and delivered_request["agent"] == "codex"
        manually_confirmed = next(row for row in events if row["request_id"] == request_id and row["kind"] == "delivery_confirmed")
        assert manually_confirmed["payload_bytes"] is None
        result_attempt = next(row for row in events if row["request_id"] == request_id and row["kind"] == "delivery_attempted")
        assert result_attempt["window_id"] == initial["window_id"]
        assert result_attempt["tab_id"] == initial["tab_id"]
        assert result_attempt["window_label"] == "return renamed"
        result_submission = next(row for row in events if row["request_id"] == next_id and row["kind"] == "delivery_submitted")
        assert result_submission["attempt"] == 3
        assert result_submission["tab_id"] != delivered_request["tab_id"]
        assert "Inspect startup flags" not in json.dumps(events) and "Saved result" not in json.dumps(events)
        assert not model_calls.exists()
        state = home / ".local/state/orcan-review-routes"
        assert state.stat().st_mode & 0o777 == 0o700
        assert (state / f"{request_id}.json").stat().st_mode & 0o777 == 0o600
        tmux("kill-server")
        deadline = time.monotonic() + 4
        old_process = Path("/proc") / identity / "stat"
        while old_process.exists():
            try:
                if old_process.read_text().rsplit(")", 1)[1].split()[0] == "Z":
                    break
            except FileNotFoundError:
                break
            assert time.monotonic() < deadline
            time.sleep(0.02)
        socket.unlink(missing_ok=True)
        replacement_ready = tmp_path / "restarted.ready"
        replacement_input = tmp_path / "restarted.input"
        pane = tmux("-f", "/dev/null", "new-session", "-dP", "-F", "#{pane_id}",
                    "-s", "restarted", "-n", "coder", str(receiver), str(script),
                    str(replacement_ready), str(replacement_input))
        wait(replacement_ready)
        identity = tmux("display-message", "-p", "#{pid}")
        restarted = pane_facts(pane)
        assert restarted["server_id"] != initial["server_id"]
        assert restarted["window_id"] != initial["window_id"]
        assert restarted["tab_id"] != initial["tab_id"]
        stale = invoke_from(pane, "status", request_id, "--author-key", record["author_key"])
        assert stale.returncode == 1 and "different tmux server lifetime" in stale.stderr
        assert not replacement_input.exists()

    finally:
        tmux("kill-server")


def test_tracked_request_does_not_repeat_a_retry_that_won_initial_delivery(tmp_path, monkeypatch, capsys):
    from contextlib import contextmanager
    from types import SimpleNamespace
    from orcan import review_routes, review

    author = {"pane": "%0", "pid": "10", "start": "1", "tty": "/dev/pts/1"}
    recipient = {"pane": "%1", "pid": "11", "start": "2", "tty": "/dev/pts/2"}
    requests = []
    server = SimpleNamespace(
        nonce="server", sender=author, command=[], select=lambda *_: recipient,
        ready=lambda _: None,
    )
    args = SimpleNamespace(to="reviewer", session=None, text="Review fixture", base="base", revision="head")
    original_lock = review_routes.lock

    def send(_command, _pane, payload, _guard):
        requests.append(payload)

    @contextmanager
    def interleave(path):
        with original_lock(path):
            if path.name.startswith("request-"):
                record_path, = tmp_path.glob("*.json")
                record = json.loads(record_path.read_text())
                retry_args = SimpleNamespace(session=None, to=None, confirmed_unsent=False, mark_submitted=False)
                review_routes.retry(server, retry_args, True, record, record_path, send, review.save_state)
            yield

    monkeypatch.setattr(review_routes, "lock", interleave)
    review_routes.request(server, tmp_path, args, send, lambda _repo, ref: ref,
                          lambda *_: str(tmp_path), review.save_state)
    assert len(requests) == 1
    assert json.loads(capsys.readouterr().out)["request_delivery"] == "submitted"


def test_expiry_keeps_ambiguous_pane_reservations_from_other_servers(tmp_path):
    from orcan import review_routes, review

    route = {"pid": "10", "start": "1", "pane": "%0", "tty": "/dev/pts/1"}
    first, second = tmp_path / ("a" * 32 + ".json"), tmp_path / ("b" * 32 + ".json")
    old = time.time() - review_routes.LIFETIME - 1
    common = {"created": old, "reviewer": route, "author": route}
    review.save_state(first, common | {"server": "first", "request_delivery": "ambiguous"})
    review.save_state(second, common | {"server": "second", "request_delivery": "pending"})
    review_routes.prune_expired(tmp_path)
    assert not second.exists()
    assert review_routes.destination_reserved(tmp_path, "first", route)
    assert not review_routes.destination_reserved(tmp_path, "second", route)


def test_review_group_reports_partial_scoped_results_and_serializes_returns(tmp_path, invoke, executable_bin):
    from concurrent.futures import ThreadPoolExecutor

    call, models = invoke
    socket = tmp_path / "group.sock"
    endpoint = [shutil.which("tmux"), "-S", str(socket)]
    receiver, script = fake_review_receiver(tmp_path, executable_bin)
    script.write_text(
        script.read_text().replace(
            "while not data.endswith(b'\\x1b[201~\\r'):\n    data.extend(os.read(0, 4096))\n"
            "Path(sys.argv[2]).write_bytes(data)",
            "while True:\n"
            "    data.extend(os.read(0, 4096))\n"
            "    if data.endswith(b'\\x1b[201~\\r'):\n"
            "        with Path(sys.argv[2]).open('ab') as out: out.write(data)\n"
            "        data.clear()",
        )
    )

    def tmux(*args):
        return subprocess.check_output([*endpoint, *args], text=True, timeout=5).strip()

    def wait_for(path, needle=b""):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if path.exists() and needle in path.read_bytes():
                return path.read_bytes()
            time.sleep(0.02)
        pytest.fail(f"Fixture did not receive expected input at {path.name}")

    def agent(session, name):
        ready, output = tmp_path / f"{session}.ready", tmp_path / f"{session}.input"
        pane = tmux("-f", "/dev/null", "new-session", "-dP", "-F", "#{pane_id}", "-s", session,
                    "-n", name, str(receiver), str(script), str(ready), str(output))
        wait_for(ready)
        return pane, output

    home = tmp_path / "home"
    home.mkdir()
    author, inbox = agent("source", "coder")
    try:
        first, first_inbox = agent("one", "reviewer")
        second, second_inbox = agent("two", "reviewer")
        offline, offline_inbox = agent("offline", "reviewer")
        server_pid = tmux("display-message", "-p", "#{pid}")

        def command(pane, *args):
            result = call(*args, HOME=str(home), ORCAN_DATA=str(home / "data"),
                          TMUX=f"{socket},{server_pid},0", TMUX_PANE=pane)
            assert result.returncode == 0, result.stderr
            return json.loads(result.stdout)

        def group():
            return command(
                author, "request-group", "--base", "review-base",
                "--reviewer", "one", "reviewer", "Check parsing",
                "--reviewer", "two", "reviewer", "Check public help",
                "--reviewer", "offline", "reviewer", "Check release notes",
            )

        tmux("copy-mode", "-t", offline)
        requested = group()
        one, two, blocked = [row["id"] for row in requested["reviews"]]
        group_id = requested["id"]
        assert requested["expected"] == 3 and requested["returned"] == 0
        assert requested["reviews"][2]["request_delivery"] == "pending"
        wait_for(first_inbox, b"Check parsing")
        wait_for(second_inbox, b"Check public help")
        assert not offline_inbox.exists()

        tmux("rename-window", "-t", "source:coder", "return")
        assert command(second, "reply", two, "--text", "Second result")["result_delivery"] == "submitted"
        partial = command(author, "group-status", group_id, "--results")
        assert partial["returned"] == partial["submitted"] == 1
        assert partial["reviews"][1]["result"] == "Second result"
        assert partial["reviews"][1]["scope"] == "Check public help"
        assert partial["reviews"][1]["reviewer"]["pane"] == second
        assert command(first, "reply", one, "--text", "First result")["result_delivery"] == "submitted"
        progress = command(author, "group-status", group_id, "--results")
        assert progress["returned"] == 2 and progress["expected"] == 3
        assert all(child["revision"] == progress["revision"] for child in progress["reviews"])
        assert [child["group_id"] for child in progress["reviews"]] == [group_id] * 3

        tmux("send-keys", "-t", offline, "-X", "cancel")
        assert command(author, "retry", blocked)["request_delivery"] == "submitted"
        wait_for(offline_inbox, b"Check release notes")
        assert first_inbox.read_bytes().count(b"Check parsing") == 1
        assert second_inbox.read_bytes().count(b"Check public help") == 1

        next_group = group()
        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(
                lambda peer: command(peer[0], "reply", peer[1], "--text", peer[2]),
                [(first, next_group["reviews"][0]["id"], "Concurrent one"),
                 (second, next_group["reviews"][1]["id"], "Concurrent two")],
            ))
        assert [row["result_delivery"] for row in results] == ["submitted", "submitted"]
        for message in (b"Concurrent one", b"Concurrent two"):
            wait_for(inbox, message + b"\x1b[201~\r")
        frames = inbox.read_bytes().split(b"\x1b[201~\r")
        assert len(frames) == 5
        assert each_complete(frames[:-1])
        assert not models.exists()
    finally:
        tmux("kill-server")


def each_complete(frames):
    return all(frame.count(b"\x1b[200~") == 1 and frame.count(b"Review ") == 1 for frame in frames)


def test_group_expiry_keeps_completed_sibling_provenance(tmp_path):
    from orcan import review_routes, review

    old = time.time() - review_routes.LIFETIME - 1
    group_id, first, second = "a" * 32, "b" * 32, "c" * 32
    shared = {
        "base": "base", "revision": "head", "author": {},
        "created": old, "group_id": group_id, "scope": "checked",
        "request_delivery": "submitted",
    }
    group = shared | {"id": group_id, "children": [first, second]}
    path = review_routes.group_path(tmp_path, group_id)
    review.save_state(path, group)
    review.save_state(tmp_path / (first + ".json"), shared | {
        "id": first, "returned": old, "result": "Fixture", "result_delivery": "submitted",
    })
    review.save_state(tmp_path / (second + ".json"), shared | {
        "id": second, "request_delivery": "ambiguous",
    })
    review_routes.prune_expired(tmp_path)
    review_routes.prune_groups(tmp_path)
    status = review_routes.group_view(tmp_path, group, results=True)
    assert status["expected"] == 2 and status["returned"] == status["submitted"] == 1
    assert status["reviews"][0]["scope"] == "checked"
    assert status["reviews"][0]["result"] == "Fixture"
    record_path = tmp_path / (second + ".json")
    review.save_state(record_path, shared | {"id": second})
    review_routes.prune_groups(tmp_path)
    assert not path.exists()
    assert not record_path.exists()
    assert not (tmp_path / (first + ".json")).exists()


def test_managed_diagnostics_count_launched_client_without_copying_verdict(tmp_path, invoke):
    from orcan import diagnostics

    call, models = invoke
    state = tmp_path / "diagnostics"
    result = call(
        "start", "--base", "review-base", "--notes", "synthetic-private-note",
        ORCAN_DIAGNOSTICS_ENABLED="1", ORCAN_DIAGNOSTICS_STATE=str(state),
        FAKE_VERDICT="APPROVE",
    )
    assert result.returncode == 0, result.stderr
    assert len(models.read_text().splitlines()) == 1
    with diagnostics.connect(state, readonly=True) as db:
        events = diagnostics.recent(db)["review_events"]
    assert {event["kind"] for event in events} == {"review_started", "model_called", "result_saved"}
    assert sum(event["calls"] or 0 for event in events) == 1
    assert all(event["input_tokens"] is None and event["cost_usd"] is None for event in events)
    assert "synthetic-private-note" not in json.dumps(events)
    assert "Check edge case" not in json.dumps(events)


@pytest.mark.parametrize(("client", "version", "usage", "expected"), [
    ("codex", "codex-cli 0.177.4",
     {"input_tokens": 130, "cached_input_tokens": 95, "output_tokens": 12},
     (130, 95, 12)),
    ("claude", "2.1.347 (Claude Code)",
     {"input_tokens": 15, "cache_read_input_tokens": 95, "cache_creation_input_tokens": 20, "output_tokens": 12},
     (130, 95, 12)),
])
def test_managed_usage_envelopes_keep_verdict_and_count_one_launch(tmp_path, invoke, client, version, usage, expected):
    from orcan import diagnostics

    call, models = invoke
    state = tmp_path / "usage"
    result = call(
        "start", "--client", client, "--base", "review-base", "--notes", "fictional scope",
        ORCAN_DIAGNOSTICS_ENABLED="1", ORCAN_DIAGNOSTICS_STATE=str(state),
        FAKE_VERSION=version, FAKE_VERDICT="APPROVE", FAKE_USAGE=json.dumps(usage),
    )
    assert result.returncode == 0, result.stderr
    assert "APPROVE\napp.txt:1 Check edge case" in result.stdout
    assert len(models.read_text().splitlines()) == 1
    with diagnostics.connect(state, readonly=True) as db:
        events = diagnostics.recent(db)["review_events"]
        activity = diagnostics.activity_window(db, 0, time.time() + 1)
    launch = next(row for row in events if row["kind"] == "model_called")
    measured = next(row for row in events if row["kind"] == "model_usage")
    assert measured["event_id"] == launch["event_id"] + ":usage"
    assert (measured["input_tokens"], measured["cached_input_tokens"], measured["output_tokens"]) == expected
    assert activity["invocations_with_usage"] == activity["managed_invocations"] == 1
    assert activity["new_input_tokens"] == 35
    assert launch["payload_bytes"] == len(json.loads(models.read_text())[2].encode("utf-8"))
    assert "fictional scope" not in json.dumps(events) and "Check edge case" not in json.dumps(events)


def test_manual_confirmation_keys_do_not_collide_across_legs(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from orcan import review_routes

    events = []
    monkeypatch.setattr(review_routes, "observe", lambda record, kind, key, **facts: events.append((kind, key, facts)))
    options = SimpleNamespace(confirmed_unsent=False, mark_submitted=True, session=None, to=None)
    record = {"request_delivery": "ambiguous", "request_delivery_attempts": 2}
    save = lambda *_: None
    review_routes.retry(None, options, True, record, tmp_path, None, save)
    record.update(result="fixture only", result_delivery="ambiguous", result_delivery_attempts=1)
    review_routes.retry(None, options, True, record, tmp_path, None, save)
    assert events == [
        ("request_confirmed", "request_delivery:confirmed:2", {"attempt": 2}),
        ("delivery_confirmed", "result_delivery:confirmed:1", {"attempt": 1}),
    ]


def test_unavailable_diagnostics_does_not_change_managed_verdict(tmp_path, invoke):
    call, models = invoke
    result = call(
        "start", "--base", "review-base", ORCAN_DIAGNOSTICS_ENABLED="1",
        ORCAN_DIAGNOSTICS_STATE=str(tmp_path / "missing-parent" / "diagnostics"),
        FAKE_VERDICT="APPROVE",
    )
    assert result.returncode == 0, result.stderr
    assert "APPROVE" in result.stdout
    assert len(models.read_text().splitlines()) == 1
