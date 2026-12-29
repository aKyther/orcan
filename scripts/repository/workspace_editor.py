"""Vertical terminal workspace editor with an explicit in-memory draft."""
from __future__ import annotations

import curses
import textwrap
from pathlib import Path

from context_selection import scan_dirs
from context_tui import _COLOR_INFO, _COLOR_WARN
from git_worktrees import is_git_repo, suggest_worktree_branch
from workspace_draft import WorkspaceDraft


def _text(value):
    return ''.join(c if c.isprintable() else ' ' for c in str(value))


def frame(screen, title, subtitle, items, cursor, message='', *,
          hint='↑/↓ Move   Enter Select   Esc Back', footer=None, dirty=None):
    """One column, with the selected action explained below the list."""
    screen.erase()
    height, width = screen.getmaxyx()
    columns = max(1, width - 1)
    try:
        accent = curses.color_pair(_COLOR_INFO)
        warning = curses.color_pair(_COLOR_WARN)
    except curses.error:
        accent = warning = 0

    def put(row, value, attr=0, column=0):
        if 0 <= row < height and column < columns:
            try:
                screen.addnstr(row, column, _text(value), columns - column, attr)
            except curses.error:
                pass

    status = 'Unsaved changes' if dirty else 'Saved'
    if dirty is not None and columns >= 36:
        status_column = columns - len(status)
        put(0, title[:status_column - 2], curses.A_BOLD | accent)
        put(0, status, curses.A_BOLD | warning if dirty else curses.A_DIM, status_column)
    else:
        put(0, title, curses.A_BOLD | accent)
        if dirty is not None:
            subtitle = status
    put(1, subtitle, curses.A_DIM)
    put(2, '─' * columns, accent)

    detail = _text(items[cursor][2]) if items else ''
    # Give long paths and action descriptions a second line when space allows.
    list_top = 4 if height >= 12 else 3
    status_row = height - 2
    detail_budget = max(0, min(2, status_row - list_top - 2))
    detail_lines = textwrap.wrap(detail, columns)[:detail_budget]
    detail_top = status_row - len(detail_lines)
    visible = max(0, detail_top - list_top - 1)
    start = cursor
    leading_gap = False
    # Walk back only far enough to fill this viewport, including heading gaps.
    spare = visible - 1
    while start > 0 and spare > 0:
        key, label, _ = items[start]
        if key is None and label.isupper():
            spare -= 1
            if not spare:
                leading_gap = True
                break
        start -= 1
        spare -= 1

    row = list_top
    for index in range(start, min(len(items), start + visible)):
        key, label, _ = items[index]
        heading = key is None and label.isupper()
        if heading and index and (index > start or leading_gap):
            put(row, '')
            row += 1
        if row >= list_top + visible:
            break
        if key is not None and index == cursor:
            put(row, ('›  ' + label).ljust(columns), curses.A_REVERSE | accent)
        elif heading:
            put(row, '   ── ' + label, curses.A_BOLD | accent)
        else:
            put(row, '   ' + label, curses.A_DIM if key is None else 0)
        row += 1
    if visible:
        put(detail_top - 1, '─' * columns, accent)
    for row, line in enumerate(detail_lines, start=detail_top):
        put(row, line)
    put(status_row, message or footer or '', curses.A_BOLD | accent if message else curses.A_DIM)
    put(height - 1, hint, curses.A_BOLD)
    screen.refresh()


def move(items, cursor, delta):
    candidate = cursor + delta
    while 0 <= candidate < len(items):
        if items[candidate][0] is not None:
            return candidate
        candidate += delta
    return cursor


