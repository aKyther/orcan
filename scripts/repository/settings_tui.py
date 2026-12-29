#!/usr/bin/env python3
"""Stdlib terminal settings UI. Edit a draft, review, then explicitly save JSON."""
from __future__ import annotations

import argparse
import curses
import json
import os
import shlex
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

from config_io import load_config
from context_tui import (
    _COLOR_DANGER,
    _COLOR_INFO,
    _COLOR_WARN,
    _init_curses_session,
)
from defaults import PROCESS_DEFAULTS, RESOURCE_DEFAULTS, TMUX_DEFAULTS
from host_config import host_paths
from orcan.image_profile import AGENTS, IMAGES, PYTHONS, TOOL_HELP, TOOLS
from orcan.performance import PROFILES
from orcan.plugin_registry import catalog
from orcan.review_settings import resolve_review
from orcan.storage_config import resolve as resolve_storage
from orcan.tmux_layout import NAMES_FIELD, ROLE_PRESET
from settings_model import SettingsModel
from settings_sync import sync_saved
from terminal_dialog import prompt_line as _prompt_line
from tool_config_mounts import CONFIG_ROOT
from tool_config_mounts import resolve as resolve_tool_mounts

REVIEW_FIELDS = {
    'client': 'Review client (claude or codex)',
    'claude_model': 'Claude model',
    'codex_model': 'Codex model',
    'max_rounds': 'Maximum rounds per cycle',
    'claude_budget_usd': 'Claude estimated USD per call',
    'max_questions': 'Maximum question replies per cycle',
    'max_diff_kib': 'Maximum patch per call (KiB)',
}


def safe_text(text):
    return ''.join(character if character.isprintable() else ' ' for character in str(text))


def guidance_rows(lines, width, *, spaced=False):
    result=[]
    for line in lines:
        if spaced and result:
            result.append((None, '', ''))
        for part in textwrap.wrap(safe_text(line), max(12, width-2), break_long_words=True, break_on_hyphens=False):
            result.append((None,part,''))
    return result


