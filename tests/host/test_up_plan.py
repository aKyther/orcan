"""Startup preview must never mutate state, invoke Docker, or acquire credentials."""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

from ._plugin_shell import shell as shell  # noqa: PLC0414
from ._scripts_loader import load_script

ROOT=Path(__file__).resolve().parents[2]
plan=load_script('up-plan.py')


def test_read_only_preview_reports_configured_agents_plugins_and_ports(tmp_path):
    path=tmp_path/'orcan.config.json'
    cfg={'workspaces':[],'build':{'agents':[{'name':'codex','version':'1.2.3'}],'tools':[]},'plugins':{'redis':{'enabled':True,'workers':5},'ttyd':{'enabled':True,'host_port':17681}}}
    path.write_text(json.dumps(cfg))
    before=path.read_bytes()
    report=plan.preview(path,tmp_path,[])
    assert report['read_only'] is True
    assert report['plugins']['redis']['workers']==5
    assert report['image']['requested_profile']['agents']==[{'name':'codex','version':'1.2.3'}]
    assert report['configuration']['needs_sync'] is True
    assert any(port['host']==17681 for port in report['ports'])
    assert path.read_bytes()==before
    assert not (tmp_path/'mounts').exists()


@pytest.mark.integration
@pytest.mark.parametrize("enabled", [True, False])
def test_ttyd_preview_and_start_use_the_planned_overlay_and_ports(shell, tmp_path, enabled):
    path = tmp_path / 'orcan.config.json'
    path.write_text(json.dumps({'workspaces': [], 'plugins': {
        'ttyd': {'enabled': True, 'bind': '127.0.0.1', 'host_port': 17681, 'port': 17682},
    }}))
    args = [] if enabled else ['--without', 'ttyd']
    report = plan.preview(path, tmp_path, args)
    assert report['ports'] == (
        [{'plugin': 'ttyd', 'bind': '127.0.0.1', 'host': 17681, 'container': 17682}]
        if enabled else []
    )
    result = shell(
        "unset -f orcan_compose_up_run\n"
        "source cli/lib/compose.sh\n"
        'docker() { printf "%s %s %s " "$TTYD_BIND" "$TTYD_HOST_PORT" "$TTYD_PORT"; '
        'printf "%s " "$@"; printf "\\n"; }\n'
        f"orcan_cmd_up {shlex.join(args)}"
    )
    assert result.returncode == 0, result.stderr
    overlay = 'plugins/ttyd/compose.yml' if enabled else 'docker-compose.keepalive.yml'
    other = 'docker-compose.keepalive.yml' if enabled else 'plugins/ttyd/compose.yml'
    for command in ('config --quiet', 'up -d'):
        line = next(line for line in result.stdout.splitlines() if command in line)
        assert overlay in line
        assert other not in line
        if enabled:
            assert line.startswith('127.0.0.1 17681 17682 compose ')


@pytest.mark.integration
def test_ttyd_compose_publishes_and_checks_the_configured_container_port(tmp_path):
    if not shutil.which('docker'):
        pytest.skip('Docker Compose is unavailable')
    version = subprocess.run(['docker', 'compose', 'version'], check=False, capture_output=True)
    if version.returncode:
        pytest.skip('Docker Compose is unavailable')
    cfg = {'plugins': {'ttyd': {'bind': '127.0.0.1', 'host_port': 17681, 'port': 17682}}}
    resolved = load_script('plugin-plan.py').plan(cfg, ['--web-terminal'])
    base = tmp_path / 'base.yml'
    base.write_text('services:\n  orcan:\n    image: fixture\n')
    result = subprocess.run(
        ['docker', 'compose', '--env-file', '/dev/null', '-f', str(base),
         '-f', str(ROOT / resolved['ORCAN_STARTUP_OVERLAY']), 'config', '--format', 'json'],
        env={**os.environ, **{key: str(value) for key, value in resolved.items()},
             'TTYD_CREDENTIAL': '', 'PROJECT_DIR': '/tmp'},
        check=True, capture_output=True, text=True,
    )
    service = json.loads(result.stdout)['services']['orcan']
    port, = service['ports']
    assert (port['host_ip'], str(port['published']), port['target']) == ('127.0.0.1', '17681', 17682)
    assert service['environment']['TTYD_PORT'] == '17682'
    healthcheck = service['healthcheck']['test'][1]
    assert 'TTYD_PORT' in healthcheck and ':7681/' not in healthcheck


@pytest.mark.parametrize('ttyd_enabled', [False, True])
@pytest.mark.parametrize('executor_enabled', [False, True])
def test_preview_plans_ttyd_and_dashboard_ports_independently(tmp_path, ttyd_enabled, executor_enabled):
    path = tmp_path / 'orcan.config.json'
    path.write_text(json.dumps({'workspaces': [], 'plugins': {
        'ttyd': {'enabled': ttyd_enabled, 'bind': '127.0.0.2', 'host_port': 17681, 'port': 17682},
        'redis': {'enabled': executor_enabled, 'bind': '127.0.0.1', 'port': 18765},
    }}))
    ports = {port['plugin']: port for port in plan.preview(path, tmp_path, [])['ports']}
    expected = {}
    if ttyd_enabled:
        expected['ttyd'] = {'plugin': 'ttyd', 'bind': '127.0.0.2', 'host': 17681, 'container': 17682}
    if executor_enabled:
        expected['redis'] = {'plugin': 'redis', 'bind': '127.0.0.1', 'host': 18765, 'container': 8765}
    assert ports == expected