def choose(screen, title, items, subtitle='', *, folders=False):
    cursor = next((i for i, row in enumerate(items) if row[0] is not None), 0)
    while True:
        frame(screen, title, subtitle, items, cursor)
        key = screen.getch()
        if key in (27, ord('q')):
            return None
        if folders and key == curses.KEY_LEFT:
            return 'up'
        if folders and key == curses.KEY_RIGHT:
            if isinstance(items[cursor][0], Path):
                return items[cursor][0]
            continue
        if key in (curses.KEY_DOWN, ord('j')):
            cursor = move(items, cursor, 1)
        elif key in (curses.KEY_UP, ord('k')):
            cursor = move(items, cursor, -1)
        elif key in (10, 13, curses.KEY_ENTER):
            return items[cursor][0]


def browse_folder(screen, current):
    current = current.expanduser().resolve()
    while True:
        try:
            children = sorted((p for p in current.iterdir() if p.is_dir() and not p.name.startswith('.')), key=lambda p: p.name.lower())
            message = ''
        except OSError as error:
            children = []
            message = str(error)
        items = [('select', 'Use this folder', 'Select ' + str(current)),
                 ('up', '.. Parent folder', 'Open ' + str(current.parent))]
        items += [(p, p.name + '/', 'Open this folder') for p in children]
        items.append(('cancel', 'Back without changing folder', 'Keep your previous choice.'))
        action = choose(screen, 'Orcan / Choose folder', items, str(current) + (' — ' + message if message else '') + ' | Left: parent / Right: open', folders=True)
        if action in (None, 'cancel'):
            return None
        if action == 'select':
            return current
        current = current.parent if action == 'up' else action


def _project_items(parent, entries, selected, connected):
    marked = set(selected)
    items = [
        (None, 'FOLDERS', 'Browse first, then mark the directories you want to add.'),
        ('up', '.. Return to parent folder', 'Enter or Left: open ' + str(parent.parent)),
    ]
    for path in entries:
        already = str(path) in connected
        is_marked = path in marked
        mark = 'connected' if already else 'x' if is_marked else ' '
        hint = 'Already in this workspace. ' if already else 'Space: unselect. ' if is_marked else 'Space: select as a project. '
        items.append((
            path, f'[{mark}] {path.name}/',
            hint + 'Enter / Right: open folder. ' + str(path),
        ))
    items.append((None, 'SELECTED PROJECTS', 'Selections are kept when you change folders.'))
    items.extend((None, '  ' + str(path), 'Selected project') for path in selected)
    if not selected:
        items.append((None, 'Nothing selected yet — use Space on a folder above.', ''))
    items += [
        (None, 'NEXT STEP', 'Return selected projects to the workspace draft; no directories are created here.'),
        ('add', f'Add selected projects ({len(selected)})', 'Git projects default to worktrees. Open a project to change its mode or branch.'),
        ('current', 'Select this folder as a project', str(parent)),
        ('browse', 'Jump to another folder...', 'Browse folders; selections from previous folders are kept.'),
        ('clear', 'Clear selection', 'Unselect all pending projects.'),
        ('cancel', 'Back without adding', 'Discard this selection; keep the workspace draft.'),
    ]
    return items


