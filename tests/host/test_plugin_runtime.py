"""Bundled package rules govern selection, configuration and host lifecycle."""
from __future__ import annotations

import copy
import json
import os
import subprocess
from pathlib import Path

import pytest
from orcan.plugin_registry import catalog, resolve

from ._scripts_loader import load_script

planner = load_script('plugin-plan.py')


def test_configured_plugins_and_settings_drive_plain_up():
    cfg = {'workspaces': [], 'plugins': {'redis': {'enabled': True, 'workers': 5, 'max_running': 5}, 'github': {'enabled': True, 'hostname': 'GITHUB.COMPANY.TEST'}}}
    result = planner.plan(cfg, [])
    assert result['with_redis'] == result['with_github'] == 1
    assert result['ORCAN_EXECUTOR_WORKERS'] == 5
    assert result['github_hostname'] == 'github.company.test'
    assert result['with_git'] == result['with_docker'] == 0


def test_cli_overrides_one_start_without_mutating_configuration():
    cfg = {'plugins': {'redis': {'enabled': True}}}
    original = copy.deepcopy(cfg)
    selected = planner.plan(cfg, ['--without', 'redis', '--with', 'ssh'])
    assert selected['with_redis'] == 0 and selected['with_git'] == 1
    assert cfg == original
    assert planner.plan(cfg, [])['with_redis'] == 1


@pytest.mark.parametrize(
    "aliases, expected",
    [
        (["--with redis", "--with executor", "--with-redis", "--with-executor"], {"with_redis": 1}),
        (["--with ssh", "--with-git", "--with-ssh", "--ssh"], {"with_git": 1}),
        (["--with github", "--github"], {"with_github": 1}),
        (["--with ttyd", "--web-terminal", "--with-ttyd"], {"with_ttyd": 1, "with_ttyd_auth": 0}),
        (["--web-terminal-auth user:fixture", "--with-ttyd-auth user:fixture"],
         {"with_ttyd": 1, "with_ttyd_auth": 1, "ttyd_credential": "user:fixture"}),
        (["--network fixture", "--with-network fixture"], {"with_network": 1, "network_name": "fixture"}),
        (["--docker-socket", "--with-docker"], {"with_docker": 1}),
    ],
    ids=["redis", "ssh", "github", "ttyd", "ttyd-auth", "network", "docker"],
)
def test_startup_aliases_resolve_to_the_same_runtime_settings(aliases, expected):
    canonical, *compatibility = [planner.plan({}, alias.split()) for alias in aliases]
    assert {key: canonical[key] for key in expected} == expected
    for alias, resolved in zip(aliases[1:], compatibility, strict=True):
        assert {key: resolved[key] for key in expected} == expected, alias
        assert resolved["ORCAN_PLUGINS_JSON"] == canonical["ORCAN_PLUGINS_JSON"], alias


@pytest.mark.parametrize(
    "config, diagnostic",
    [
        ({"plugins": {"unknown": {"enabled": True}}}, "Unknown bundled plugin"),
        ({"plugins": {"ssh": True}}, "plugins.ssh must be an object"),
        ({"plugins": {"ssh": {"enabled": "yes"}}}, "plugins.ssh.enabled must be boolean"),
        ({"plugins": {"github": {"token": "fixture"}}}, "Unknown settings for plugins.github"),
        ({"plugins": {"github": {"hostname": "https://example.test"}}}, "requires a hostname"),
        ({"plugins": {"redis": {"workers": 11}}}, "outside the supported range"),
        ({"plugins": {"redis": {"split_lanes": True, "workers": 2}}}, "workers must be 1"),
        ({"plugins": {"executor": {}, "redis": {}}}, "Plugin configured twice"),
    ],
)
def test_invalid_package_configuration_is_rejected(config, diagnostic):
    with pytest.raises(ValueError, match=diagnostic):
        resolve(config)


def test_conflicts_are_resolved_after_cli_can_disable_a_default():
    cfg = {'plugins': {'docker': {'enabled':True}, 'network': {'enabled':True,'name':'fixture'}}}
    with pytest.raises(ValueError,match='mutually exclusive'): planner.plan(cfg,[])
    assert planner.plan(cfg,['--without','docker'])['with_network'] == 1


