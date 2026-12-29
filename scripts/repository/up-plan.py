#!/usr/bin/env python3
"""Read-only startup preview. Never runs Docker, credential helpers or generators."""
from __future__ import annotations

import argparse
import json
import os
import runpy
import sys

sys.dont_write_bytecode = True
from pathlib import Path

from agent_mounts import mounts as agent_mounts
from config_io import load_config
from host_config import host_environment, host_paths, resolve_settings
from orcan.github_profile import MOUNT as GITHUB_PROFILE_MOUNT, host_path as github_profile_path
from orcan.image_profile import resolve as image_profile, requirements
from orcan.plugin_registry import catalog
from path_guards import checked_project_dir
from tool_config_mounts import blockers as tool_mount_blockers

planner = runpy.run_path(str(Path(__file__).with_name('plugin-plan.py')))['plan']


def preview(config: Path, home: Path, arguments: list[str], saved_path: Path | None = None, *, draft: dict | None = None) -> dict:
    cfg = draft if draft is not None else load_config(config) if config.is_file() else {}
    runtime_path = Path(host_paths(cfg, home)['ORCAN_RUNTIME_DIR']) / 'runtime-config.json'
    runtime = json.loads(runtime_path.read_text()) if draft is None and runtime_path.is_file() else {}
    saved = json.loads(saved_path.read_text()) if '--resume' in arguments and saved_path and saved_path.is_file() else None
    resolved = planner(cfg, arguments, saved, preview=True)
    plugins = json.loads(resolved['ORCAN_PLUGINS_JSON'])
    settings = resolve_settings(cfg)
    host = host_environment(cfg, home, runtime)
    selected = resolved['ORCAN_ACTIVE_PLUGINS'].split()
    mounts = [
        {'source':host['ORCAN_CONFIG_HOST'], 'target':'/etc/orcan/config.json', 'read_only':True, 'purpose':'runtime configuration'},
        {'source':host['ORCAN_PROJECTS_ROOT'], 'target':host['ORCAN_PROJECTS_ROOT'], 'read_only':False, 'purpose':'managed projects'},
    ]
    for env_key, target, purpose in (
        ('ORCAN_CACHE_DIR', '/home/developer/.cache', 'shared tool cache'),
        ('ORCAN_DOTFILES_DIR', '/home/developer/.config/orcan/dotfiles', 'user dotfiles'),
        ('ORCAN_COCKPIT_DATA_DIR', '/home/developer/.local/share/orcan/plugins/cockpit', 'Cockpit state'),
    ):
        mounts.append({'source': host[env_key], 'target': target, 'read_only': False, 'purpose': purpose})
    mounts.append({'source': str(Path(host['ORCAN_DATA']) / 'history'),
                   'target': '/home/developer/.local/share/orcan/history',
                   'read_only': False, 'purpose': 'history data'})
    for source, target in agent_mounts(Path(host['ORCAN_DATA'])):
        mounts.append({'source': str(source), 'target': target,
                       'read_only': False, 'purpose': source.name + ' data',
                       'conditional': 'agent installed in selected image or image lacks agent metadata'})
    if plugins['redis']['enabled']:
        mounts.append({'source': host['ORCAN_EXECUTOR_DATA_DIR'],
                       'target': host['ORCAN_EXECUTOR_CONTAINER_DIR'],
                       'read_only': False, 'purpose': 'executor state'})
    if host['ORCAN_STORAGE_ROOT']:
        mounts.append({'source':host['ORCAN_STORAGE_ROOT'],'target':host['ORCAN_STORAGE_ROOT'],
                       'read_only':False,'purpose':'artifact storage','require_mount':host['ORCAN_STORAGE_REQUIRE_MOUNT']=='1',
                       'host_mountpoint':host['ORCAN_STORAGE_MOUNT'],
                       'create_host_path':False})
    # Read the existing configuration shape without generating workspace directories.
    config_compiler = runpy.run_path(str(Path(__file__).with_name('apply-config.py')))
    normalize = config_compiler['normalize_workspaces_raw']
    project_paths = set()
    for index,workspace in enumerate(normalize(cfg if cfg else {"workspaces": []})):
        if not isinstance(workspace,dict): raise ValueError("workspace must be an object")
        if workspace.get('enabled') is False: continue
        projects=workspace.get('projects',[])
        name = workspace.get('name') or (projects[0].get('name', f'workspace-{index+1}') if projects and isinstance(projects[0],dict) else '')
        if not isinstance(name, str) or not name or '/' in name:
            raise ValueError('workspace names must be non-empty names without slashes')
        mounts.append({'source':str(Path(host['ORCAN_WORKSPACES_DIR']) / name),'target':'/home/developer/workspaces/'+name,'read_only':False,'purpose':'workspace metadata'})
        for project in workspace.get('projects', []):
            source = project.get('path') if isinstance(project,dict) else project
            if not isinstance(source,str) or not Path(source).is_absolute():
                raise ValueError('project paths must be absolute')
            source = str(checked_project_dir(source, must_exist=False))
            project_paths.add(source)
            # Managed projects are already covered by the stable root bind.
            if Path(source).is_relative_to(Path(host['ORCAN_PROJECTS_ROOT'])): continue
            mounts.append({'source':source,'target':source,'read_only':False,'purpose':'project'})
    if plugins['docker']['enabled']:
        mounts.append({'source':'/var/run/docker.sock','target':'/var/run/docker.sock','read_only':False,'purpose':'docker plugin'})
    if plugins['ssh']['enabled']:
        ssh = Path.home()/'.ssh'
        mounts.append({'source':str(ssh),'target':'/home/developer/.ssh','read_only':True,'purpose':'ssh plugin','conditional':'host directory exists','available':ssh.is_dir()})
        mounts.append({'source':'SSH_AUTH_SOCK','target':'/run/host-ssh-agent.sock','read_only':False,'purpose':'ssh agent','conditional':'host SSH agent socket exists'})
    ports = json.loads(resolved['ORCAN_PLUGIN_PORTS_JSON'])
    credentials = []
    for name in ('github', 'gitlab'):
        if not plugins[name]['enabled']:
            continue
        if name == 'github' and plugins[name]['file_profile']:
            mounts.append({'source':str(github_profile_path(home)), 'target':GITHUB_PROFILE_MOUNT,
                           'read_only':False, 'purpose':'private GitHub CLI profile'})
            credentials.append({'plugin':name, 'action':'mount private file profile; authenticate with gh inside Orcan'})
        else:
            credentials.append({'plugin':name, 'action':'resolve host login or process credential at startup; not inspected'})
    if plugins['desktop']['enabled']:
        credentials.append({'plugin':'desktop','action':'fresh private password generated at service startup'})
    if plugins['ttyd']['enabled'] and (plugins['ttyd']['authentication']=='basic' or resolved['with_ttyd_auth']):
        credentials.append({'plugin':'ttyd','action':'transient terminal credential required at startup; not inspected'})
    tool_mounts = settings.get("tool_config_mounts", [])
    tool_issues = []
    if tool_mounts:
        protected = [mount["target"] for mount in mounts]
        protected.extend(config_compiler["worktree_git_dir_paths"](project_paths))
        tool_issues = tool_mount_blockers(tool_mounts, protected)
        mounts.extend(
            {"source": mount["source"], "target": mount["target"], "read_only": mount["access"] == "ro",
             "purpose": "host tool configuration", "create_host_path": False}
            for mount in tool_mounts
        )
    writable_sources = []
    if tool_mounts:
        for mount in mounts:
            source = Path(mount["source"])
            if not mount["read_only"] and source.is_absolute():
                try:
                    source = source.resolve()
                except (OSError, RuntimeError):
                    # An unresolvable bind can still overlap lexically.
                    pass
                writable_sources.append(source)
    tool_warnings = []
    for mount in tool_mounts:
        source = Path(mount["source"])
        if mount["access"] == "ro" and any(
            source.is_relative_to(other) or other.is_relative_to(source)
            for other in writable_sources
        ):
            tool_warnings.append(
                f"Read-only tool mount {mount['tool']} overlaps a writable mount source."
            )
    generated = [runtime_path, Path(host['ORCAN_COMPOSE_PROJECTS'])]
    needs_sync = any(not path.is_file() or config.is_file() and config.stat().st_mtime_ns > path.stat().st_mtime_ns for path in generated)
    requested_profile = image_profile(cfg) if 'build' in cfg else None
    if requested_profile is not None:
        requested_profile['agents'] = [{'name':entry['name'],'version':entry['version']} for entry in requested_profile['agents']]
    return {
        'version':1, 'read_only':True,
        'configuration':{'path':str(config),'exists':config.is_file(),'needs_sync':needs_sync},
        'blockers':(['Run orcan sync before startup.'] if needs_sync else []) + tool_issues,
        **({'tool_mount_blockers': tool_issues} if tool_issues else {}),
        **({'warnings': tool_warnings} if tool_warnings else {}),
        'image':{'name':host['IMAGE_LOCAL'],'requested_profile':requested_profile,'installed_profile_inspected':False},
        'plugins':plugins, 'enabled_plugins':selected,
        'plugin_help':{entry['id']:{'help':entry['help'],'examples':entry['examples']} for entry in catalog() if entry['id'] in selected},
        'requirements':requirements(requested_profile, [entry for entry in catalog() if entry['id'] in selected]),
        'resources':settings['resources'],
        'mounts':mounts, 'ports':ports,
        'network':plugins['network']['name'] if plugins['network']['enabled'] else None,
        'credentials':credentials,
        'lifecycle':'up validates prepared configuration and a local image, then starts the instance; it never syncs, builds or pulls; current runtime was not inspected',
        'stages':['preflight','start','verify','ready'],
        'checks_at_start':['Docker availability','local image availability','generated configuration freshness','credentials for enabled integrations','required sockets and networks'],
        'notes':['Prepare configuration with orcan sync and the image with orcan build; up only starts existing inputs. The image was not inspected.','Preview lists managed/config/project and plugin mounts; persistent client/cache mounts follow data_root.'],
    }


