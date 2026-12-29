"""Editable settings draft with explicit review, validation and guarded JSON save."""
from __future__ import annotations

import contextlib
import copy
import io
import runpy
from pathlib import Path

from config_io import ConfigSnapshot, dump_config, load_config
from defaults import PROCESS_DEFAULTS, RESOURCE_DEFAULTS, TMUX_DEFAULTS
from host_config import HOST_PATH_FIELDS, host_environment, host_paths
from orcan.image_profile import (
    AGENTS,
    PYTHONS,
    TOOLS,
    agent_entry,
    requirements,
    tool_entry,
)
from orcan.image_profile import resolve as image_profile
from orcan.plugin_registry import (
    catalog,
    change_selection,
    validate_field,
    validate_selection,
)
from orcan.plugin_registry import resolve as resolve_plugins
from orcan.review_settings import resolve_review
from orcan.storage_config import resolve as resolve_storage
from orcan.tmux_layout import NAMES_FIELD
from ownership_config import ownership_lists
from tool_config_mounts import resolve as resolve_tool_mounts


def validate_host(data, home):
    # Host validators print CLI diagnostics; keep a curses screen intact and
    # surface the same bounded message in its status row instead.
    diagnostic=io.StringIO()
    try:
        with contextlib.redirect_stderr(diagnostic):
            host_environment(data, home)
    except SystemExit as error:
        raise ValueError(diagnostic.getvalue().strip() or str(error)) from None