@pytest.mark.parametrize("ttyd", [
    {"ttyd": {"bind": "127.0.0.2"}},
    {"plugins": {"ttyd": {"bind": "127.0.0.2"}}},
])
def test_dashboard_bind_inherits_legacy_ttyd_and_can_be_overridden(ttyd):
    assert planner.plan(ttyd, ['--with-executor'])['ORCAN_EXECUTOR_BIND'] == '127.0.0.2'
    configured = copy.deepcopy(ttyd)
    configured.setdefault('plugins', {})['redis'] = {'bind': '127.0.0.1'}
    result = planner.plan(configured, ['--with-redis'])
    assert result['ORCAN_EXECUTOR_BIND'] == '127.0.0.1'
    assert result['TTYD_BIND'] == '127.0.0.2'
    snapshot = json.loads(result['ORCAN_PLUGINS_JSON'])
    resumed = planner.plan(ttyd, ['--resume'], {'plugins': snapshot})
    assert resumed['ORCAN_EXECUTOR_BIND'] == '127.0.0.1'


def test_enabled_network_requires_a_name():
    with pytest.raises(ValueError,match='network name'):
        planner.plan({'plugins':{'network':{'enabled':True}}},[])


def test_resume_restores_the_resolved_plugins_without_credentials():
    selected = planner.plan({'plugins':{'redis':{'enabled':True,'workers':3}}},[])
    snapshot = json.loads(selected['ORCAN_PLUGINS_JSON'])
    resumed = planner.plan({'plugins':{'redis':{'enabled':False}}},['--resume'],{'plugins':snapshot})
    assert resumed['with_redis'] == 1
    assert resumed['ORCAN_EXECUTOR_WORKERS'] == 3
    assert 'ttyd_credential' not in snapshot


def test_auth_mode_is_transient_and_resume_requires_new_credential():
    selected = planner.plan({},['--web-terminal-auth','user:fixture-password'])
    assert 'fixture-password' not in selected['ORCAN_PLUGINS_JSON']
    with pytest.raises(ValueError,match='pass it again'):
        planner.plan({},['--resume'],{'plugins':json.loads(selected['ORCAN_PLUGINS_JSON']),'WITH_TTYD_AUTH':'1'})


def test_legacy_sections_supply_settings_but_do_not_enable_plugins():
    legacy = resolve({'executor':{'workers':4}, 'ttyd':{'host_port':17682}})
    assert legacy['redis']['workers'] == 4
    assert legacy['ttyd']['host_port'] == 17682
    assert legacy['redis']['enabled'] is False and legacy['ttyd']['enabled'] is False
    current = resolve({'executor':{'workers':4}, 'plugins':{'redis':{'workers':2}}})
    assert current['redis']['workers'] == 2


def test_plugin_settings_ui_groups_and_saves_selection_without_touching_workspaces(monkeypatch):
    wizard = load_script('settings-wizard.py')
    workspaces = [{'name':'keep','projects':[]}]
    cfg = {'workspaces':workspaces,'executor':{'workers':3},'ttyd':{'host_port':17682}}
    def answer(label, default=False):
        if label.startswith('Enable '): return '(redis)' in label or '(git)' in label
        return False
    monkeypatch.setattr(wizard,'ask_yes_no',answer)
    monkeypatch.setattr(wizard,'heading',lambda *args:None)
    assert wizard.edit_plugins(cfg)
    assert cfg['workspaces'] is workspaces
    assert cfg['plugins']['redis']['enabled'] is True
    assert cfg['plugins']['redis']['workers'] == 3
    assert cfg['plugins']['ttyd']['host_port'] == 17682
    assert 'executor' not in cfg and 'ttyd' not in cfg


def test_bundled_packages_include_runtime_and_documentation():
    root = Path(__file__).resolve().parents[2] / "plugins"
    entries = catalog(root)
    assert {entry["id"] for entry in entries} >= {
        "ssh", "git", "github", "gitlab", "docker", "network", "ttyd", "redis", "cockpit",
    }
    for entry in entries:
        package = root / entry['id']
        if 'host_command' in entry:
            assert (package/entry['host_command']).is_file()
        else:
            assert (package/'runtime.sh').is_file()
        assert 'Operating rules' in (package/'README.md').read_text()
        if 'compose' in entry: assert (package/entry['compose']).is_file()