def detail_rows(model, page, width=100):
    if page=='plugins':
        values=model.plugins()
        return [(entry['id'],f"{entry['group'].capitalize()} / [{'x' if values[entry['id']]['enabled'] else ' '}] {entry['title']}",entry['id']+(' requires: '+', '.join(entry['requires']) if entry.get('requires') else '')+(' conflicts: '+', '.join(entry['conflicts']) if entry.get('conflicts') else '')) for entry in catalog() if entry.get('configurable',True)]
    if page.startswith('plugin:'):
        name=page.split(':',1)[1]
        entry=next(entry for entry in catalog() if entry['id']==name)
        values=model.plugins()[name]
        result=[('__enabled__','Enabled',str(values['enabled']))]
        for key,rule in entry['fields'].items():
            if rule.get("hidden"):
                continue
            result.append((key,rule['label'],str(values[key])))
            limits=[]
            if 'choices' in rule: limits.append('Choices: '+', '.join(map(str,rule['choices'])))
            if 'minimum' in rule: limits.append('Range: '+str(rule['minimum'])+' to '+str(rule['maximum']))
            result.extend(guidance_rows(([rule['help']] if rule.get('help') else [])+limits,width))
        result.extend(guidance_rows(['Settings: plugins.'+name+' in orcan.config.json','Copyable help/examples: orcan plugins help --plugin '+name]+entry.get('help',[])+['Example JSON: '+example for example in entry['examples']],width, spaced=name == 'ssh'))
        return result
    if page=='agents':
        agents=model.agents(); tools=model.tools()
        dependencies=model.requirements()
        effective={entry['name']:entry for entry in dependencies['optional_toolchains']}
        return [('agent:'+name,f"[{'x' if name in agents else ' '}] {name}",agents[name]['version'] if name in agents else 'not selected') for name in sorted(AGENTS)]+[('tool:'+name,f"[{'x' if name in tools else '+' if name in effective else ' '}] {name}",effective.get(name,{}).get('image',effective.get(name,{}).get('version','not selected'))) for name in sorted(TOOLS)]+[('python:'+version,f"[{'x' if version in model.python_versions() else ' '}] Python {version}",'default for projects' if model.python_versions()[:1]==[version] else 'optional project runtime') for version in PYTHONS]+[(None,'Required runtimes (included in base)',', '.join(sorted({dep for deps in dependencies['agents'].values() for dep in deps})))]+[(None,'Python dependencies','plugin Python lockfiles')]+guidance_rows([
            'Project tools: [x] direct selection, [+] required by another selected tool. Orcan core stays installed.',
            'Example Java/Gradle: choose gradle; JDK is included automatically. Kotlin, sbt, Go and Rust are not needed for this selection.',
            'build.gradle.kts uses the Kotlin DSL bundled with Gradle; a standalone Kotlin compiler is not required for that alone.',
            'If your projects do not use Go or Rust, leave them unselected to avoid installing their toolchains.',
            'Python: Space selects one or several project runtimes; Enter makes an enabled version the default. Internal service runtimes remain separate.',
            'Desktop changes offer Save and sync. Otherwise run sync after saving. Build for image changes, then up to start.',
            'Inspect build storage with orcan build --check-space. Low verified Docker free space warns; nothing is deleted.',
            'Inspect host image/cache usage with docker system df. --prune removes only dangling Orcan images; it does not clear BuildKit cache.',
            *[name+': '+TOOL_HELP[name] for name in sorted(TOOLS)]
        ],width)
    if page=='container':
        resources=RESOURCE_DEFAULTS | PROCESS_DEFAULTS | model.data.get('resources',{})
        profile = model.data.get("performance_profile", "normal")
        return [
            ("performance_profile", "Performance profile", str(profile).capitalize()),
            ("image", "Docker image", model.data.get("image", "orcan:latest")),
            ("timezone", "Timezone", model.data.get("timezone", "UTC")),
        ] + [
            (key, "Temporary /tmp size (RAM)" if key == "tmpfs_size"
             else key.replace("_", " ").capitalize(), str(value))
            for key, value in resources.items()
        ] + guidance_rows([
            "Space or Enter cycles Normal, Balanced and Interactive. Save and run orcan sync.",
            "Normal keeps defaults. Balanced sets minimum nice 5 and Interactive 10 for selected builds.",
            "Cargo defaults to two threads in Balanced and one in Interactive.",
            "Image: local Docker tag for Orcan. Image contents are selected in Agents and image.",
            "CPU and memory are shared by all processes and executor workers in this container, not assigned per worker.",
            "Memory accepts Docker sizes, for example 4g. shm_size and tmpfs_size are separate size limits.",
            "Changing container limits can recreate the container on the next up and interrupt attached sessions. Saving settings alone does not restart anything.",
        ], width)
    if page == 'paths':
        return [(key, key.replace('_', ' ').capitalize(), value) for key, value in model.paths().items()] + guidance_rows([
            'Clear a path to use its default. Paths point to directories on the host.',
            'Agent data and session history live under the data root.',
            'Review any mount changes before recreating the container. Saving paths does not move files.',
        ], width)
    if page=='storage':
        values=resolve_storage(model.data.get('storage'))
        return [('path','Artifact storage host path',values['path']),
                ('mount_path','Host mountpoint (empty = storage path)',values['mount_path']),
                ('require_mount','Require a mounted filesystem',str(values['require_mount'])),
                ('local','Use local artifact storage','Clear the external path; existing files are kept')]+guidance_rows([
                    'Optional host directory, including an existing SSHFS mount. Leave the path empty to keep artifacts local.',
                    'The same absolute path is bind-mounted read/write at startup. Orcan never mounts SSHFS or manages its keys.',
                    'For a subdirectory of SSHFS, set Host mountpoint to its actual mountpoint. This prevents fallback to a parent local filesystem.',
                    'Executor logs and artifacts use this storage. SQLite, locks, repositories and worktrees remain local.',
                    'ORCAN_SCRATCH_DIR is for large dumps and screenshots. /tmp stays a small RAM filesystem; change tmpfs_size under Resources.',
                    'Missing required mounts stop startup; no local fallback directory is created. Save, sync, then recreate after active jobs finish.'
                ],width)
    if page=='tmux':
        values = TMUX_DEFAULTS | model.data.get('tmux', {})
        names = values.get(NAMES_FIELD)
        fields = ('history_limit',) if names else TMUX_DEFAULTS
        return [
            ('count', 'Use count and prefix', 'Active' if not names else 'Restore the saved count and prefix'),
            ('preset', 'Use assistant, coder, reviewer', 'Built-in preset'),
            (NAMES_FIELD, 'Custom ordered names (JSON array)', json.dumps(names or list(ROLE_PRESET))),
            (None, 'Recognized names activate roles on supported agent launches.', ''),
            (None, 'Save and Sync for new workspace sessions.', ''),
        ] + [(key, key.replace('_', ' ').capitalize(), str(values[key])) for key in fields]
    if page == 'ownership':
        try:
            policy = model.exclusions()
        except ValueError as error:
            return guidance_rows([str(error), 'Fix via Edit all settings as JSON.'], width)
        result = [
            ('excluded_paths', 'Add absolute path', '--chown-exclude /data/remote mount'),
            ('excluded_names', 'Add name or glob', '--no-chown external*'),
        ]
        for field, entries in policy.items():
            label = 'Path' if field == 'excluded_paths' else 'Name or glob'
            for index, value in enumerate(entries):
                result.append((f'{field}:{index}', label, value))
        return result + guidance_rows([
            f"Only the data root and its contents are checked: {model.paths()['data_root']}",
            'Use host paths for files or folders. Name patterns match at any depth, without slashes.',
            '$ORCAN_PROJECTS_ROOT skips managed projects under the data root by default.',
            'Save, then run orcan sync. Command-line exclusions apply to one run only.',
        ], width)
    if page == 'tool-mounts':
        return [
            ('add', 'Add mount', 'Choose a host directory'),
            *((
                f'edit:{index}', f'Edit {entry["tool"]}',
                f'{entry["source"]} → {entry["target"]} ({mount_access_label(entry["access"])})',
            ) for index, entry in enumerate(resolve_tool_mounts(model.data.get('tool_config_mounts', [])))),
        ] + guidance_rows(['New mounts allow writes to host files. Choose Read-only to prevent writes through this mount.'], width)
    if page=='workspaces':
        workspaces=model.data.get('workspaces',[])
        return [('manage','Open workspace manager','Save or discard this draft first' if model.dirty else 'Workspace changes have their own review/save')]+[(None,ws.get('name','unnamed'),str(len(ws.get('projects',[])))+' projects') for ws in workspaces]
    if page=='review':
        actions = [('save', 'Save and sync reviewed settings' if model.desktop_changed else 'Save reviewed settings', 'Enter or s'),
                   ('back', 'Back to editing', 'Keep this draft'),
                   ('discard', 'Discard changes and close', 'Confirmation required')]
        return actions + [(None,line,'') for line in model.review()] + guidance_rows(model.application_notes(),width)
    if page == 'agent-review':
        values = resolve_review(model.data)
        return [(key, label, str(values[key])) for key, label in REVIEW_FIELDS.items()] + guidance_rows([
            'Each cycle starts with one round unless you explicitly request more.',
            'Limits apply to reviews started through orcan settings review.',
            'Question replies require explicit approval at start and each reply runs the client again.',
            'Claude estimates spend per call. Codex uses the call limits and timeout.',
        ], width)
    return []