class SettingsModel:
    def __init__(self, path: Path, *, home: Path | None = None, snapshot: ConfigSnapshot | None = None):
        self.path = path.resolve()
        self.home = home if home is not None else self.path.parent
        if snapshot is None:
            snapshot = load_config(self.path)
        self.revision = snapshot.revision
        self.original = copy.deepcopy(dict(snapshot))
        self.data = copy.deepcopy(self.original)

    @property
    def dirty(self):
        return self.data != self.original

    def plugins(self):
        # Keep a renderable draft while related fields are edited one at a time.
        # Cross-field rules are enforced before the explicit save.
        if getattr(self, '_plugins_edited', False):
            return resolve_plugins({}) | copy.deepcopy(self.data['plugins'])
        return resolve_plugins(self.data)

    def _plugin_draft(self):
        if not getattr(self, '_plugins_edited', False):
            values = self.plugins()
            self.data['plugins'] = {entry['id']:values[entry['id']] for entry in catalog() if entry.get('configurable', True)}
            for key in ('executor','executor_port','ttyd'): self.data.pop(key,None)
            self._plugins_edited = True
        return self.data['plugins']

    def toggle_plugin(self, name):
        entry=next(entry for entry in catalog() if entry['id']==name)
        if not entry.get('configurable',True): raise ValueError('This interface is not a startup plugin')
        draft=self._plugin_draft()
        self.data['plugins'] = change_selection(draft, name, not draft[name]['enabled'])

    def set_plugin(self, name, key, value):
        entry=next(entry for entry in catalog() if entry['id']==name)
        checked=validate_field(name,key,value,entry['fields'][key])
        self._plugin_draft()[name][key]=checked

    def agents(self):
        return {entry['name']:entry for entry in (agent_entry(value) for value in self.data.get('build',{}).get('agents',[]))}

    def tools(self):
        if 'build' not in self.data: return set(TOOLS)
        return {value if isinstance(value,str) else value['name'] for value in self.data['build'].get('tools',[])}

    def _build_draft(self):
        if 'build' not in self.data:
            self.data['build']={'agents':[],'tools':sorted(TOOLS),'python':['3.13']}
        return self.data['build']

    def toggle_agent(self, name):
        if name not in AGENTS: raise ValueError('Unknown agent')
        entries=self._build_draft().setdefault('agents',[])
        exists=any((value if isinstance(value,str) else value['name'])==name for value in entries)
        if exists:
            self.data['build']['agents']=[value for value in entries if (value if isinstance(value,str) else value['name'])!=name]
        else: entries.append(name)

    def set_agent_version(self, name, version):
        entries=self._build_draft().setdefault('agents',[])
        for index,value in enumerate(entries):
            if (value if isinstance(value,str) else value['name'])==name:
                raw={'name':value} if isinstance(value,str) else copy.deepcopy(value)
                raw['version']=version
                agent_entry(raw)  # Preserve and validate any configured custom source.
                entries[index]=raw
                return
        raise ValueError('Enable the agent before editing its version')

    def toggle_tool(self, name):
        if name not in TOOLS: raise ValueError('Unknown toolchain')
        enabled=self.tools()
        build=self._build_draft()
        if name in enabled:
            build['tools']=[value for value in build.get('tools',[]) if (value if isinstance(value,str) else value['name'])!=name]
        else: build.setdefault('tools',[]).append(name)

    def set_tool_image(self, name, image):
        value = tool_entry({'name':name, 'image':image})
        if name not in self.tools(): raise ValueError('Enable the toolchain first')
        build = self._build_draft()
        build['tools'] = [value if (entry if isinstance(entry,str) else entry['name']) == name else entry
                          for entry in build['tools']]

    def requirements(self):
        # Drafts may temporarily contain no agent while the selection is edited.
        profile = {'agents':list(self.agents().values()),
                   'python':self.python_versions(), 'tools':[tool_entry(value) for value in self.data.get('build',{}).get('tools',sorted(TOOLS))]}
        plugins = self.plugins()
        return requirements(profile, [entry for entry in catalog() if plugins[entry['id']]['enabled']])

    def set_tool_version(self, name, version):
        value=tool_entry({'name':name,'version':version})
        if name not in self.tools(): raise ValueError('Enable the toolchain first')
        build=self._build_draft()
        build['tools']=[value if (entry if isinstance(entry,str) else entry['name'])==name else entry for entry in build['tools']]

    def python_versions(self):
        return self.data.get('build',{}).get('python',[] if 'build' in self.data else ['3.13'])

    def toggle_python(self, version):
        if version not in PYTHONS: raise ValueError('Unsupported Python version')
        selected=list(self.python_versions())
        if version in selected: selected.remove(version)
        else: selected.append(version)
        self._build_draft()['python']=selected

    def default_python(self, version):
        if version not in self.python_versions(): raise ValueError('Enable this Python version first')
        self._build_draft()['python']=[version]+[entry for entry in self.python_versions() if entry!=version]

    def set_resource(self, key, value):
        proposed=copy.deepcopy(self.data)
        if key == "performance_profile" and value == "normal" and key not in self.original:
            proposed.pop(key, None)
        elif key in ("image", "timezone", "performance_profile"):
            proposed[key] = value
        else: proposed.setdefault('resources',{})[key]=value
        validate_host(proposed,self.home)
        self.data=proposed

    def set_storage(self, key, value):
        proposed = copy.deepcopy(self.data)
        proposed['storage'] = resolve_storage(proposed.get('storage')) | {key: value}
        proposed['storage'] = resolve_storage(proposed['storage'])
        validate_host(proposed, self.home)
        self.data = proposed

    def paths(self, data=None):
        values = host_paths(self.data if data is None else data, self.home)
        return {key: values[env] for key, env in HOST_PATH_FIELDS.items()}

    def set_path(self, key, value):
        proposed = copy.deepcopy(self.data)
        if value:
            proposed[key] = str(Path(value).expanduser())
        else:
            proposed.pop(key, None)
        validate_host(proposed, self.home)
        self.data = proposed

    def replace_draft(self, data):
        for key in ("host_id", "container_id", "identity"):
            if data.get(key) != self.original.get(key):
                raise ValueError(f"{key} is assigned by Orcan during instance creation")
        workspaces = data.get("workspaces", [])
        if not isinstance(workspaces, list) or any(
            not isinstance(workspace, dict)
            or not isinstance(workspace.get("projects", []), list)
            or any(not isinstance(project, dict) for project in workspace.get("projects", []))
            for workspace in workspaces
        ):
            raise ValueError("workspaces and projects must be arrays of objects")
        validate_host(data, self.home)
        resolve_review(data)
        ownership_lists(data)
        self.data = dict(data)
        self._plugins_edited = False

    def set_tmux(self, key, value):
        if key == 'initial_windows' and (type(value) is not int or not 1 <= value <= 9):
            raise ValueError('Initial windows must be from 1 to 9')
        if key == NAMES_FIELD and value is None and key not in self.data.get('tmux', {}):
            return
        proposed=copy.deepcopy(self.data)
        layout = proposed.setdefault('tmux', {})
        if key == NAMES_FIELD and value is None:
            layout.pop(key, None)
        else:
            layout[key] = value
        validate_host(proposed,self.home)
        self.data=proposed

    def validate(self):
        validate_host(self.data,self.home)
        resolve_review(self.data)
        ownership_lists(self.data)
        validate_selection(self.plugins())
        if 'build' in self.data: image_profile(self.data)

    def exclusions(self):
        return ownership_lists(self.data)

    def edit_exclusion(self, field, index, value):
        entries = self.exclusions()[field].copy()
        if value is None:
            del entries[index]
        else:
            if index is not None and entries[index] == value:
                return
            if value in entries:
                raise ValueError("Already excluded")
            if not value.isprintable() or not value.strip():
                raise ValueError("Enter a non-empty exclusion without control characters")
            if field == "excluded_paths" and value.startswith("//"):
                raise ValueError("Use a single leading slash for an absolute host path")
            if index is None:
                entries.append(value)
            else:
                entries[index] = value
        policy = self.data.get("ownership", {}) | {field: entries}
        ownership_lists({"ownership": policy})
        self.data["ownership"] = policy

    def set_tool_config_mounts(self, value):
        resolve_tool_mounts(value)
        proposed = copy.deepcopy(self.data)
        proposed['tool_config_mounts'] = copy.deepcopy(value)
        validate_host(proposed, self.home)
        warnings = []
        if value:
            preview = runpy.run_path(str(Path(__file__).with_name('up-plan.py')))['preview']
            diagnostic = io.StringIO()
            try:
                with contextlib.redirect_stderr(diagnostic):
                    report = preview(self.path, self.home, [], draft=proposed)
            except SystemExit as error:
                raise ValueError(diagnostic.getvalue().strip() or str(error)) from None
            if issues := report.get('tool_mount_blockers'):
                raise ValueError('\n'.join(issues))
            warnings = report.get('warnings', [])
        self.data = proposed
        return warnings

    def _effective_config(self, data, plugins):
        effective = copy.deepcopy(data)
        effective['resources'] = RESOURCE_DEFAULTS | PROCESS_DEFAULTS | data.get('resources', {})
        effective['tmux'] = TMUX_DEFAULTS | data.get('tmux', {})
        effective['image'] = data.get('image', 'orcan:latest')
        effective['timezone'] = data.get('timezone', 'UTC')
        effective.setdefault('performance_profile', 'normal')
        effective['plugins'] = plugins
        effective['storage'] = resolve_storage(data.get('storage'))
        effective['tool_config_mounts'] = resolve_tool_mounts(data.get('tool_config_mounts', []))
        effective.update(self.paths(data))
        for legacy in ('executor', 'executor_port', 'ttyd'):
            effective.pop(legacy, None)
        return effective

    @property
    def effective_dirty(self):
        return self._effective_config(self.data, self.plugins()) != self._effective_config(self.original, resolve_plugins(self.original))

    @property
    def desktop_changed(self):
        return self.plugins()['desktop'] != resolve_plugins(self.original)['desktop']

    def next_actions(self):
        if not self.dirty: return []
        old = self._effective_config(self.original, resolve_plugins(self.original))
        new = self._effective_config(self.data, self.plugins())
        # Even representation-only saves change file freshness. Sync prepares
        # those files, but no build/startup action follows unchanged values.
        if old == new: return ['orcan sync']
        actions=['orcan sync']
        build_changed = new.get('build') != old.get('build')
        if build_changed: actions.append('orcan build')
        history_changed = new['tmux']['history_limit'] != old['tmux']['history_limit']
        startup_plugins_changed = any(
            new['plugins'][entry['id']] != old['plugins'][entry['id']]
            for entry in catalog() if 'host_command' not in entry
        )
        startup_changed = build_changed or history_changed or startup_plugins_changed or any(
            new.get(key) != old.get(key)
            for key in ('image', 'timezone', 'resources', 'workspaces', 'storage', 'tool_config_mounts', *HOST_PATH_FIELDS)
        )
        if startup_changed:
            actions += ['orcan up --plan', 'orcan up (after active background jobs finish)']
        return actions

    def application_notes(self):
        notes = ['Reviewing a draft; saving writes desired configuration only. Running state is not inspected.']
        if self.desktop_changed:
            notes = ['Save and sync applies the entire reviewed config, including normal workspace reconciliation. No build, start or recreation.']
        if self.data.get("performance_profile", "normal") != self.original.get("performance_profile", "normal"):
            notes.append("After sync, new managed builds use the selected performance profile. Running processes keep their settings.")
        if (TMUX_DEFAULTS | self.data.get('tmux', {})) != (TMUX_DEFAULTS | self.original.get('tmux', {})):
            notes.append('Tmux defaults changed; existing sessions are not restarted or reconfigured by saving.')
        if resolve_storage(self.data.get('storage')) != resolve_storage(self.original.get('storage')):
            notes.append('Storage changes need sync and container recreation after active jobs finish. Existing artifacts are not moved.')
        if self.paths() != self.paths(self.original):
            notes.append('Path changes can require container recreation. Move existing agent data or managed worktrees separately before applying new paths.')
        if resolve_tool_mounts(self.data.get('tool_config_mounts', [])) != resolve_tool_mounts(self.original.get('tool_config_mounts', [])):
            notes.append('Tool config mounts need Sync and container recreation. The bind hides any files already at its container destination.')
        if self.dirty and not self.effective_dirty:
            notes.append('Only explicit defaults or configuration layout changed; sync refreshes prepared files without build or startup.')
        elif self.next_actions() == ['orcan sync']:
            notes.append('No startup/image change in this draft; a container restart is not prescribed.')
        return notes

    def review(self):
        lines=[]
        if self.original.get("ownership") != self.data.get("ownership"):
            try:
                previous = ownership_lists(self.original)
            except ValueError:
                lines.append("Replace invalid ownership exclusions")
                previous = {"excluded_paths": [], "excluded_names": []}
            for field, entries in self.exclusions().items():
                label = "path" if field == "excluded_paths" else "name"
                for value in entries:
                    if value not in previous[field]:
                        lines.append(f"Exclude {label} from chown: {value!r}")
                for value in previous[field]:
                    if value not in entries:
                        lines.append(f"Remove chown {label} exclusion: {value!r}")
        old_mounts = resolve_tool_mounts(self.original.get('tool_config_mounts', []))
        new_mounts = resolve_tool_mounts(self.data.get('tool_config_mounts', []))
        if old_mounts != new_mounts:
            lines.append('Tool config mounts:')
            lines.extend(f'{item["source"]} → {item["target"]} ({item["access"]})' for item in new_mounts)
            if not new_mounts:
                lines.append('Remove all configured tool mounts')
        old_review = resolve_review(self.original)
        for key, value in resolve_review(self.data).items():
            if old_review.get(key) != value:
                lines.append(f'review.{key}: {old_review.get(key)!r} -> {value!r}')
        old_plugins=resolve_plugins(self.original)
        new_plugins=self.plugins()
        for entry in catalog():
            name=entry['id']
            for key,value in new_plugins[name].items():
                if old_plugins[name].get(key)!=value:
                    lines.append(f'plugins.{name}.{key}: {old_plugins[name].get(key)!r} -> {value!r}')
        if self.data.get('build')!=self.original.get('build'):
            agents=self.agents()
            lines.append('Image agents: '+(', '.join(name+'@'+entry['version'] for name,entry in agents.items()) or 'none selected'))
            lines.append('Project Python (first is default): '+(', '.join(self.python_versions()) or 'none; core runtimes remain'))
            lines.append('Image toolchains: '+(', '.join(entry['name']+'@'+entry.get('image',entry.get('version','')) for entry in self.requirements()['optional_toolchains']) or 'none'))
        for section,defaults in (('resources',RESOURCE_DEFAULTS | PROCESS_DEFAULTS),('tmux',TMUX_DEFAULTS | {NAMES_FIELD: None})):
            old=defaults | self.original.get(section,{})
            new=defaults | self.data.get(section,{})
            for key,value in new.items():
                if old.get(key)!=value:
                    lines.append(f'{section}.{key}: {old.get(key)!r} -> {value!r}')
                elif (key in self.original.get(section, {})) != (key in self.data.get(section, {})):
                    before = 'explicit' if key in self.original.get(section, {}) else 'default'
                    after = 'explicit' if key in self.data.get(section, {}) else 'default'
                    lines.append(f'{section}.{key}: {before} {value!r} -> {after} {value!r} (effective value unchanged)')
        old_storage=resolve_storage(self.original.get('storage'))
        for key,value in resolve_storage(self.data.get('storage')).items():
            if old_storage[key]!=value:
                lines.append(f'storage.{key}: {old_storage[key]!r} -> {value!r}')
        old_paths = self.paths(self.original)
        for key, value in self.paths().items():
            if old_paths[key] != value:
                lines.append(f'{key}: {old_paths[key]!r} -> {value!r}')
        if self.data.get("performance_profile") != self.original.get("performance_profile"):
            old = self.original.get("performance_profile", "normal")
            new = self.data.get("performance_profile", "normal")
            lines.append(f"Performance profile: {old} -> {new}")
        for key in ('image','timezone'):
            if self.original.get(key)!=self.data.get(key):lines.append(f'{key}: {self.original.get(key)!r} -> {self.data.get(key)!r}')
        for key in ('registry', 'cockpit', 'workspaces', '_comment'):
            if self.original.get(key) != self.data.get(key):
                lines.append(f'{key}: changed in the JSON draft')
        if self.dirty and not lines: lines.append('Configuration representation changed; effective settings are unchanged.' if not self.effective_dirty else 'Configuration changed; review the apply steps.')
        return lines

    def save(self):
        self.validate()
        actions=self.next_actions()
        dump_config(self.path,self.data,expected=self.revision)
        self.revision=self.path.read_bytes()
        self.original=copy.deepcopy(self.data)
        return actions