def test_shared_schema_matches_package_fields():
    from orcan.plugin_registry import configuration_schema
    root = Path(__file__).resolve().parents[2]
    assert json.loads((root/'orcan.config.schema.json').read_text())['properties']['plugins'] == configuration_schema()


def test_host_plugin_is_excluded_from_startup_hooks():
    config = {'plugins': {'workspace-export': {'enabled': True}}}
    result = planner.plan(config, [])
    assert 'workspace-export' not in result['ORCAN_ACTIVE_PLUGINS'].split()
    assert json.loads(result['ORCAN_PLUGINS_JSON'])['workspace-export']['enabled']
    with pytest.raises(ValueError, match='not a startup plugin'):
        planner.plan(config, ['--with', 'workspace-export'])
    with pytest.raises(ValueError, match='Unknown settings'):
        resolve({'plugins': {'workspace-export': {'host_command': 'other.py'}}})


@pytest.mark.parametrize('startup_field', [{'flag': '--export-pretty'}, {'env': 'ORCAN_EXPORT_PRETTY'}])
def test_catalog_rejects_startup_fields_in_host_plugin(tmp_path, startup_field):
    root = Path(__file__).resolve().parents[2] / "plugins"
    package = tmp_path / 'workspace-export'
    package.mkdir()
    descriptor = json.loads((root / 'workspace-export/plugin.json').read_text())
    descriptor['fields']['pretty'].update(startup_field)
    (package / 'plugin.json').write_text(json.dumps(descriptor))
    (package / 'export_manifest.py').write_text('')
    with pytest.raises(ValueError, match='Invalid host command package'):
        catalog(tmp_path)


@pytest.mark.integration
def test_host_plugin_uses_saved_settings_without_starting_docker(tmp_path):
    root = Path(__file__).resolve().parents[2]
    config = tmp_path / 'orcan.config.json'
    config.write_text(json.dumps({'workspaces': [], 'workspaces_root': str(tmp_path / 'metadata')}))
    path = tmp_path / 'metadata' / 'demo' / '.manifest.json'
    path.parent.mkdir(parents=True)
    manifest = {'workspace': {'name': 'demo'}, 'projects': [{'name': 'demo-project'}]}
    path.write_text(json.dumps(manifest))
    guard = tmp_path / 'guard.sh'
    guard.write_text('docker() { echo DOCKER_RAN >&2; exit 99; }\n')
    env = {**os.environ, 'ORCAN_HOME': str(tmp_path), 'ORCAN_CONFIG_FILE': str(config),
           'ORCAN_DATA': str(tmp_path / 'data'), 'CONFIG': '', 'BASH_ENV': str(guard)}
    command = [str(root / 'bin/orcan'), 'plugins', 'run', 'workspace-export']

    def invoke(workspace):
        return subprocess.run([*command, workspace], cwd=root, env=env, capture_output=True, text=True)

    disabled = invoke('demo')
    assert disabled.returncode == 2 and 'orcan settings' in disabled.stderr
    tui = load_script('settings_tui.py')
    model = tui.SettingsModel(config)
    model.toggle_plugin('workspace-export')
    assert ('pretty', 'Indent JSON', 'True') in tui.detail_rows(model, 'plugin:workspace-export')
    assert model.save() == ['orcan sync']
    pretty = invoke('demo')
    assert pretty.returncode == 0, pretty.stderr
    assert pretty.stdout == json.dumps(manifest, indent=2) + '\n'

    saved = tui.SettingsModel(config)
    saved.set_plugin('workspace-export', 'pretty', False)
    saved.save()
    compact = invoke('demo')
    assert compact.returncode == 0, compact.stderr
    assert compact.stdout == json.dumps(manifest, separators=(',', ':')) + '\n'
    assert 'DOCKER_RAN' not in compact.stderr
    assert invoke('../demo').returncode == 2
    assert 'orcan sync' in invoke('missing').stderr
    (path.parent.parent / 'linked').symlink_to(path.parent, target_is_directory=True)
    assert invoke('linked').returncode == 2
    schema_filter = subprocess.run(
        [str(root / 'bin/orcan'), 'plugins', 'schema', '--plugin', 'workspace-export'],
        cwd=root, env=env, capture_output=True, text=True, check=False,
    )
    assert schema_filter.returncode == 2
    assert 'omit --plugin' in schema_filter.stderr