def rows(model, page, width=100):
    """Keep setup choices short; full package guidance is a separate view."""
    if page.startswith('help:'):
        source = page.removeprefix('help:')
        return [(None, label, value) for _, label, value in detail_rows(model, source, width)]
    if page == 'home':
        return [
            ('workspaces', 'Workspaces and projects', 'Choose where you work'),
            ('agents', 'Agents and tools', 'Choose what is installed'),
            ('container', 'Resources', 'CPU, memory and container settings'),
            ('plugins', 'Optional services', 'Enable and configure integrations'),
            ('tmux', 'Terminal layout', 'Windows and history'),
            ('storage', 'Artifact storage', 'Host path, SSHFS and large temporary files'),
            ('paths', 'Host paths', 'Data, cache, workspaces, sandbox and plugins'),
            ('tool-mounts', 'Tool config mounts', 'Use existing host tool directories'),
            ('ownership', 'Sync ownership exclusions', 'Skip paths or names during chown'),
            ('json', 'Edit all settings as JSON', 'Open a temporary draft in your editor'),
            ('review', 'Review and save', 'Changes and next steps'),
            ('reload', 'Reload configuration', 'Discard this draft'),
            ('agent-review', 'Agent review', 'Client, models and round limit'),
        ]
    result = detail_rows(model, page, width)
    if page.startswith('plugin:'):
        name = page.split(':', 1)[1]
        editable = [row for row in result if row[0] is not None]
        # Disabled services retain their configured values without displaying a form.
        if not model.plugins()[name]['enabled']:
            editable = editable[:1]
        return editable + [('help:' + page, 'Setup help and examples', 'Open details')]
    if page == 'agents':
        return [row for row in result if row[0] is not None] + [
            ('help:agents', 'Tool descriptions and build help', 'Open details')]
    return result


