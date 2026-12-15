"""Startup failures preserve the current instance; successful builds are reusable."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

import pytest

from ._scripts_loader import load_script

ROOT = Path(__file__).resolve().parents[2]
state = load_script('startup-state.py')


def test_fingerprint_tracks_image_inputs_independently_of_workspace_configuration(tmp_path):
    (tmp_path / "Dockerfile").write_text("FROM fixture\n")
    source = tmp_path / "plugins/cockpit/src/app.py"
    source.parent.mkdir(parents=True)
    source.write_text("version = 1")
    source.chmod(0o644)
    initial = state.fingerprint(tmp_path, "{}", "1:1:1")

    (tmp_path / "orcan.config.json").write_text('{"workspaces":[]}')
    assert state.fingerprint(tmp_path, "{}", "1:1:1") == initial
    assert state.fingerprint(tmp_path, '{"agents":[]}', "1:1:1") != initial
    assert state.fingerprint(tmp_path, "{}", "2:1:1") != initial

    source.chmod(0o755)
    assert state.fingerprint(tmp_path, "{}", "1:1:1") != initial
    source.chmod(0o644)
    assert state.fingerprint(tmp_path, "{}", "1:1:1") == initial

    source.write_text("version = 2")
    assert state.fingerprint(tmp_path, "{}", "1:1:1") != initial


@pytest.mark.integration
def test_receipt_requires_exact_image_id_and_fingerprint(tmp_path):
    receipt = tmp_path / "image-ready.json"
    executable = ["python3", str(ROOT / "scripts/repository/startup-state.py")]

    def command(action, fingerprint, image):
        return subprocess.run(
            [*executable, action, "--file", str(receipt), "--fingerprint", fingerprint, "--image-id", image],
            capture_output=True, text=True, check=False,
        )

    recorded = command("record", "source-a", "sha256:a")
    assert recorded.returncode == 0, recorded.stderr
    assert json.loads(receipt.read_text()) == {
        "version": 1, "image_id": "sha256:a", "fingerprint": "source-a",
    }
    assert command("matches", "source-a", "sha256:a").returncode == 0
    assert command("matches", "source-a", "sha256:b").returncode == 1
    assert command("matches", "source-b", "sha256:a").returncode == 1


def pipeline(tmp_path, fail):
    # Real up dispatch + stage ordering; all Docker/lifecycle operations are fake.
    script = r'''
set -Eeuo pipefail
source cli/commands/up.sh
orcan_host_python() { python3 "$@"; }
orcan_require_docker() { :; }
orcan_load_config() { :; }
orcan_maybe_hint_upgrade() { :; }
orcan_image_agents_manifest() { printf '%s' '{"agents":{"codex":true}}'; }
orcan_info() { :; }; orcan_ok() { :; }
orcan_usage_error() { return 2; }
orcan_startup_check_inputs() { echo prepare; [[ "$FAIL" != prepare ]]; }
orcan_startup_stage() { echo "stage:$1"; }
orcan_plugins_run() { echo "plugin:$1"; [[ "$FAIL" != "$1" ]]; }
orcan_run_selected() { echo "compose:$1"; [[ "$FAIL" != "$1" ]]; }
orcan_startup_verify() { echo verify; [[ "$FAIL" != verify ]]; }
orcan_compose_ttyd_down_all_variants() { echo DESTRUCTIVE_DOWN; return 99; }
orcan_write_up_state() { echo saved-runtime; }; orcan_write_last_up() { echo saved-resume; }
orcan_cmd_up
'''
    return subprocess.run(['bash', '-c', script], cwd=ROOT,
        env={**os.environ, 'ORCAN_ROOT': str(ROOT), 'ORCAN_SCRIPTS': str(ROOT / 'scripts/repository'),
             'ORCAN_HOME': str(tmp_path), 'ORCAN_DATA': str(tmp_path / 'data'), 'ORCAN_RUNTIME_DIR': str(tmp_path / 'mounts'),
             'CONFIG': '', 'ORCAN_CONFIG_FILE': str(tmp_path / 'orcan.config.json'), 'FAIL': fail},
        capture_output=True, text=True, check=False)


@pytest.mark.integration
@pytest.mark.parametrize(
    "failure, last_step",
    [
        ("prepare", "prepare"),
        ("config", "compose:config"),
        ("verify", "verify"),
        ("", "Stop with: orcan down"),
    ],
    ids=["preflight", "compose-validation", "readiness", "complete"],
)
def test_startup_stops_at_failed_stage_and_records_only_verified_runtime(tmp_path, failure, last_step):
    steps = [
        "stage:preflight", "prepare", "plugin:prepare", "compose:config",
        "stage:start", "compose:up", "stage:verify", "verify", "saved-runtime",
        "saved-resume", "stage:ready", "plugin:report", "Stop with: orcan down",
    ]
    result = pipeline(tmp_path, failure)
    assert result.returncode == int(bool(failure)), result.stderr
    assert result.stdout.splitlines() == steps[: steps.index(last_step) + 1]
    if not failure:
        assert {path.name for path in (tmp_path / "data").iterdir()} == {"codex"}


@pytest.mark.integration
@pytest.mark.parametrize('problem',['','generated','image'])
def test_up_checks_inputs_without_sync_build_or_pull(tmp_path,problem):
    calls=tmp_path/'calls'
    script=r'''
set -Eeuo pipefail
source "$LIBRARY"
orcan_load_config() { :; }
orcan_require_generated() { echo check-generated >> "$CALLS"; [[ "$PROBLEM" != generated ]]; }
orcan_warn() { echo "$*" >&2; }
orcan_cmd_sync() { echo UNEXPECTED_SYNC; return 99; }
orcan_cmd_build() { echo UNEXPECTED_BUILD; return 99; }
docker() {
    echo "$*" >> "$CALLS"
    [[ "$1 $2" == 'image inspect' ]] || { echo UNEXPECTED_DOCKER; return 99; }
    [[ "$PROBLEM" != image ]]
}
orcan_startup_check_inputs
'''
    result=subprocess.run(['bash','-c',script],env={**os.environ,'LIBRARY':str(ROOT/'cli/lib/startup.sh'),
        'CALLS':str(calls),'PROBLEM':problem},capture_output=True,text=True,check=False)
    assert (result.returncode==0)==(not problem),result.stderr
    assert 'UNEXPECTED' not in result.stdout
    invoked=calls.read_text()
    assert invoked.startswith('check-generated')
    if problem=='generated':assert 'image inspect' not in invoked
    elif problem=='image':assert 'orcan build' in result.stderr


@pytest.mark.integration
def test_every_selected_compose_up_forbids_implicit_builds_and_pulls():
    script='''set -Eeuo pipefail
source cli/lib/plugins.sh
with_docker=0 with_git=0 with_network=0 with_ttyd=0 with_github=0 with_gitlab=0
orcan_compose_up_run() { printf '%s\\n' "$*"; }
orcan_run_selected up -d --force-recreate
orcan_run_selected exec -T orcan test -d /tmp
'''
    result=subprocess.run(['bash','-c',script],cwd=ROOT,capture_output=True,text=True,check=False)
    assert result.returncode==0,result.stderr
    up,execute=result.stdout.splitlines()
    assert up.endswith('up -d --force-recreate --no-build --pull never')
    assert '--no-build' not in execute and '--pull' not in execute


@pytest.mark.integration
def test_actual_up_rejects_stale_files_without_sync_build_or_pull(tmp_path):
    home=tmp_path/'home';mounts=home/'mounts';mounts.mkdir(parents=True)
    config=home/'orcan.config.json'
    config.write_text(json.dumps({'workspaces':[], 'data_root':str(tmp_path/'data'),
        'projects_root':str(tmp_path/'projects'), 'plugins':{'git':{'enabled':False}}}))
    runtime=mounts/'runtime-config.json';runtime.write_text('{}')
    compose=mounts/'compose-projects.generated.yml';compose.write_text('services: {}')
    stamp=max(runtime.stat().st_mtime_ns,compose.stat().st_mtime_ns)+1000000
    os.utime(config,ns=(stamp,stamp))
    before=config.read_bytes(),runtime.read_bytes(),compose.read_bytes()
    calls=tmp_path/'docker-calls'
    with tempfile.TemporaryDirectory(prefix='.orcan-test.',dir=ROOT) as directory:
        binary=Path(directory)/'docker'
        binary.write_text('''#!/usr/bin/env python3
import os,sys
from pathlib import Path
with Path(os.environ['CALLS']).open('a') as stream:stream.write(' '.join(sys.argv[1:])+'\\n')
if sys.argv[1:3]==['compose','version']:print('v2')
else:raise SystemExit(98)
''')
        binary.chmod(0o755)
        result=subprocess.run(['bash',str(ROOT/'bin/orcan'),'up'],cwd=ROOT,
            env={**os.environ,'PATH':directory+os.pathsep+os.environ['PATH'],
                 'ORCAN_HOME':str(home),'ORCAN_RUNTIME_DIR':str(mounts),'ORCAN_CONFIG_FILE':str(config),
                 'CONFIG':str(config),'CALLS':str(calls)},capture_output=True,text=True,check=False)
    assert result.returncode!=0
    assert 'sync' in result.stderr
    assert (config.read_bytes(),runtime.read_bytes(),compose.read_bytes())==before
    assert calls.read_text().splitlines()==['compose version']


def test_plugin_environments_and_test_outputs_do_not_invalidate_runtime(tmp_path):
    source = tmp_path / 'plugins/redis/src/app.py'
    source.parent.mkdir(parents=True)
    source.write_text('runtime source')
    before = state.fingerprint(tmp_path, 'profile', 'identity')
    for name in ['.venv/lib/dependency.py', 'tests/test_example.py', 'smoke/output.txt', '.ruff_cache/cache']:
        output = tmp_path / 'plugins/redis' / name
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text('generated or test-only data')
    assert state.fingerprint(tmp_path, 'profile', 'identity') == before
    source.write_text('changed runtime source')
    assert state.fingerprint(tmp_path, 'profile', 'identity') != before
