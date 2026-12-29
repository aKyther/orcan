"""Settings drafts preserve custom image sources and require an explicit guarded save."""
from __future__ import annotations

import json

import pytest

from ._scripts_loader import load_script

# Imported through the UI module to exercise its standalone host import boundary.
tui=load_script('settings_tui.py')
SettingsModel=tui.SettingsModel


def make_model(tmp_path, **extra):
    path=tmp_path/'orcan.config.json'
    path.write_text(json.dumps({'workspaces':[{'name':'keep','projects':[]}],**extra}))
    return SettingsModel(path)


def test_draft_cancel_does_not_write_and_keeps_workspace_metadata(tmp_path):
    model=make_model(tmp_path,executor={'workers':3})
    original=model.path.read_bytes()
    model.toggle_plugin('redis')
    model.toggle_agent('codex')
    assert model.dirty
    assert model.path.read_bytes()==original
    assert model.data['workspaces']==model.original['workspaces']
    assert model.next_actions() == ['orcan sync', 'orcan build', 'orcan up --plan', 'orcan up (after active background jobs finish)']
    assert any('plugins.redis.enabled' in line for line in model.review())


def test_named_layout_hides_count_controls_and_restores_saved_fallback(tmp_path):
    fallback = {'initial_windows': 2, 'window_prefix': 'work', 'history_limit': 32000}
    model = make_model(tmp_path, tmux=fallback)
    names = ['assistant', 'coder', 'reviewer']
    model.set_tmux('initial_window_names', names)
    assert model.next_actions() == ['orcan sync']
    assert 'initial_windows' not in {row[0] for row in tui.detail_rows(model, 'tmux')}
    assert any('initial_window_names' in line for line in model.review())
    model.save()
    assert json.loads(model.path.read_text())['tmux'] == fallback | {'initial_window_names': names}
    model.set_tmux('initial_window_names', None)
    assert 'initial_windows' in {row[0] for row in tui.detail_rows(model, 'tmux')}
    model.save()
    assert json.loads(model.path.read_text())['tmux'] == fallback


@pytest.mark.parametrize('names', [[], ['x'] * 10, ['same', 'same'], [''], ['bad\nname'], [4], 'name'])
def test_invalid_tab_names_leave_settings_draft_intact(tmp_path, names):
    model = make_model(tmp_path)
    with pytest.raises(ValueError):
        model.set_tmux('initial_window_names', names)
    assert not model.dirty


def test_settings_edits_and_saves_dashboard_bind_independently(tmp_path):
    model = make_model(tmp_path, plugins={'ttyd': {'bind': '127.0.0.2'}})
    assert ('bind', 'Dashboard bind address', '127.0.0.2') in tui.detail_rows(model, 'plugin:redis')
    model.toggle_plugin('redis')
    model.set_plugin('redis', 'bind', '127.0.0.1')
    model.set_plugin('ttyd', 'bind', '127.0.0.3')
    model.save()

    saved = SettingsModel(model.path)
    assert saved.plugins()['redis']['bind'] == '127.0.0.1'
    assert saved.plugins()['redis']['enabled'] is True
    assert saved.plugins()['ttyd']['bind'] == '127.0.0.3'
    assert saved.plugins()['ttyd']['enabled'] is False


def test_explicit_save_migrates_plugin_settings_and_reports_build_steps(tmp_path):
    model=make_model(tmp_path,executor={'workers':3},ttyd={'host_port':17682})
    model.toggle_plugin('redis')
    model.toggle_agent('codex')
    actions=model.save()
    cfg=json.loads(model.path.read_text())
    assert cfg['plugins']['redis']['enabled'] is True
    assert cfg['plugins']['redis']['workers']==3
    assert cfg['plugins']['ttyd']['host_port']==17682
    assert cfg['build']['agents']==['codex']
    assert cfg['workspaces']==[{'name':'keep','projects':[]}]
    assert 'executor' not in cfg and 'ttyd' not in cfg
    assert actions == ['orcan sync', 'orcan build', 'orcan up --plan', 'orcan up (after active background jobs finish)']
    assert not model.dirty


def test_pinned_agents_and_custom_sources_survive_other_selections(tmp_path):
    source={'type':'npm','package':'@company/codex','registry':'https://npm.example.test'}
    entry={'name':'codex','version':'1.2.3','source':source}
    model=make_model(tmp_path,build={'agents':[entry],'tools':[{'name':'go','image':'golang:1.27-bookworm'}]})
    model.toggle_agent('claude')
    model.set_agent_version('claude','stable')
    model.toggle_tool('rust')
    model.save()
    assert model.data['build']['agents'][0]==entry
    assert model.data['build']['tools'][0]=={'name':'go','image':'golang:1.27-bookworm'}
    assert model.agents()['claude']['version']=='stable'


def test_rejects_empty_image_selection_and_invalid_runtime_settings(tmp_path):
    model=make_model(tmp_path,build={'agents':['codex'],'tools':[]})
    model.toggle_agent('codex')
    before=model.path.read_bytes()
    with pytest.raises(ValueError,match='at least one agent'):model.save()
    assert model.path.read_bytes()==before
    with pytest.raises(ValueError):model.set_tmux('initial_windows',99)
    with pytest.raises(ValueError):model.set_resource('cpus',-1)