def pick_projects(screen, parent, connected):
    parent = parent.expanduser().resolve()
    positions = {}
    selected = []
    cursor = 2
    entries = items = None
    refresh_focus = None
    message = 'Open a folder with Enter; mark projects with Space, then choose Add selected projects.'
    while True:
        if entries is None:
            try:
                entries = [path for path, _ in scan_dirs(parent, classify_git=False)]
            except (OSError, ValueError, SystemExit) as error:
                entries = []
                message = f'Cannot list folders. Press r to retry. {error}'
        if items is None:
            items = _project_items(parent, entries, selected, connected)
            if refresh_focus is not None:
                cursor = next((index for index, row in enumerate(items) if row[0] == refresh_focus), cursor)
                refresh_focus = None
        cursor = max(1, min(cursor, len(items) - 1))
        if items[cursor][0] is None:
            cursor = move(items, cursor, 1)
        frame(screen, 'Orcan / Add projects', f'{len(selected)} selected | Folder: {parent}', items, cursor, message,
              hint='Enter/Right: open   Space: mark   Left: parent   ↑/↓: move   r: refresh',
              footer='Selections survive folder changes. Add selected projects returns to the draft; nothing is saved yet.')
        key = screen.getch()
        if key in (27, ord('q')):
            return []
        item = items[cursor][0]
        if key == curses.KEY_LEFT or (key in (10, 13, curses.KEY_ENTER) and item == 'up'):
            positions[parent] = cursor
            parent = parent.parent
            entries = items = None
            cursor = positions.get(parent, 2)
            message = 'Returned to parent folder. Your selections are kept.'
            continue
        if key == curses.KEY_RIGHT or (key in (10, 13, curses.KEY_ENTER) and isinstance(item, Path)):
            if isinstance(item, Path):
                positions[parent] = cursor
                parent = item
                entries = items = None
                cursor = positions.get(parent, 2)
                message = 'Opened ' + parent.name + '. Space marks a child; Select this folder adds the current directory.'
            else:
                message = 'Choose a directory row to open it.'
            continue
        if key == ord('r'):
            refresh_focus = item
            entries = items = None
            message = 'Folder list refreshed.'
        elif key in (curses.KEY_DOWN, ord('j')):
            cursor = move(items, cursor, 1)
        elif key in (curses.KEY_UP, ord('k')):
            cursor = move(items, cursor, -1)
        elif key in (10, 13, curses.KEY_ENTER, ord(' ')):
            if isinstance(item, Path):
                if str(item.resolve()) in connected:
                    message = 'Already connected to this workspace: ' + item.name
                elif item in selected:
                    selected.remove(item)
                    items = None
                    message = 'Unselected ' + item.name + '. Other selections are kept.'
                else:
                    selected.append(item)
                    items = None
                    message = 'Selected ' + item.name + '. Keep browsing or choose Add selected projects below.'
            elif item == 'add':
                if selected:
                    return selected
                message = 'Nothing to add yet. Use Space to mark a project folder.'
            elif item == 'browse':
                folder = browse_folder(screen, parent)
                if folder:
                    positions[parent] = cursor
                    parent = folder
                    entries = items = None
                    cursor = positions.get(parent, 2)
                    message = 'Folder changed. Your selections are kept.'
            elif item == 'current':
                if str(parent.resolve()) in connected:
                    message = 'This folder is already connected to the workspace.'
                elif parent in selected:
                    message = 'This folder is already selected.'
                else:
                    selected.append(parent)
                    items = None
                    message = 'Selected current folder: ' + parent.name
            elif item == 'clear':
                selected.clear()
                items = None
                message = 'Selection cleared. No workspace projects have been removed.'
            elif item == 'cancel':
                return []


