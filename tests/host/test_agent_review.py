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
            "import json, os, sys\n"
            "from pathlib import Path\n"
            "from time import sleep\n"
            "with Path(os.environ['FAKE_CALLS']).open('a') as log:\n"
            "    print(json.dumps([Path(sys.argv[0]).name, sys.argv[1:], sys.stdin.read()]), file=log)\n"
            "if 'FAKE_RELEASE' in os.environ:\n"
            "    while not Path(os.environ['FAKE_RELEASE']).exists():\n"
            "        sleep(0.02)\n"
            "if 'FAKE_ERROR' in os.environ:\n"
            "    print(os.environ['FAKE_ERROR'], file=sys.stderr)\n"
            "    sys.exit(1)\n"
            "answer = os.environ.get('FAKE_VERDICT', 'CHANGES_REQUESTED') + '\\napp.txt:1 Check edge case\\n'\n"
            "if '--output-last-message' in sys.argv:\n"
            "    Path(sys.argv[sys.argv.index('--output-last-message') + 1]).write_text(answer)\n"
            "    print('Codex progress output is not the final verdict')\n"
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

    def call(*args, background=False, **overrides):
        env = os.environ | {
            "ORCAN_HOME": str(tmp_path),
            "ORCAN_CONFIG_FILE": str(config),
            "PATH": str(fake_bin) + os.pathsep + os.environ["PATH"],
            "FAKE_CALLS": str(calls),
        } | overrides
        if background:
            return subprocess.Popen(
                [sys.executable, str(ROOT / "scripts/repository/review-run.py"), "--config", str(config), *args],
                cwd=repo, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        return subprocess.run(
            [str(ROOT / "bin/orcan"), "settings", "review", *args],
            cwd=repo, env=env, capture_output=True, text=True, timeout=10, check=False,
        )

    return call, calls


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
    [(client, args, _)] = list(map(json.loads, calls.read_text().splitlines()))
    assert client == "claude"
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
def test_tmux_submits_reply_with_enter(tmp_path, invoke, executable_bin):
    call, calls = invoke
    socket = tmp_path / "tmux.sock"
    endpoint = ["tmux", "-S", str(socket)]
    output = tmp_path / "received"
    ready = tmp_path / "receiver-ready"
    receiver = tmp_path / "receiver.py"
    pane_bin = executable_bin / "pane"
    pane_bin.mkdir()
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
        subprocess.run([*endpoint, "new-window", "-t", "review:2", "-n", "shell-only", "bash"], check=True)
        refusal = call("message", "--to", "shell-only", "--text", "echo unsafe", **env)
        assert refusal.returncode == 1
        assert "must have Claude or Codex in the foreground" in refusal.stderr
        blocked_review = call("start", "--base", "review-base", "--reply-to", "shell-only", **env)
        assert blocked_review.returncode == 1
        assert "must have Claude or Codex in the foreground" in blocked_review.stderr
        assert not calls.exists(), "A shell destination must be rejected before the client launches"
        result = call(
            "start", "--base", "review-base", "--reply-to", "coder",
            FAKE_VERDICT="APPROVE", **env,
        )
        assert result.returncode == 0, result.stderr
        deadline = time.monotonic() + 3
        expected = b"APPROVE\napp.txt:1 Check edge case\x1b[201~\r"
        while time.monotonic() < deadline:
            if output.exists() and expected in output.read_bytes():
                break
            time.sleep(0.05)
        else:
            pytest.fail("The destination did not receive and submit the review")
    finally:
        subprocess.run([*endpoint, "kill-server"], check=False)