def test_guarded_save_preserves_concurrent_workspace_edits(tmp_path):
    model=make_model(tmp_path)
    model.toggle_plugin('ssh')
    external={'workspaces':[{'name':'changed elsewhere','projects':[]}]}
    model.path.write_text(json.dumps(external))
    with pytest.raises(ValueError,match='changed'):model.save()
    assert json.loads(model.path.read_text())==external


def test_tui_lists_plugin_groups_agents_and_image_build_requirement(tmp_path):
    model=make_model(tmp_path,build={'agents':['codex'],'tools':[]})
    assert any('Access /' in row[1] for row in tui.rows(model,'plugins'))
    assert any('Services /' in row[1] for row in tui.rows(model,'plugins'))
    assert any('Interface /' in row[1] for row in tui.rows(model,'plugins'))
    assert ('agent:codex','[x] codex','latest') in tui.rows(model,'agents')
    model.toggle_agent('claude')
    assert model.next_actions() == ['orcan sync', 'orcan build', 'orcan up --plan', 'orcan up (after active background jobs finish)']


def test_review_and_display_do_not_emit_terminal_control_characters(tmp_path):
    model=make_model(tmp_path)
    model.set_plugin('ttyd','font_family','text\x1b[2J')
    assert '\x1b' not in tui.safe_text(model.review())


def test_related_plugin_fields_can_be_edited_before_final_validation(tmp_path):
    model=make_model(tmp_path,plugins={'redis':{'workers':3}})
    model.set_plugin('redis','split_lanes',True)
    assert model.plugins()['redis']['workers']==3
    assert tui.rows(model,'plugin:redis')
    with pytest.raises(ValueError):model.save()
    model.set_plugin('redis','workers',1)
    model.save()
    assert model.plugins()['redis']['split_lanes'] is True


def test_service_fields_appear_after_enable_and_help_preserves_draft(tmp_path):
    model=make_model(tmp_path,plugins={'ttyd':{'enabled':False,'host_port':17681}})
    original=model.path.read_bytes()
    assert [key for key,_,_ in tui.rows(model,'plugin:ttyd')]==['__enabled__','help:plugin:ttyd']
    model.toggle_plugin('ttyd')
    assert any(key=='host_port' and value=='17681' for key,_,value in tui.rows(model,'plugin:ttyd'))
    before=json.dumps(model.data,sort_keys=True)
    help_rows=tui.rows(model,'help:plugin:ttyd',45)
    assert all(key is None for key,_,_ in help_rows)
    assert 'Example JSON:' in ' '.join(label for _,label,_ in help_rows)
    assert json.dumps(model.data,sort_keys=True)==before
    assert model.path.read_bytes()==original
    assert tui.parent_page('help:plugin:ttyd')=='plugin:ttyd'
    assert tui.parent_page('plugin:ttyd')=='plugins'


def test_agent_choices_keep_build_guidance_in_help(tmp_path):
    model=make_model(tmp_path,build={'agents':['codex'],'tools':['gradle']})
    choices=tui.rows(model,'agents')
    assert all(key is not None for key,_,_ in choices)
    assert any(key=='tool:gradle' for key,_,_ in choices)
    assert any(key=='help:agents' for key,_,_ in choices)
    assert 'JDK is included' in ' '.join(label for _,label,_ in tui.rows(model,'help:agents'))
    assert not model.dirty


def test_new_window_defaults_apply_without_container_recreation(tmp_path):
    model = make_model(tmp_path)
    model.set_tmux('initial_windows', 2)
    assert model.next_actions() == ['orcan sync']
    assert any('existing sessions' in note for note in model.application_notes())


def test_history_limit_change_needs_startup_but_not_an_image_build(tmp_path):
    model = make_model(tmp_path)
    model.set_tmux('history_limit', 30000)
    assert model.next_actions() == [
        'orcan sync',
        'orcan up --plan',
        'orcan up (after active background jobs finish)',
    ]


def test_resource_change_plans_startup_but_not_an_image_build(tmp_path):
    model = make_model(tmp_path)
    model.set_resource('cpus', 4)
    assert 'orcan up --plan' in model.next_actions()
    assert 'orcan build' not in model.next_actions()
    assert any('resources.cpus: 2 -> 4' in line for line in model.review())


def test_review_has_visible_save_back_and_discard_actions(tmp_path):
    model = make_model(tmp_path)
    model.set_tmux('history_limit', 30000)
    entries = tui.rows(model, 'review', width=70)
    assert [entry[0] for entry in entries[:3]] == ['save', 'back', 'discard']
    assert entries[0][2] == 'Enter or s'


