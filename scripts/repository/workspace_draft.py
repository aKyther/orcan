"""In-memory workspace editing; filesystem operations happen only on save."""
from __future__ import annotations

import copy
import json
import os
import subprocess
from pathlib import Path

from config_io import config_write_lock, dump_config, load_config_or_create
from context_selection import NAME_RE
from fork_worktrees import worktree_branch
from git_worktrees import (
    ManifestEntry,
    create_worktree,
    find_worktree_by_branch,
    is_git_repo,
    is_under_managed_root,
    load_manifest,
    managed_worktree_path,
    manifest_upsert,
    remove_worktree,
    suggest_worktree_branch,
    update_manifest,
)
from path_guards import checked_workspace_project
from worktree_removal import Target, check


class WorkspaceDraft:
    def __init__(self, path):
        self.path = Path(path).resolve()
        snapshot = load_config_or_create(self.path)
        self.revision = snapshot.revision
        self.original = copy.deepcopy(dict(snapshot))
        self.data = copy.deepcopy(self.original)
        self.workspaces = self.data.setdefault('workspaces', [])
        if not isinstance(self.workspaces, list):
            raise ValueError('workspaces must be an array')  # noqa: TRY004 - config validation error
        self.start_point = 'HEAD'
        self.removals = []
        self._remember_owners()
        self.created = {}  # Keep receipts if a later save step fails; never delete them blindly.

    @property
    def dirty(self):
        return self.data != self.original or bool(self.removals)

    def name(self, value, used):
        value = value.strip()
        if not NAME_RE.fullmatch(value):
            raise ValueError('Use letters, digits, dots, underscores or hyphens for the name.')
        if value in used:
            raise ValueError(f'Name already used: {value}')
        return value

    def add_workspace(self, name):
        name = self.name(name, [ws['name'] for ws in self.workspaces])
        ws = {'name': name, 'projects': []}
        self.workspaces.append(ws)
        return ws

    def add_projects(self, ws, paths):
        # Validate the whole selection before changing the draft.
        paths = [checked_workspace_project(Path(p), Path(os.environ.get('ORCAN_HOME') or self.path.parent)) for p in paths]
        names = {p['name'] for p in ws['projects']}
        known = {p['path'] for p in ws['projects']}
        for path in paths:
            if str(path) in known:
                continue
            base = path.name
            name = base
            number = 2
            while name in names:
                name = f'{base}-{number}'
                number += 1
            self.name(name, [])
            worktree = is_git_repo(path) and not is_under_managed_root(path)
            branch = suggest_worktree_branch(path, name, ws['name']) if worktree else ''
            ws['projects'].append({
                'name': name, 'path': str(path),
                '_mode': 'worktree' if worktree else 'mount', '_branch': branch,
            })
            names.add(name)
            known.add(str(path))

    def _remember_owners(self):
        # Keep the original objects alive so a new mount cannot reuse their IDs.
        self._registered = None
        self._owners = {
            id(p): (p, ws['name'], p['name'], p['path'])
            for ws in self.workspaces for p in ws.get('projects', [])
        }

    def managed(self, project):
        owner = self._owners.get(id(project))
        if not owner or project['path'] != owner[3] or '_mode' in project:
            return False
        path = Path(project['path'])
        if not is_under_managed_root(path) or not path.exists():
            return False
        from git_worktrees import managed_root, read_managed_registry

        if self._registered is None:
            entries = read_managed_registry(managed_root()).get('worktrees') or []
            self._registered = {
                (e['workspace'], e['project'], e['path']) for e in entries
                if isinstance(e, dict) and all(isinstance(e.get(k), str) for k in ('workspace', 'project', 'path'))
            }
        # Display only. Target.inspect reads the current registry again at selection and save.
        return owner[1:] in self._registered

    def removal(self, project):
        if not self.managed(project):
            return None
        _, workspace, name, stored = self._owners[id(project)]
        path = Path(stored)
        for ws in self.original.get('workspaces', []):
            for other in ws['projects']:
                if (ws['name'],other['name']) != (workspace,name) and Path(other['path']).resolve().is_relative_to(path):
                    return None
        return Target.inspect(workspace,name,path)

    def remove_project(self, ws, project, delete_worktree=False):
        if delete_worktree and (target := self.removal(project)):
            self.removals.append(target)
        ws['projects'].remove(project)

    def remove_workspace(self, ws, delete_worktrees=False):
        if delete_worktrees:
            targets = [self.removal(p) for p in ws['projects']]
            self.removals.extend(t for t in targets if t)
        self.workspaces.remove(ws)

    def _selected(self):
        paths = [Path(p['path']).resolve() for ws in self.workspaces for p in ws['projects']]
        return [t for t in self.removals if not any(path.is_relative_to(t.path) for path in paths)]

    def validate(self):
        actual = self.path.read_bytes() if self.path.exists() else b''
        if actual != self.revision:
            raise ValueError('Configuration changed in another session. Exit and reopen before saving.')
        original_paths = {p['path'] for w in self.original.get('workspaces', []) for p in w.get('projects', [])}
        names = set()
        targets = set()
        branches = set()
        for ws in self.workspaces:
            self.name(ws['name'], names)
            names.add(ws['name'])
            project_names = set()
            for project in ws['projects']:
                self.name(project['name'], project_names)
                project_names.add(project['name'])
                if '_mode' not in project:
                    if project['path'] not in original_paths:
                        checked_workspace_project(Path(project['path']), Path(os.environ.get('ORCAN_HOME') or self.path.parent))
                    continue
                repo = checked_workspace_project(Path(project['path']), Path(os.environ.get('ORCAN_HOME') or self.path.parent))
                if project['_mode'] != 'worktree':
                    continue
                if not is_git_repo(repo):
                    raise ValueError(f'Worktree requires a Git repository: {repo}')
                branch = project['_branch'].strip()
                local_branch = worktree_branch(branch)
                if subprocess.run(['git', '-C', str(repo), 'rev-parse', '--verify', self.start_point + '^{commit}'], capture_output=True, check=False).returncode:
                    raise ValueError(f'Invalid worktree start point for {project["name"]}: {self.start_point}')
                common = subprocess.run(['git', '-C', str(repo), 'rev-parse', '--git-common-dir'], capture_output=True, text=True, check=True).stdout.strip()
                common_path = (repo / common).resolve()
                identity = (str(common_path), local_branch)
                target = managed_worktree_path(ws['name'], project['name'])
                receipt = self.created.get((str(repo), branch, str(target)))
                if identity in branches or str(target) in targets:
                    raise ValueError(f'Duplicate worktree branch or destination: {project["name"]}')
                branches.add(identity)
                targets.add(str(target))
                if not receipt and (target.exists() or find_worktree_by_branch(repo, branch)):
                    raise ValueError(f'Branch or worktree directory is already in use: {project["name"]} / {branch}. Use mount as-is for an existing checkout.')
        for target in self._selected():
            target.verify()

    def save(self, confirm_force=None):
        self.validate()
        # One attempt only. Obtain every approval before any filesystem change.
        selected = self._selected()
        snapshots = [(target, target.snapshot()) for target in selected]
        before = copy.deepcopy(self.data)
        for target, snapshot in snapshots:
            if snapshot[0] and not (confirm_force and confirm_force(target)):
                raise ValueError(f'Worktree has local changes. Save cancelled for {target.label}.')
        check(self.data == before and self._selected() == selected)
        if any(project.get('_mode') == 'worktree' for ws in self.workspaces for project in ws['projects']):
            for target, snapshot in snapshots:
                check(target.snapshot() == snapshot)
        output = copy.deepcopy(self.data)
        for ws in output['workspaces']:
            for project in ws['projects']:
                mode = project.pop('_mode', None)
                branch = project.pop('_branch', '')
                if mode == 'worktree':
                    repo = Path(project['path'])
                    target = managed_worktree_path(ws['name'], project['name'])
                    key = (str(repo), branch, str(target))
                    if key not in self.created:
                        wt = create_worktree(repo, branch=branch, start_point=self.start_point, workspace=ws['name'], project=project['name'], managed=True, fatal=False)
                        self.created[key] = str(wt.path)
                    project['path'] = self.created[key]
        for target, snapshot in snapshots:
            check(target.snapshot() == snapshot)
        dump_config(self.path, output, expected=self.revision)
        self.revision = self.path.read_bytes()
        check(json.loads(self.revision)==output)
        renamed = {}
        for ws in self.workspaces:
            for project in ws['projects']:
                owner = self._owners.get(id(project))
                if owner and project['path'] == owner[3]:
                    renamed[owner[1:]] = (ws['name'],project['name'])
        self.data = output
        self.workspaces = self.data['workspaces']
        self.original = copy.deepcopy(output)
        self._remember_owners()
        self.removals.clear()
        self.created.clear()
        # Recheck both the saved configuration and registry under their locks.
        # A late failure leaves files in place and never retains a force grant.
        with config_write_lock(self.path):
            check(self.path.read_bytes() == self.revision)
            for target, snapshot in snapshots:
                def remove(entries, target=target, snapshot=snapshot):
                    check(target.snapshot() == snapshot)
                    try:
                        remove_worktree(target.path, force=snapshot[0], allow_unmanaged=False)
                    except SystemExit as error:
                        raise ValueError(f'Config saved. Git could not remove {target.label}. Check its directory.') from error
                    return [e for e in entries if e.path != str(target.path)]
                update_manifest(remove)
            for entry in load_manifest():
                names = renamed.get((entry.workspace,entry.project,entry.path))
                if names and names != (entry.workspace, entry.project):
                    manifest_upsert(ManifestEntry(workspace=names[0], project=names[1],
                        repo=entry.repo, path=entry.path, branch=entry.branch))