def parent_page(page):
    if page.startswith('help:'):
        return page.removeprefix('help:')
    return 'plugins' if page.startswith('plugin:') else 'home'


def confirm(screen,label):
    answer=_prompt_line(screen,label+' [y/N]','')
    return answer is not None and answer.lower() in ('y','yes')


def section_title(page, titles):
    if page.startswith('help:'):
        return section_title(parent_page(page), titles) + ' / Help'
    if page.startswith('plugin:'):
        name = page.removeprefix('plugin:')
        entry = next(entry for entry in catalog() if entry['id'] == name)
        return titles['plugins'] + ' / ' + entry['title']
    return titles.get(page, page)


def row_group(page, key, label):
    if page == 'home':
        return {
            'workspaces': 'Environment', 'tmux': 'Host and terminal',
            'json': 'Configuration draft',
        }.get(key)
    if page == 'agents' and key and not key.startswith('help:'):
        return {'agent': 'Clients', 'tool': 'Toolchains', 'python': 'Python runtimes'}[key.split(':')[0]]
    if page == 'plugins':
        return label.partition(' / ')[0]
    if page == 'paths':
        return {
            'data_root': 'Data and cache',
            'projects_root': 'Projects and workspaces',
            'runtime_root': 'Runtime and integrations',
            None: 'Path guidance',
        }.get(key)
    if page == 'storage':
        return {'path': 'Host mount', 'local': 'Local storage', None: 'Storage guidance'}.get(key)
    if page == 'plugin:ssh':
        return {'__enabled__': 'SSH forwarding', 'help:plugin:ssh': 'Host setup'}.get(key)
    return None