@pytest.mark.parametrize('field,value', [('cpus',2),('memory','4g'),('shm_size','512m'),('tmpfs_size','512m'),('nofile',65536),('nproc',65536)])
def test_explicit_resource_default_has_no_runtime_apply_actions(tmp_path, field, value):
    model = make_model(tmp_path)
    model.set_resource(field, value)
    assert model.dirty
    assert model.next_actions() == ['orcan sync']
    review = '\n'.join(model.review())
    assert f'resources.{field}' in review
    assert 'effective value unchanged' in review
    assert 'plugins section' not in review
    assert model.save() == ['orcan sync']
    assert json.loads(model.path.read_text())['resources'][field] == value


def test_plugin_layout_migration_does_not_prescribe_runtime_work(tmp_path):
    model = make_model(tmp_path,executor={'workers':3})
    model.set_plugin('redis','workers',3)
    assert model.dirty
    assert model.next_actions() == ['orcan sync']
    assert any('representation changed' in line for line in model.review())


def test_explicit_tmux_default_does_not_claim_session_defaults_changed(tmp_path):
    model = make_model(tmp_path)
    model.set_tmux('history_limit',20000)
    assert model.next_actions() == ['orcan sync']
    assert not any('Tmux defaults changed' in note for note in model.application_notes())


@pytest.mark.parametrize('field,value',[('image','orcan:latest'),('timezone','UTC')])
def test_explicit_top_level_defaults_do_not_require_runtime_work(tmp_path,field,value):
    model = make_model(tmp_path)
    model.set_resource(field,value)
    assert model.next_actions() == ['orcan sync']


def test_host_path_and_full_json_edits_share_the_reviewed_draft(tmp_path):
    model = make_model(tmp_path)
    original = model.path.read_bytes()
    folders = {key: tmp_path / key for key in ("data_root", "cache_root", "workspaces_root", "plugins_root")}
    for key, path in folders.items():
        model.set_path(key, str(path))
        assert model.paths()[key] == str(path)
        assert not path.exists()
    draft = dict(model.data, cockpit={"peek_chars": 256}, registry={"repository": "org/orcan"})
    model.replace_draft(draft)
    assert model.path.read_bytes() == original
    assert "orcan up --plan" in model.next_actions()
    assert "cockpit: changed in the JSON draft" in model.review()
    model.save()
    assert json.loads(model.path.read_text()) == draft


def test_settings_exclusions_reach_sync_without_extra_flags(tmp_path, monkeypatch):
    ownership = load_script("data-ownership.py")
    model = make_model(tmp_path)
    root = tmp_path / "data"
    root.mkdir()
    folder = root / "remote [1]"
    folder.mkdir()
    file = root / "file with spaces"
    file.touch()
    (root / "external-a").mkdir()
    (root / "sandbox").mkdir()
    (root / "regular").touch()
    model.edit_exclusion("excluded_names", None, "external*")
    model.edit_exclusion("excluded_paths", None, str(folder))
    model.edit_exclusion("excluded_paths", None, str(file))
    assert "ownership" not in json.loads(model.path.read_text())
    assert any("external*" in line for line in model.review())
    assert model.save() == ["orcan sync"]
    before = model.path.read_bytes()
    options = {"root": str(root), "managed_projects_root": str(root / "sandbox")}
    paths, names = ownership.ownership_policy(model.path, [], [], **options)
    changed = []
    monkeypatch.setattr(ownership.os, "chown", lambda path, *a, **kw: changed.append(path))
    assert ownership.update_ownership(str(root), 123456, 123456, paths, names)
    assert set(changed) == {str(root), str(root / "regular")}
    extra_paths, extra_names = ownership.ownership_policy(
        model.path, [str(file), "/one-off"], ["external*", "once?"], **options
    )
    assert set(extra_paths) == {*paths, "/one-off"}
    assert extra_names == ["external*", "once?"]
    assert model.path.read_bytes() == before


def test_settings_ownership_explicit_empty_and_removal(tmp_path):
    model = make_model(tmp_path)
    assert model.exclusions()["excluded_paths"] == ["$ORCAN_PROJECTS_ROOT"]
    model.edit_exclusion("excluded_paths", 0, None)
    assert any("Remove chown" in line for line in model.review())
    model.edit_exclusion("excluded_names", None, "other")
    model.edit_exclusion("excluded_names", 0, "project*")
    model.save()
    reopened = SettingsModel(model.path)
    assert reopened.exclusions() == {"excluded_paths": [], "excluded_names": ["project*"]}
    reopened.edit_exclusion("excluded_names", 0, None)
    reopened.save()
    assert json.loads(model.path.read_text())["ownership"] == {
        "excluded_names": [], "excluded_paths": [],
    }


@pytest.mark.parametrize("field,value", [
    ("excluded_names", "a/b"), ("excluded_names", "--bad"), ("excluded_names", ""),
    ("excluded_paths", "relative/path"), ("excluded_paths", "//remote"),
    ("excluded_paths", "$ORCAN_PROJECTS_ROOT"), ("excluded_paths", "/bad\npath"),
])
def test_bad_or_duplicate_exclusion_preserves_draft(tmp_path, field, value):
    model = make_model(tmp_path)
    with pytest.raises(ValueError):
        model.edit_exclusion(field, None, value)
    assert not model.dirty