@pytest.mark.parametrize('name,updates', [
    ('ttyd', {'port':8080, 'host_port':8081, 'bind':'127.0.0.1', 'font_size':22, 'renderer':'canvas'}),
    ('redis', {'bind':'127.0.0.1', 'workers':1, 'max_running':2, 'max_pending':40, 'timeout_seconds':900, 'retention_seconds':7200}),
])
def test_package_editor_saves_fields_and_migrates_legacy_settings(monkeypatch, name, updates):
    wizard = load_script('settings-wizard.py')
    workspaces = [{'name':'preserved','projects':[]}]
    cfg = {'workspaces':workspaces, name if name == 'ttyd' else 'executor': {}}
    fields = next(entry['fields'] for entry in catalog() if entry['id'] == name)
    answers = {rule['label']:str(updates[key]) for key,rule in fields.items() if key in updates}
    monkeypatch.setattr(wizard, 'ask', lambda label, default: answers.get(label, default))
    monkeypatch.setattr(wizard, 'ask_yes_no', lambda label, default=False: f'({name})' in label if label.startswith('Enable ') else label.startswith('Configure '))
    assert wizard.edit_plugins(cfg)
    assert cfg['workspaces'] is workspaces
    assert cfg['plugins'][name].items() >= updates.items()
    assert 'executor' not in cfg and 'ttyd' not in cfg


def test_package_editor_rejects_invalid_field_and_preserves_previous_value(monkeypatch):
    wizard = load_script('settings-wizard.py')
    cfg = {'plugins':{'ttyd':{'enabled':True, 'port':8080}}}
    monkeypatch.setattr(wizard, 'ask', lambda label, default: 'invalid' if label == 'Port' else default)
    monkeypatch.setattr(wizard, 'ask_yes_no', lambda label, default=False: '(ttyd)' in label if label.startswith('Enable ') else label.startswith('Configure '))
    assert wizard.edit_plugins(cfg)
    assert cfg['plugins']['ttyd']['port'] == 8080


@pytest.mark.integration
def test_redis_compose_passes_all_resolved_settings_into_container(tmp_path):
    import os
    import shutil
    import subprocess

    if not shutil.which('docker'):
        pytest.skip('Docker Compose is unavailable')
    version = subprocess.run(['docker', 'compose', 'version'], check=False, capture_output=True)
    if version.returncode:
        pytest.skip('Docker Compose is unavailable')
    root = Path(__file__).resolve().parents[2]
    planner = load_script('plugin-plan.py')
    configured = {'plugins': {'redis': {
        'enabled': True, 'bind': '127.0.0.2', 'port': 18765,
        'workers': 2, 'max_running': 1, 'max_pending': 17,
        'log_limit_mb': 7, 'artifact_limit_mb': 8, 'detail_budget_mb': 9,
        'worktree_budget_mb': 1234, 'timeout_seconds': 91, 'retention_seconds': 125,
    }}}
    resolved = planner.plan(configured, [])
    base = tmp_path / 'base.yml'
    base.write_text('services:\n  orcan:\n    image: fixture\n')
    value = subprocess.run(
        ['docker', 'compose', '--env-file', '/dev/null', '-f', str(base),
         '-f', str(root / 'plugins/redis/compose.yml'),
         'config', '--format', 'json'],
        env={**os.environ, **{k: str(v) for k, v in resolved.items()}, 'TTYD_CREDENTIAL': ''},
        check=True, capture_output=True, text=True,
    )
    service = json.loads(value.stdout)['services']['orcan']
    port, = service['ports']
    assert (port['host_ip'], str(port['published']), port['target']) == ('127.0.0.2', '18765', 8765)
    container = service['environment']
    for entry in catalog():
        if entry['id'] == 'redis':
            for name, rule in entry['fields'].items():
                if name not in {'bind', 'port'}:
                    assert container[rule['env']] == str(resolved[rule['env']])



