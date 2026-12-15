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
            "import json, os, subprocess, sys\n"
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
            "if 'FAKE_RENAME' in os.environ:\n"
            "    subprocess.run(['tmux', 'rename-window', '-t', *json.loads(os.environ['FAKE_RENAME'])], check=True)\n"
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
    finally:
        subprocess.run([*endpoint, "kill-server"], check=False)
