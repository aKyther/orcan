"""Smoke-test the private tmux benchmark without assuming host speed."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.integration
@pytest.mark.skipif(not shutil.which("tmux"), reason="requires tmux")
def test_private_latency_probe():
    script = Path(__file__).resolve().parents[2] / "scripts/dev/tmux-latency.py"
    result = json.loads(
        subprocess.check_output(
            [sys.executable, str(script), "--samples", "10", "--writers", "1", "--nice", "5"],
            timeout=20,
        )
    )
    assert result["samples"] == 10 and result["writers"] == 1
    assert 0 < result["p50_ms"] <= result["p95_ms"] <= result["p99_ms"] <= result["p100_ms"]