def edit_project(screen, draft, ws, project):
    from context_tui import _confirm_line, _prompt_line
    message = ''
    while True:
        pending = '_mode' in project
        managed = draft.managed(project)
        mode = project.get('_mode', 'worktree' if managed else 'mount')
        items = []
        if pending:
            items += [
                ('worktree', ('[x]' if mode == 'worktree' else '[ ]') + ' Worktree', 'Create a separate Git working directory on the branch below. Only this project changes.'),
                ('mount', ('[x]' if mode == 'mount' else '[ ]') + ' Mount as-is', 'Edits change files in the original folder.'),
            ]
            if mode == 'worktree':
                items.append(('branch', 'Branch: ' + (project['_branch'] or '(required)'), 'Branch name or GitHub owner:branch (for example alice:fix/login). Forks are resolved and fetched on save.'))
        else:
            items.append((None, 'Mode: ' + ('existing managed worktree' if managed else 'mount as-is'), 'Existing checkout stays in place. To choose a new worktree, add its source repository as a new project.'))
        items += [('name', 'Name: ' + project['name'], 'The project name shown inside this workspace.'),
                  ('path', 'Directory: ' + project['path'], 'Choose another source directory for this project.'),
                  ('remove', 'Remove project...', 'Remove from this workspace; existing directories are kept unless you explicitly select managed worktree removal.'),
                  ('back', 'Done — return to workspace', 'Keep edits in memory. Nothing is created yet.')]
        action = choose(screen, 'Orcan / Project: ' + project['name'], items, message or ws['name'])
        message = ''
        if action in (None, 'back'):
            return
        try:
            if action == 'name':
                value = _prompt_line(screen, 'Project name', project['name'])
                if value:
                    project['name'] = draft.name(value, [p['name'] for p in ws['projects'] if p is not project])
            elif action in ('mount', 'worktree'):
                if action == 'worktree' and not is_git_repo(Path(project['path'])):
                    raise ValueError('Only Git repositories support worktrees. Use mount as-is for this directory.')
                project['_mode'] = action
                if action == 'worktree' and not project['_branch']:
                    project['_branch'] = suggest_worktree_branch(Path(project['path']), project['name'], ws['name'])
            elif action == 'branch':
                value = _prompt_line(screen, 'Branch for this project (or owner:branch)', project['_branch'])
                if value:
                    project['_branch'] = value.strip()
            elif action == 'path':
                value = browse_folder(screen, Path(project['path']))
                if value:
                    project['path'] = str(value.resolve())
            elif action == 'remove':
                if not _confirm_line(screen, 'Remove project from this workspace?'):
                    continue
                delete = managed and _confirm_line(screen, 'Also remove its managed worktree directory on save?')
                draft.remove_project(ws, project, delete)
                return
        except (ValueError, OSError) as error:
            message = str(error)


def editor_rows(draft, ws=None):
    if ws is None:
        items = [(None, 'WORKSPACES', 'Choose a workspace to edit its name and projects.')]
        items += [(('workspace', index), w['name'] + f' ({len(w["projects"])} projects)', 'Open this workspace; all edits remain in memory.') for index, w in enumerate(draft.workspaces)]
        items += [('new', '+ Create workspace', 'Enter a name. The empty workspace appears in this draft before you add projects.')]
    else:
        items = [(None, 'WORKSPACE', 'Workspace settings'),
                 ('name', 'Name: ' + ws['name'], 'Rename this workspace in the draft.'),
                 (None, 'PROJECTS', 'Each project has its own mode and branch. Select one to edit it.')]
        for index, p in enumerate(ws['projects']):
            mode = p.get('_mode', 'worktree' if draft.managed(p) else 'mount')
            label = 'Worktree' if mode == 'worktree' else 'Mount as-is'
            if '_mode' in p and mode == 'worktree':
                label += ' / ' + (p['_branch'] or 'branch required')
            items.append((('project', index), p['name'] + ' — ' + label, 'Edit name, mode and branch for this project. Directory: ' + p['path']))
        items += [('add', '+ Add projects', 'Select one or several directories, then edit their modes individually.'),
                  ('delete', 'Remove workspace...', 'Remove this workspace and all its project entries. Choose separately whether to remove managed worktree directories.')]
    count = sum(p.get('_mode') == 'worktree' for w in draft.workspaces for p in w['projects'])
    items += [(None, 'SUMMARY — ALL WORKSPACES', 'Nothing is written until Save changes.'),
              (None, f'{len(draft.workspaces)} workspaces / {count} new worktrees / {len(draft.removals)} directory removals', 'Mount as-is directories are kept. Existing configuration settings are preserved.'),
              ('save', 'Save changes', 'Validate the full draft, create worktrees and write configuration. Does not run sync.'),
              ('back' if ws else 'discard', 'Back to workspace list' if ws else 'Close / discard draft', 'Keep editing other workspaces.' if ws else 'Leave without saving; confirm if the draft has changes.')]
    return items


def confirm_force(screen, target):
    from context_tui import _prompt_line
    screen.erase()
    height, width = screen.getmaxyx()
    if height < 20 or width < 60:
        raise ValueError("Enlarge terminal to confirm worktree removal.")
    screen.addstr(0, 0, "Permanent loss of changes, untracked and ignored files.", curses.A_BOLD)
    screen.addstr(1, 0, "Git keeps the branch. Esc cancels this save.")
    for i, line in enumerate(textwrap.wrap(target.label, width-2)):
        screen.addstr(2+i, 0, line, curses.A_BOLD)
    screen.refresh()
    return _prompt_line(screen, "Type workspace/project above to force removal", "") == target.label