def test_legacy_worktree_budget_is_hidden_but_preserved_in_both_editors(tmp_path, monkeypatch):
    ui = load_script('settings_tui.py')
    wizard = load_script('settings-wizard.py')
    cfg = {'workspaces': [], 'plugins': {'redis': {'enabled': True, 'worktree_budget_mb': 1234}}}
    path = tmp_path / 'config.json'
    path.write_text(json.dumps(cfg))
    model = ui.SettingsModel(path)
    rows = ui.detail_rows(model, 'plugin:redis')
    assert 'worktree_budget_mb' not in [row[0] for row in rows]
    prompts = []
    def ask(label, default):
        prompts.append(label)
        return default
    monkeypatch.setattr(wizard, 'ask', ask)
    monkeypatch.setattr(wizard, 'ask_yes_no', lambda label, default=False:
                        '(redis)' in label if label.startswith('Enable ') else label.startswith('Configure '))
    assert wizard.edit_plugins(cfg)
    assert not any('worktree' in label.lower() for label in prompts)
    assert cfg['plugins']['redis']['worktree_budget_mb'] == 1234
    assert planner.plan(cfg, [])['ORCAN_EXECUTOR_WORKTREE_BUDGET_MB'] == 1234


def test_diagnostics_default_plan_and_explicit_overlap_refusal():
    off = planner.plan({}, [])
    assert off["ORCAN_DIAGNOSTICS_ENABLED"] == 0
    on = planner.plan({"plugins": {"diagnostics": {"enabled": True}}}, [])
    assert on["ORCAN_DIAGNOSTICS_ENABLED"] == 1
    assert on["ORCAN_DIAGNOSTICS_SAMPLE_INTERVAL"] == 30
    custom = planner.plan({"plugins": {"diagnostics": {
        "enabled": True, "sample_interval_seconds": 5,
    }}}, [])
    assert custom["ORCAN_DIAGNOSTICS_SAMPLE_INTERVAL"] == 5
    with pytest.raises(ValueError, match="sample_interval_seconds"):
        planner.plan({"plugins": {"diagnostics": {
            "enabled": True, "sample_interval_seconds": 4,
        }}}, [])
    assert {"plugin": "diagnostics", "bind": "127.0.0.1", "host": 8766, "container": 8766} in json.loads(
        on["ORCAN_PLUGIN_PORTS_JSON"]
    )
    with pytest.raises(ValueError, match="overlaps"):
        planner.plan({"plugins": {
            "diagnostics": {"enabled": True, "host_port": 8765},
            "redis": {"enabled": True, "bind": "0.0.0.0"},
        }}, [])
    with pytest.raises(ValueError, match="must be one of"):
        planner.plan({"plugins": {"diagnostics": {"enabled": True, "bind": "0.0.0.0"}}}, [])


@pytest.mark.integration
def test_diagnostics_default_and_named_namespaces_are_distinct(tmp_path):
    root = Path(__file__).resolve().parents[2]
    hook = root / "plugins/diagnostics/runtime.sh"
    names = []
    for selected in ("", "default", "example"):
        result = subprocess.run(
            ["bash", "-c", '''
                source "$1"
                docker() { echo 1; }
                orcan_host_python() { printf '%s\n' "$2"; }
                orcan_plugin_diagnostics_prepare
                printf '%s\n' "$ORCAN_DIAGNOSTICS_NAMESPACE"
            ''', "fixture", str(hook)],
            env=os.environ | {
                "ORCAN_NAMED_INSTANCE": selected,
                "ORCAN_DATA": str(tmp_path),
                "ORCAN_ROOT": str(root),
            },
            check=True, capture_output=True, text=True,
        )
        names.append(result.stdout.splitlines())
    assert names == [
        [str(tmp_path / "diagnostics/unnamed"), "unnamed"],
        [str(tmp_path / "diagnostics/named/default"), "named-default"],
        [str(tmp_path / "diagnostics/named/example"), "named-example"],
    ]