def render(report: dict) -> str:
    lines=['Orcan startup plan (read-only)', 'Configuration: '+report['configuration']['path'],
           'Image: '+report['image']['name'], 'Enabled plugins: '+(', '.join(report['enabled_plugins']) or 'none')]
    profile=report['image']['requested_profile']
    lines.append('Agents requested for image: '+(', '.join(entry['name']+'@'+entry['version'] for entry in profile['agents']) if profile else 'not configured; installed image not inspected'))
    for blocker in report['blockers']: lines.append('Required: '+blocker)
    for warning in report.get('warnings', []): lines.append('Warning: '+warning)
    if report['configuration']['needs_sync']: lines.append('Required before startup: orcan sync (use your ownership exclusions)')
    if profile:
        lines.append('Project tools: '+(', '.join(entry['name']+'@'+entry.get('image',entry.get('version','')) for entry in profile['tools']) or 'none'))
        lines.append('Project Python (first is default): '+(', '.join(profile.get('python',[])) or 'none'))
        lines.append(report['requirements']['core_python'])
        lines.append('Omitted project tools: '+(', '.join(report['requirements']['omitted_toolchains']) or 'none'))
        for name,deps in report['requirements']['tool_dependencies'].items():
            if deps: lines.append(name+' requires: '+', '.join(deps))
    lines.append('Stages: ' + ' -> '.join(report['stages']))
    lines.append('Runtime: '+report['lifecycle'])
    for port in report['ports']: lines.append(f"Port ({port['plugin']}): {port['bind']}:{port['host']} -> {port['container']}")
    for mount in report['mounts']: lines.append(f"Mount: {mount['source']} -> {mount['target']} ({'read-only' if mount['read_only'] else 'read/write'})" + (' [conditional]' if 'conditional' in mount else ''))
    for name, required in report['requirements']['agents'].items():
        lines.append('Agent requirements ('+name+'): '+', '.join(required)+' [included in base]')
    for name, required in report['requirements']['plugins'].items():
        if required['image']: lines.append('Plugin image requirements ('+name+'): '+', '.join(required['image'])+' [included in base]')
        if required['host']: lines.append('Plugin host requirements ('+name+'): '+', '.join(required['host']))
        if required['plugins']: lines.append('Required plugins ('+name+'): '+', '.join(required['plugins']))
        if required['conflicts']: lines.append('Conflicts ('+name+'): '+', '.join(required['conflicts']))
    if report['network']: lines.append('External network: '+report['network'])
    for name,help in report['plugin_help'].items():
        lines.append('Setup ('+name+'): orcan plugins help --plugin '+name)
    for entry in report['credentials']: lines.append('Authentication ('+entry['plugin']+'): '+entry['action'])
    lines.append('No credentials acquired; no files, containers or services changed.')
    return '\n'.join(''.join(character if character.isprintable() else ' ' for character in line) for line in lines)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--home',type=Path,required=True)
    parser.add_argument('--last-up',type=Path)
    parser.add_argument('--json',action='store_true')
    parser.add_argument('arguments',nargs=argparse.REMAINDER)
    args=parser.parse_args()
    arguments=args.arguments[1:] if args.arguments[:1]==['--'] else args.arguments
    report=preview(args.config,args.home,arguments,args.last_up)
    print(json.dumps(report,indent=2) if args.json else render(report))


if __name__=='__main__':
    try: main()
    except (ValueError,OSError,TypeError) as error:
        raise SystemExit('orcan: '+str(error)) from None
