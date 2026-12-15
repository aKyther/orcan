"""Cockpit status context, host metrics and layout boundaries."""

import re
import subprocess
import sys

import pytest
from orcan_cockpit import status


@pytest.mark.integration
def test_branch_label_follows_attached_and_detached_git_state(tmp_path):
    repo = tmp_path / "checkout"
    repo.mkdir()

    def git(*args):
        return subprocess.run(
            ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
        ).stdout.strip()

    assert status.git_branch(str(repo)) == ""
    git("init", "-b", "main")
    git("-c", "user.name=Test", "-c", "user.email=test@example.test", "commit", "--allow-empty", "-m", "init")
    assert status.git_branch(str(repo)) == "main"

    git("switch", "--detach")
    assert status.git_branch(str(repo)) == git("rev-parse", "--short", "HEAD")


@pytest.mark.skipif(sys.platform != "linux", reason="Linux /proc metrics")
def test_host_metrics_have_displayable_values():
    load = status.read_loadavg()
    memory = status.read_mem_percent()
    assert load is not None and float(load) >= 0
    assert memory is not None and memory.endswith("%")
    assert 0 <= int(memory[:-1]) <= 100


@pytest.mark.parametrize(
    "tier, expected",
    [
        ("full", "orcan  ·  Terminal  ·  ⎇ main  ·  tmux:orcan-dev  ·  api"),
        ("compact", "orcan  ·  Terminal"),
        ("minimal", "orcan"),
    ],
)
def test_status_line_shows_context_for_available_width(tier, expected):
    assert status.format_status_line(
        tier=tier, workspace="orcan", branch="main",
        session="orcan-dev", breadcrumb="api", focus="Terminal",
    ) == expected


def test_empty_status_line_shows_workspace_placeholder():
    assert status.format_status_line(tier="full", workspace=None, branch="", session=None) == "(no workspace)"


@pytest.mark.parametrize(
    "cpu, memory, expected",
    [
        ("0.4", "52%", "load 0.4  ·  mem 52%  ·  14:05"),
        (None, None, "14:05"),
    ],
)
def test_top_bar_right_keeps_clock_and_omits_missing_metrics(cpu, memory, expected):
    assert status.format_top_bar_right(cpu=cpu, mem=memory, clock="14:05") == expected


def test_clock_returns_hours_and_minutes():
    assert re.fullmatch(r"\d{2}:\d{2}", status.now_hhmm())


@pytest.mark.parametrize(
    "width, tier",
    [(200, "full"), (120, "full"), (119, "compact"), (90, "compact"), (89, "minimal"), (40, "minimal")],
)
def test_status_tier_boundaries(width, tier):
    assert status.tier_for_width(width) == tier