def draw(screen, model, page, selected, message, top, *, form_rows=None):
    screen.erase()
    height, width = screen.getmaxyx()
    columns = max(1, width - 1)
    color = curses.color_pair if curses.has_colors() else lambda _: 0
    accent = color(_COLOR_INFO)
    warning = color(_COLOR_WARN)
    danger = color(_COLOR_DANGER)

    def text(row, column, value, attr=0):
        if 0 <= row < height and column < columns:
            try:
                screen.addnstr(row, column, safe_text(value), columns - column, attr)
            except curses.error:
                pass

    titles = {key: label for key, label, _ in rows(model, 'home')}
    titles['home'] = 'Overview'
    title = 'Orcan settings / ' + section_title(page, titles)
    status = 'unsaved' if model.dirty else 'Saved'
    status_column = max(0, columns - len(status))
    text(0, 0, title[:max(0, status_column - 2)], curses.A_BOLD | accent)
    text(0, status_column, status, curses.A_BOLD | warning if model.dirty else curses.A_DIM)

    subtitle = str(model.path)
    keys = 'Enter Open   r Review   s Review/save   q Exit'
    if page == 'agents':
        subtitle = 'Image contents only. Save, sync, then build to apply image changes.'
    elif page == 'container':
        subtitle = "Space or Enter cycles performance profiles for new project builds."
    elif page == 'paths':
        subtitle = 'Directories on the host. Clear a value to restore its default.'
    elif page == 'storage':
        subtitle = 'Choose where Orcan writes artifacts and large temporary files.'
    if page == 'review':
        subtitle = 'Next: ' + (' → '.join(model.next_actions()) or 'no runtime action')
        keys = 'Enter Select   s Save   Esc Back   q Exit'
    elif page == 'ownership':
        subtitle = 'Skip ownership changes on every sync for this instance.'
        keys = 'Enter Add/edit   d Remove   Esc Back   r Review   s Review/save'
    elif page.startswith('help:'):
        keys = '↑/↓ Scroll   Esc Back   q Exit'
    elif page in ('agents', 'plugins') or page.startswith('plugin:'):
        keys = 'Enter Open/edit   Space Toggle   Esc Back   r Review   s Review/save'
    elif page != 'home':
        keys = 'Enter Open/edit   Esc Back   r Review   s Review/save'
    if form_rows is not None:
        subtitle = 'Changes apply to the Settings draft.'
        keys = '↑/↓ Move   Enter Select or toggle access   Esc Cancel'
    text(1, 0, subtitle, curses.A_DIM)
    text(2, 0, '─' * columns, accent)

    items = rows(model, page, max(12, columns - 2)) if form_rows is None else form_rows
    selected = max(0, min(selected, len(items) - 1))
    lines = []
    selected_start = selected_end = 0
    previous_group = None
    indent = min(3, columns - 1)
    value_column = min(46, max(28, columns // 2))
    for index, (key, label, value) in enumerate(items):
        group = row_group(page, key, label)
        if group and group != previous_group:
            if lines:
                lines.append((False, [(0, '', 0)]))
            lines.append((False, [(0, group, curses.A_BOLD | accent)]))
        if group:
            previous_group = group
        if page == 'plugins':
            state, _, name = label.partition(' / ')[2].partition('] ')
            label = name
            status = 'On' if state == '[x' else 'Off'
            value = f'{status} · {value}'

        active = index == selected and (key is not None or not page.startswith('help:'))
        marker = '›' if active else ' '
        label = safe_text(label)
        value = safe_text(value)
        label_style = curses.A_BOLD if key is not None else 0
        is_path = page == 'paths' or (page == 'storage' and key in ('path', 'mount_path'))
        if is_path and not value:
            value = '(unset)'
        value_style = 0 if active else accent if is_path else curses.A_DIM
        start = len(lines)
        if value and columns >= 76 and indent + len(label) < value_column - 1:
            wrapped = textwrap.wrap(value, columns - value_column, break_on_hyphens=not is_path)
            lines.append((active, [(0, marker, 0), (indent, label, label_style),
                                   (value_column, wrapped[0] if wrapped else '', value_style)]))
            lines.extend((active, [(value_column, part, value_style)]) for part in wrapped[1:])
        else:
            label_lines = textwrap.wrap(label, max(1, columns - indent)) or ['']
            lines.append((active, [(0, marker, 0), (indent, label_lines[0], label_style)]))
            lines.extend((active, [(indent, part, label_style)]) for part in label_lines[1:])
            inset = min(indent + 2, columns - 1)
            lines.extend((active, [(inset, part, value_style)])
                         for part in textwrap.wrap(value, max(1, columns - inset),
                                                   break_on_hyphens=not is_path))
        if index == selected:
            selected_start, selected_end = start, len(lines)

    visible = max(1, height - 6)
    top = max(0, min(top, len(lines) - visible, selected_start))
    if selected_end > top + visible:
        top = min(selected_start, selected_end - visible)
    for row, (active, segments) in enumerate(lines[top:top + visible], start=3):
        focus = curses.A_REVERSE | accent if active else 0
        if active:
            text(row, 0, ' ' * columns, focus)
        for column, value, style in segments:
            text(row, column, value, style | focus)
    text(height - 3, 0, '─' * columns, accent)
    status_line = message
    if not status_line and len(lines) > visible:
        status_line = f'Rows {top + 1}–{min(top + visible, len(lines))} of {len(lines)}'
    text(height - 2, 0, status_line, (curses.A_BOLD | danger) if message else curses.A_DIM)
    text(height - 1, 0, keys, curses.A_BOLD)
    screen.refresh()
    return selected, items, top


def edit_json_draft(screen, model):
    editor = shlex.split(os.environ.get("VISUAL") or os.environ.get("EDITOR") or "vi")
    with tempfile.TemporaryDirectory(prefix="orcan-settings-") as directory:
        path = Path(directory) / "orcan.config.json"
        path.write_text(json.dumps(model.data, indent=2) + "\n", encoding="utf-8")
        curses.def_prog_mode()
        curses.endwin()
        try:
            result = subprocess.run([*editor, str(path)], check=False)
        finally:
            curses.reset_prog_mode()
            screen.clear()
        if result.returncode:
            raise ValueError("Editor exited unsuccessfully. The draft was kept.")
        model.replace_draft(load_config(path))


def mount_access_label(access):
    return 'Read/write' if access == 'rw' else 'Read-only'


def edit_tool_mount(screen, model, index=None):
    mounts = model.data.get('tool_config_mounts', [])
    entry = (
        mounts[index].copy() if index is not None
        else {'source': '', 'tool': '', 'access': 'rw'}
    )
    title = 'Edit tool config mount' if index is not None else 'Add tool config mount'
    suggest_name = index is None
    selected = top = 0
    error = ''
    while True:
        access = entry.get('access', 'ro')
        fields = [
            ('source', 'Host directory', entry['source'] or 'e.g. ~/.config/polarion'),
            ('tool', 'Tool name', entry['tool']),
            ('access', 'Access', mount_access_label(access)),
            ('apply', 'Apply to draft', ''),
        ]
        if index is not None:
            fields.append(('remove', 'Remove mount', ''))
        fields.append(('cancel', 'Cancel', 'Keep the previous draft'))
        fields.append((None, 'Container destination', f'{CONFIG_ROOT}/{entry["tool"] or "<tool>"}'))
        first_error = len(fields)
        if error:
            fields.extend(guidance_rows(error.splitlines(), screen.getmaxyx()[1] - 4))
        selected, _, top = draw(screen, model, title, selected, '', top, form_rows=fields)
        try:
            key = screen.get_wch()
        except curses.error:
            continue
        except KeyboardInterrupt:
            return
        if key in ('\x1b', curses.KEY_LEFT, 'q'):
            return
        if key in (curses.KEY_DOWN, 'j'):
            selected = min(len(fields) - 1, selected + 1)
        elif key in (curses.KEY_UP, 'k'):
            selected = max(0, selected - 1)
        elif key in ('\n', '\r', curses.KEY_ENTER, ' '):
            field, label, _ = fields[selected]
            if field == 'cancel':
                return
            if field in ('source', 'tool'):
                value = _prompt_line(screen, label, entry[field], exact=field == 'source')
                if value is not None:
                    entry[field] = value
                    if field == 'tool':
                        suggest_name = False
                    elif suggest_name:
                        entry['tool'] = Path(value.removeprefix('~/')).name
            elif field == 'access':
                if access == 'ro':
                    entry['access'] = 'rw'
                elif index is None or 'access' in mounts[index]:
                    entry['access'] = 'ro'
                else:
                    entry.pop('access')
            elif field in ('apply', 'remove'):
                proposed = mounts.copy()
                if field == 'remove':
                    if not confirm(screen, f'Remove {mounts[index]["tool"]} from the draft?'):
                        continue
                    proposed.pop(index)
                elif index is None:
                    proposed.append(entry)
                else:
                    proposed[index] = entry
                try:
                    model.set_tool_config_mounts(proposed)
                except (TypeError, ValueError, OSError, SystemExit) as exc:
                    error = f'Validation error: {exc}'
                    selected = first_error
                else:
                    return


def run_screen(screen,model):
    _init_curses_session()
    try:curses.curs_set(0)
    except curses.error:pass
    screen.keypad(True)
    page='home'; selected=0; message=''
    positions = {}
    scroll = {}
    review_from = 'home'
    while True:
        selected, items, scroll[page] = draw(screen, model, page, selected, message, scroll.get(page, 0))
        positions[page] = selected
        try:key=screen.get_wch()
        except curses.error:continue
        if key==curses.KEY_RESIZE:continue
        if key in (curses.KEY_DOWN,'j'):selected=min(max(0,len(items)-1),selected+1);continue
        if key in (curses.KEY_UP,'k'):selected=max(0,selected-1);continue
        if key in ('q','\x03'):
            if not model.dirty or confirm(screen,'Discard unsaved changes?'):return 'cancel',[]
            continue
        if key in ('\x1b',curses.KEY_LEFT):
            page = review_from if page == 'review' else parent_page(page)
            selected = positions.get(page, 0)
            message = ''
            continue
        if key == 'r' or (key == 's' and page != 'review'):
            if page != 'review':
                review_from = page
            page, selected, message = 'review', 0, ''
            continue
        save_selected = (
            page == 'review' and key in ('\n','\r',curses.KEY_ENTER,' ')
            and items and items[selected][0] == 'save'
        )
        if key=='s' or save_selected:
            if not model.dirty:message='No changes to save.';continue
            try:
                model.validate()
                sync = model.desktop_changed
                prompt = 'Save and sync all reviewed settings now?' if sync else 'Save the reviewed settings?'
                if confirm(screen, prompt):
                    return ('sync' if sync else 'saved'), model.save()
            except (ValueError,OSError,SystemExit) as error:message=str(error)
            continue
        if page == 'ownership' and key == 'd' and items:
            target, _, value = items[selected]
            if target and ':' in target and confirm(screen, f'Remove exclusion {value!r}?'):
                field, index = target.split(':')
                model.edit_exclusion(field, int(index), None)
                message = 'Exclusion removed from draft.'
                selected = max(0, selected - 1)
            continue
        if key not in (' ','\n','\r',curses.KEY_ENTER,'e') or not items:continue
        item=items[selected][0]
        if item is None:continue
        try:
            if page == 'review':
                if item == 'back':
                    page, selected, message = review_from, positions.get(review_from, 0), ''
                    continue
                if item == 'discard':
                    if not model.dirty or confirm(screen,'Discard unsaved changes?'): return 'cancel',[]
                    continue
            if item.startswith('help:'):
                page=item;selected=0;message='';continue
            if page=='home':
                if item == 'json':
                    edit_json_draft(screen, model)
                    continue
                if item=='reload':
                    if not model.dirty or confirm(screen,'Discard this draft and reload?'): return 'reload',[]
                    continue
                if item == 'review':
                    review_from = page
                page, selected, message = item, 0, ''
                continue
            if page=='plugins':
                if key==' ':model.toggle_plugin(item)
                else:page='plugin:'+item;selected=0
            elif page.startswith('plugin:'):
                name=page.split(':',1)[1]
                if item=='__enabled__':
                    model.toggle_plugin(name)
                    continue
                rule=next(entry for entry in catalog() if entry['id']==name)['fields'][item]
                current=model.plugins()[name][item]
                if rule['type']=='boolean':model.set_plugin(name,item,not current)
                else:
                    value=_prompt_line(screen,rule['label'],str(current))
                    if value is not None:model.set_plugin(name,item,int(value) if rule['type']=='integer' else value)
            elif page=='agents':
                kind,name=item.split(':',1)
                if kind=='tool':
                    if key==' ' or name not in model.tools(): model.toggle_tool(name)
                    else:
                        current=next(entry.get('image',entry.get('version','')) for entry in model.requirements()['optional_toolchains'] if entry['name']==name)
                        value=_prompt_line(screen,('Source image for ' if name in IMAGES else 'Version for ')+name,current)
                        if value is not None:
                            if name in IMAGES:model.set_tool_image(name,value)
                            else:model.set_tool_version(name,value)
                elif kind=='python':
                    if key==' ' or name not in model.python_versions():model.toggle_python(name)
                    else:model.default_python(name)
                elif key==' ' or name not in model.agents():model.toggle_agent(name)
                else:
                    value=_prompt_line(screen,'Version for '+name,model.agents()[name]['version'])
                    if value is not None:model.set_agent_version(name,value)
            elif page == 'paths':
                value = _prompt_line(screen, items[selected][1], items[selected][2])
                if value is not None:
                    model.set_path(item, value.strip())
            elif page=='storage':
                values=resolve_storage(model.data.get('storage'))
                if item=='local':model.set_storage('path','')
                elif item=='require_mount':model.set_storage(item,not values[item])
                else:
                    value=_prompt_line(screen,items[selected][1],values[item])
                    if value is not None:model.set_storage(item,value.strip())
            elif page == 'agent-review':
                current = resolve_review(model.data)
                value = _prompt_line(screen, items[selected][1], str(current[item]))
                if value is not None:
                    value = value.strip()
                    if item in ('max_rounds', 'max_questions', 'max_diff_kib'):
                        value = int(value)
                    elif item == 'claude_budget_usd':
                        value = float(value)
                    proposed = model.data.get('review', {}) | {item: value}
                    resolve_review({'review': proposed})
                    model.data['review'] = proposed
            elif page == 'ownership':
                field, _, number = item.partition(':')
                index = int(number) if number else None
                label = (
                    'Absolute host path or $ORCAN_PROJECTS_ROOT'
                    if field == 'excluded_paths' else 'Name or glob without slashes'
                )
                initial = '' if index is None else model.exclusions()[field][index]
                value = _prompt_line(screen, label, initial, exact=True)
                if value is not None:
                    model.edit_exclusion(field, index, value)
                message = ''
            elif page == 'tool-mounts':
                edit_tool_mount(screen, model, None if item == 'add' else int(item.split(':')[1]))
                message = ''
            elif page == 'tmux' and item in ('count', 'preset'):
                model.set_tmux(NAMES_FIELD, list(ROLE_PRESET) if item == 'preset' else None)
            elif page == "container" and item == "performance_profile":
                choices = tuple(PROFILES)
                current = model.data.get(item, "normal")
                index = choices.index(current) if current in choices else -1
                model.set_resource(item, choices[(index + 1) % len(choices)])
            elif page in ('container','tmux'):
                current=items[selected][2]
                value=_prompt_line(screen,items[selected][1],current)
                if value is not None:
                    if page=='tmux':
                        if item == NAMES_FIELD:
                            value = json.loads(value)
                            if value is None:
                                raise ValueError('Enter an ordered list or choose Use count and prefix.')
                        elif item in ('initial_windows', 'history_limit'):
                            value = int(value)
                        model.set_tmux(item, value)
                    else:model.set_resource(item,float(value) if item=='cpus' else int(value) if item in PROCESS_DEFAULTS else value)
            elif page=='workspaces' and item=='manage':
                if model.dirty:message='Save or discard this settings draft before opening the workspace manager.'
                else:return 'workspaces',[]
        except (TypeError,ValueError,OSError,SystemExit) as error:message=str(error)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True)
    args=parser.parse_args()
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit('orcan settings needs a terminal; use --cli for the sequential wizard')
    while True:
        home = os.environ.get('ORCAN_HOME')
        model=SettingsModel(args.config, home=Path(home) if home else None)
        try:action,steps=curses.wrapper(run_screen,model)
        except KeyboardInterrupt:action,steps='cancel',[]
        if action=='reload': continue
        if action=='workspaces':
            subprocess.run(
                [sys.executable, str(Path(__file__).with_name('context_tui.py')), '--config', str(model.path)],
                env=os.environ | host_paths(model.original, model.home),
                check=False,
            )
            continue
        if action == 'sync':
            print('Saved '+str(model.path), flush=True)
            sync_saved(model.path)
            for step in steps:
                if step != 'orcan sync':
                    print('Next: '+step)
        elif action=='saved':
            print('Saved '+str(model.path))
            print('Desired configuration saved; running state was not changed or checked.')
            for step in steps:print('Next: '+step)
        else:print('Settings closed without saving.')
        return


if __name__=='__main__':
    try:main()
    except (TypeError,ValueError,OSError,curses.error) as error:raise SystemExit('orcan: '+str(error)) from None