def test_auth_arguments_and_custom_agent_source_never_appear_in_plan(tmp_path):
    path=tmp_path/'orcan.config.json'
    cfg={'workspaces':[],'build':{'agents':[{'name':'codex','source':{'type':'npm','registry':'https://registry.example.test/private-query?key=fixture'}}],'tools':[]}}
    path.write_text(json.dumps(cfg))
    report=plan.preview(path,tmp_path,['--github','--web-terminal-auth','user:fixture-password'])
    text=json.dumps(report)+plan.render(report)
    assert 'fixture-password' not in text
    assert 'private-query' not in text
    assert len(report['credentials'])==2


def test_resume_previews_auth_requirement_without_reacquiring_password(tmp_path):
    path=tmp_path/'orcan.config.json';path.write_text('{"workspaces":[]}')
    state=tmp_path/'last-up.json';state.write_text('{"WITH_TTYD":"1","WITH_TTYD_AUTH":"1"}')
    report=plan.preview(path,tmp_path,['--resume'],state)
    assert 'ttyd' in report['enabled_plugins']
    assert any(entry['plugin']=='ttyd' for entry in report['credentials'])


@pytest.mark.integration
def test_cli_plan_is_read_only_even_when_configuration_home_does_not_exist(tmp_path):
    home=tmp_path/'not-created'
    # Shell functions are inherited by the CLI through BASH_ENV; none may run.
    guard=tmp_path/'guard.sh'
    guard.write_text('docker() { echo DOCKER_RAN >&2; return 99; }; gh() { echo AUTH_RAN >&2; return 99; }; glab() { echo AUTH_RAN >&2; return 99; }\n')
    env={**os.environ,'ORCAN_HOME':str(home),'ORCAN_CONFIG_FILE':str(home/'orcan.config.json'),'ORCAN_RUNTIME_DIR':str(home/'mounts'),'CONFIG':'','BASH_ENV':str(guard),'GH_TOKEN':'fixture-never-disclosed'}
    result=subprocess.run([str(ROOT/'bin/orcan'),'up','--plan','--json','--with','github'],cwd=ROOT,env=env,capture_output=True,text=True,check=False)
    assert result.returncode==0,result.stderr
    report=json.loads(result.stdout)
    assert report['configuration']['exists'] is False
    assert not home.exists()
    assert 'DOCKER_RAN' not in result.stderr and 'AUTH_RAN' not in result.stderr
    assert 'fixture-never-disclosed' not in result.stdout+result.stderr


@pytest.mark.parametrize("provider", ["github", "gitlab"])
@pytest.mark.parametrize("hostname", ["", "https://company.test", "company.test:8443", "company.test;invalid"])
def test_plugin_plan_rejects_malformed_hostname(provider, hostname):
    args = [f"--{provider}", f"--{provider}-hostname", hostname]
    with pytest.raises(ValueError, match=rf"plugins\.{provider}\.hostname requires a hostname"):
        load_script("plugin-plan.py").plan({}, args)


@pytest.mark.parametrize("provider", ["github", "gitlab"])
@pytest.mark.parametrize(
    "arguments, diagnostic",
    [
        ("--{provider}-hostname company.test", "--{provider}-hostname requires --{provider}"),
        ("--{provider} --{provider}-hostname", "requires a value"),
        ("--resume --{provider}", "--resume restores saved flags"),
    ],
    ids=["disabled", "missing", "resume-override"],
)
def test_plugin_plan_rejects_invalid_provider_flags(provider, arguments, diagnostic):
    planner = load_script("plugin-plan.py").plan
    with pytest.raises(ValueError, match=re.escape(diagnostic.format(provider=provider))):
        planner({}, shlex.split(arguments.format(provider=provider)), saved={"WITH_GIT": "0"})


def test_plugin_plan_rejects_conflicting_terminal_auth_flags():
    planner = load_script("plugin-plan.py").plan
    with pytest.raises(ValueError, match="mutually exclusive"):
        planner({}, ["--web-terminal", "--with-ttyd-auth", "user:fixture"])


@pytest.mark.integration
def test_conflicting_startup_flags_are_rejected_before_docker_or_auth(shell, tmp_path):
    result = shell(
        "orcan_require_docker() { printf 'DOCKER_CHECK\\n'; exit 99; }\n"
        "orcan_cmd_up --github --gitlab --docker-socket --with-network fixture",
        GH_SAVED_FIXTURE="fixture-github",
        GLAB_SAVED_FIXTURE="fixture-gitlab",
    )
    assert result.returncode == 2, result.stderr
    assert "Plugins docker and network are mutually exclusive" in result.stderr
    assert "DOCKER_CHECK" not in result.stdout
    assert not (tmp_path / "mounts").exists()
    assert not (tmp_path / "gh-calls").exists()
    assert not (tmp_path / "glab-calls").exists()