def run(screen, draft, args):
    from context_tui import _confirm_line, _init_curses_session, _prompt_line
    _init_curses_session()
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    screen.keypad(True)
    ws = None
    if args.workspace:
        ws = next((w for w in draft.workspaces if w['name'] == args.workspace), None)
        if ws is None:
            ws = draft.add_workspace(args.workspace)
    cursor = 1
    message = ''
    while True:
        items = editor_rows(draft, ws)
        cursor = min(cursor, len(items) - 1)
        if items[cursor][0] is None:
            cursor = next(i for i, row in enumerate(items) if row[0] is not None)
        frame(screen, 'Orcan init / ' + ('Workspace: ' + ws['name'] if ws else 'Workspaces'),
              str(draft.path), items, cursor, message, dirty=draft.dirty)
        key = screen.getch()
        if key in (curses.KEY_DOWN, ord('j')):
            cursor = move(items, cursor, 1)
            continue
        if key in (curses.KEY_UP, ord('k')):
            cursor = move(items, cursor, -1)
            continue
        if key in (27, ord('q')):
            action = 'back' if ws else 'discard'
        elif key in (10, 13, curses.KEY_ENTER):
            action = items[cursor][0]
        else:
            continue
        message = ''
        try:
            if isinstance(action, tuple):
                kind, index = action
                if kind == 'workspace':
                    ws = draft.workspaces[index]
                    cursor = 1
                else:
                    edit_project(screen, draft, ws, ws['projects'][index])
            elif action == 'new':
                value = _prompt_line(screen, 'New workspace name', '')
                if value:
                    ws = draft.add_workspace(value)
                    cursor = 1
            elif action == 'name':
                value = _prompt_line(screen, 'Workspace name', ws['name'])
                if value:
                    ws['name'] = draft.name(value, [w['name'] for w in draft.workspaces if w is not ws])
            elif action == 'add':
                parent = Path(args.dir).expanduser() if args.dir else Path(ws['projects'][0]['path']).parent if ws['projects'] else Path.cwd()
                paths = pick_projects(screen, parent, {p['path'] for p in ws['projects']})
                draft.add_projects(ws, paths)
                message = 'Projects added. Git projects default to worktrees; open a project to edit its mode and branch.' if paths else ''
            elif action == 'delete':
                if _confirm_line(screen, 'Remove workspace and all its project entries?'):
                    managed = any(draft.managed(p) for p in ws['projects'])
                    delete = managed and _confirm_line(screen, 'Also remove its managed worktree directories on save?')
                    draft.remove_workspace(ws, delete)
                    ws = None
                    cursor = 1
            elif action == 'back':
                ws = None
                cursor = 1
            elif action == 'discard':
                if not draft.dirty or _confirm_line(screen, 'Discard unsaved changes and close?' + (' Previously created worktrees will remain on disk.' if draft.created else '')):
                    return 1
            elif action == 'save':
                if not draft.dirty:
                    message = 'No changes to save.'
                    continue
                draft.validate()
                if _confirm_line(screen, 'Save all workspace changes and perform the listed filesystem operations?'):
                    import contextlib
                    import io
                    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                        draft.save(confirm_force=lambda target: confirm_force(screen, target))
                    return 0
        except (Exception, SystemExit) as error:  # noqa: BLE001 - preserve the draft on failure
            message = str(error) or 'Save failed. Draft retained; review and retry.'
            if draft.created:
                message += ' Created worktrees are retained for retry; no automatic cleanup.'


def main(args, config_path):
    draft = WorkspaceDraft(config_path)
    draft.start_point = args.start_point
    return curses.wrapper(run, draft, args)
