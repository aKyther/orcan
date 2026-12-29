"""Smoke-test the private tmux benchmark without assuming host speed."""

import json
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.integration
@pytest.mark.skipif(not shutil.which("tmux"), reason="requires tmux")
@pytest.mark.parametrize("menu", [(), ("--menu", "5")])
def test_private_latency_probe(menu):
    script = Path(__file__).resolve().parents[2] / "scripts/dev/tmux-latency.py"
    result = json.loads(
        subprocess.check_output(
            [
                sys.executable,
                str(script),
                "--samples",
                "10",
                "--writers",
                "1",
                "--nice",
                "5",
                *menu,
            ],
            timeout=20,
        )
    )
    assert "cargo_bin" not in result
    if menu:
        assert result["menu"] == 5
        for phase in ("open", "switch"):
            assert 0 < result[phase]["p50_ms"] <= result[phase]["p95_ms"]
    else:
        assert "menu" not in result
    assert result["samples"] == 10 and result["writers"] == 1
    assert 0 < result["p50_ms"] <= result["p95_ms"] <= result["p99_ms"] <= result["p100_ms"]


def test_cargo_trials_isolate_inputs_and_count_only_complete_round_trips(tmp_path):
    bench = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/dev/tmux-latency.py"))
    samples = [(0, 3), (2, 4), (5, 6), (7, 9), (9, 10)]
    assert bench["during_build"](samples, 2_000, 3_000) == []
    ns = [(start * 10**6, end * 10**6) for start, end in samples]
    assert bench["during_build"](ns, 2_000_000, 9_000_000) == [2, 1, 2]
    with pytest.raises(RuntimeError, match="no complete"):
        bench["percentiles"]([])

    inputs = []
    for profile in ("normal", "balanced", "interactive"):
        root = tmp_path / profile
        root.mkdir()
        project = bench["cargo_fixture"](root, profile)
        assert json.loads((root / "config.json").read_text())["performance_profile"] == profile
        assert len(list(project.glob("unit*/src/lib.rs"))) == 8
        inputs.append(
            {p.relative_to(project): p.read_bytes() for p in project.rglob("*") if p.is_file()}
        )
    assert inputs[0] == inputs[1] == inputs[2]
