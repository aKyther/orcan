"""Drive the real curses UI through a private PTY; no live terminal or runtime."""
from __future__ import annotations

import fcntl
import json
import os
import pty
import select
import shlex
import struct
import subprocess
import sys
import termios
import time
from pathlib import Path

import pytest

from ._scripts_loader import load_script

pytestmark=pytest.mark.integration
ROOT=Path(__file__).resolve().parents[2]
tui = load_script("settings_tui.py")


def select_row(master, model, page, key, *, action=b"\n"):
    """Drive a freshly opened page using its logical rows, before drawing."""
    indices = [
        index for index, row in enumerate(tui.rows(model, page)) if row[0] == key
    ]
    assert len(indices) == 1, (page, key, indices)
    os.write(master, b"j" * indices[0] + action)


def terminal_output(master, proc):
    def until(needle):
        output = bytearray()
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            ready, _, _ = select.select([master], [], [], 0.1)
            if ready:
                try:
                    chunk = os.read(master, 65536)
                except OSError:
                    break
                if not chunk:
                    break
                output.extend(chunk)
                if needle in output:
                    return
            if proc.poll() is not None:
                break
        raise AssertionError(f'Terminal did not show {needle!r}: {bytes(output[-1800:])!r}')

    return until


# Exercise each editor's save flow. Cancel and the alternate save shortcut
# are shared by all pages, so one case each covers those paths.
@pytest.mark.parametrize(
    'section,save,save_key',
    [
        ('plugins', True, b's'),
        ('agents', True, b's'),
        ('container', True, b's'),
        ('storage', True, b's'),
        ('paths', True, b's'),
        ('json', True, b's'),
        ('agent-review', True, b's'),
        ('ownership', True, b's'),
        ('ownership', False, b's'),
        ('paths', False, b's'),
        ('plugins', True, b'\n'),
    ],
)
def test_settings_terminal_selection_review_save_and_cancel(tmp_path,save,save_key,section):
    path=tmp_path/'orcan.config.json'
    path.write_text('{"workspaces":[],"build":{"agents":["codex"],"tools":[]}}')
    before=path.read_bytes()
    master,slave=pty.openpty()
    height, width = (24, 80) if section in ('agents', 'paths', 'ownership', 'container') else (28, 120)
    fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',height,width,0,0))
    env={**os.environ,'TERM':'xterm-256color','ORCAN_HOME':str(tmp_path),'ORCAN_CONFIG_FILE':str(path),'ORCAN_RUNTIME_DIR':str(tmp_path/'mounts'),'CONFIG':''}
    if section == 'agent-review':
        path = tmp_path / 'override.json'
        path.write_bytes(before)
        env['CONFIG'] = path.name
        env['ORCAN_CONFIG_FILE'] = str(tmp_path / 'orcan.config.json')
    model = tui.SettingsModel(path, home=tmp_path)
    original_data_root = str(tmp_path / 'old-data')
    new_data_root = str(tmp_path / 'new-data')
    env['ORCAN_DATA'] = original_data_root
    if section == 'json':
        editor = tmp_path / 'editor.py'
        editor.write_text(
            "import json, sys\n"
            "from pathlib import Path\n"
            "path = Path(sys.argv[1])\n"
            "data = json.loads(path.read_text())\n"
            "data['cockpit'] = {'peek_chars': 256}\n"
            "path.write_text(json.dumps(data))\n"
        )
        env['VISUAL'] = shlex.join([sys.executable, str(editor)])
    proc=subprocess.Popen([str(ROOT/'bin/orcan'),'settings'],cwd=tmp_path if section == 'agent-review' else ROOT,env=env,stdin=slave,stdout=slave,stderr=slave,close_fds=True)
    os.close(slave)
    until = terminal_output(master, proc)

    try:
        until(b'Orcan settings')
        select_row(master, model, 'home', section)
        if section=='plugins':
            until(b'background executor')
            select_row(master, model, 'plugins', 'redis', action=b' ')
        elif section == 'container':
            until(b'Performance profile')
            os.write(master, b' ')
        elif section=='agents':
            until(b'Image contents only')
            os.write(master,b' ')  # Claude row; select it for the image.
        elif section=='storage':
            until(b'Artifact storage host path')
            os.write(master,b'\n')
            until(b'Confirm')
            os.write(master,b'/mnt/remote storage\n')
        elif section == 'paths':
            until(b'Data root')
            os.write(master, b'\n')
            until(b'Confirm')
            os.write(master, b'\x1b')
            os.write(master, b'r')
            until(b'Back to editing')
            os.write(master, b'j\n\n')
            os.write(master, b'\x7f' * len(original_data_root) + new_data_root.encode() + b'\n')
        elif section == 'ownership':
            until(b'Add absolute path')
            os.write(master, b'\n/data/old\nj\nremote*\n')
            until(b'remote*')
            os.write(master, b'jj\n' + b'\x7f' * 3 + b'new file\n')
            until(b'new file')
            os.write(master, b'jd')
            until(b'Remove exclusion')
            os.write(master, b'y\n')
            until(b'Exclusion removed from draft.')
        elif section == 'agent-review':
            until(b'Maximum rounds per cycle')
            os.write(master, b'jjj\n')
            until(b'Confirm')
            os.write(master, b'\x7f5\njj\n\x7f2\nj\n\x7f\x7f\x7f320\n')
        if section != 'ownership':
            until(b'unsaved')
        if save:
            os.write(master,b'r')
            until({
                'plugins': b'plugins.redis.enabled', 'storage': b'storage.path', 'agents': b'Image agents:',
                'paths': b'data_root', 'json': b'cockpit: changed in the JSON draft',
                'agent-review': b'review.max_rounds',
                'container': b'normal -> balanced',
                'ownership': b'Exclude path from chown',
            }[section])
            os.write(master,save_key)
            until(b'Save the reviewed settings?')
            os.write(master,b'y\n')
        else:
            os.write(master,b'q')
            until(b'Discard unsaved changes?')
            os.write(master,b'y\n')
        assert proc.wait(timeout=8)==0
        if save:
            cfg=json.loads(path.read_text())
            if section=='plugins':
                assert cfg['plugins']['redis']['enabled'] is True
                assert cfg['build']['agents']==['codex']
            elif section == 'container':
                assert cfg['performance_profile'] == 'balanced'
            elif section=='storage':
                assert cfg['storage']=={'path':'/mnt/remote storage','mount_path':'','require_mount':True}
                assert cfg['build']['agents']==['codex']
            elif section == 'paths':
                assert cfg['data_root'] == new_data_root
                assert not Path(new_data_root).exists()
            elif section == 'json':
                assert cfg['cockpit'] == {'peek_chars': 256}
            elif section == 'ownership':
                assert cfg['ownership'] == {
                    'excluded_paths': ['$ORCAN_PROJECTS_ROOT', '/data/new file'],
                    'excluded_names': [],
                }
            elif section == 'agent-review':
                assert cfg['review'] == {'max_rounds': 5, 'max_questions': 2, 'max_diff_kib': 320}
                assert (tmp_path / 'orcan.config.json').read_bytes() == before
            else:
                assert cfg['build']['agents']==['codex','claude']
                assert 'plugins' not in cfg
        else:assert path.read_bytes()==before
        assert not (tmp_path/'mounts').exists()
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)
        os.close(master)


@pytest.mark.parametrize('conflict,access', [(False, 'rw'), (False, 'ro'), (True, 'rw')])
def test_tool_mounts_terminal_draft(tmp_path, conflict, access):
    host_home = tmp_path / 'host'
    for tool in ('existing', 'existing ', 'obsolete', 'polarion', 'untouched'):
        (host_home / '.config' / tool).mkdir(parents=True)
    env = os.environ | {
        'HOME': str(host_home),
        'TERM': 'xterm-256color',
        'ORCAN_INSTANCES_ROOT': str(tmp_path),
        'ORCAN_DATA': str(tmp_path / 'data'),
        'ORCAN_RUNTIME_DIR': str(tmp_path / 'mounts'),
        'CONFIG': '',
    }
    instance_home = tmp_path / 'instances' / 'tools'
    instance_home.mkdir(parents=True)
    path = instance_home / 'orcan.config.json'
    default_path = tmp_path / 'orcan.config.json'
    default_path.write_text('{"workspaces":[]}')
    untouched = {'source': '~/.config/untouched', 'tool': 'untouched', 'access': 'rw'}
    path.write_text(json.dumps({
        'workspaces': [],
        'tool_config_mounts': [
            {'source': '~/.config/existing ', 'tool': 'existing'},
            {'source': '~/.config/obsolete', 'tool': 'obsolete'},
            untouched,
        ],
    }))
    before = path.read_bytes()
    model = tui.SettingsModel(path, home=instance_home)
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 28, 120, 0, 0))
    proc = subprocess.Popen(
        [str(ROOT / 'bin/orcan'), '--instance', 'tools', 'settings'],
        cwd=ROOT, env=env, stdin=slave, stdout=slave, stderr=slave, close_fds=True,
    )
    os.close(slave)
    until = terminal_output(master, proc)

    try:
        until(b'Orcan settings')
        select_row(master, model, 'home', 'tool-mounts')
        until(b'Edit obsolete')
        select_row(master, model, 'tool-mounts', 'edit:0')
        until(b'Edit tool config mount')
        # Confirm the existing source verbatim, then rename and allow writes.
        os.write(master, b'\n\nj\n' + b'\x7f' * len('existing') + b'renamed\nj\nj\n')
        until(b'Edit renamed')
        os.write(master, b'k\n')
        until(b'/home/developer/.config/<tool>')
        os.write(master, b'\n~/.config/missing\n')
        until(b'~/.config/missing')
        os.write(master, b'jjj\n')
        until(b'Tool config directory is missing or inaccessible')
        # Return from the error to the host field and replace its retained value.
        os.write(master, b'kkkkkk\n')
        until(b'~/.config/missing')
        os.write(master, b'\x7f' * len('~/.config/missing') + b'~/.config/polarion\n')
        until(b'polarion')
        if access == 'ro':
            os.write(master, b'jj\nj\n')
        else:
            os.write(master, b'jjj\n')
        until(b'Edit polarion')
        # Cancel an access change on the entry that will remain in the draft.
        os.write(master, b'jjj\njj\njjj\n')
        # Open the preceding entry, decline its removal, then confirm removal.
        os.write(master, b'k\njjjj\n')
        until(b'Remove obsolete from the draft?')
        os.write(master, b'n\n\ny\nr')
        until(b'Tool config mounts need Sync and container recreation')
        assert path.read_bytes() == before
        if conflict:
            path.write_bytes(before + b'\n')
        os.write(master, b's')
        until(b'Save the reviewed settings?')
        os.write(master, b'y\n')
        if conflict:
            until(b'configuration changed; reload before applying')
            os.write(master, b'q')
            until(b'Discard unsaved changes?')
            os.write(master, b'y\n')
            assert path.read_bytes() == before + b'\n'
        assert proc.wait(timeout=8) == 0
        if not conflict:
            assert json.loads(path.read_text())['tool_config_mounts'] == [
                {'source': '~/.config/existing ', 'tool': 'renamed', 'access': 'rw'},
                untouched,
                {'source': '~/.config/polarion', 'tool': 'polarion', 'access': access},
            ]
        assert default_path.read_text() == '{"workspaces":[]}'
        assert not (tmp_path / 'mounts').exists()
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)
        os.close(master)


def test_settings_wizard_resolves_relative_config_from_caller(tmp_path):
    home = tmp_path / 'home'
    home.mkdir()
    path = tmp_path / 'override.json'
    path.write_text('{"workspaces":[]}')
    before = path.read_bytes()
    master, slave = pty.openpty()
    env = os.environ | {'ORCAN_HOME': str(home), 'CONFIG': path.name}
    proc = subprocess.Popen(
        [str(ROOT / 'bin/orcan'), 'settings', '--cli'],
        cwd=tmp_path, env=env, stdin=slave, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    os.close(slave)
    try:
        os.write(master, b'n\n' * 5)
        output, _ = proc.communicate(timeout=10)
        assert proc.returncode == 0, output
        assert f'Config file: {path}'.encode() in output
        assert path.read_bytes() == before
    finally:
        os.close(master)
        if proc.poll() is None:
            proc.kill()
            proc.communicate(timeout=5)


def test_ssh_help_returns_to_the_same_plugin_without_writing(tmp_path):
    path=tmp_path/'orcan.config.json'
    path.write_text('{"workspaces":[]}')
    before=path.read_bytes()
    model = tui.SettingsModel(path, home=tmp_path)
    master,slave=pty.openpty()
    fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',28,100,0,0))
    env={**os.environ,'TERM':'xterm-256color','ORCAN_HOME':str(tmp_path),'ORCAN_CONFIG_FILE':str(path),'CONFIG':str(path)}
    env['ORCAN_DATA'] = str(tmp_path / 'data')
    proc=subprocess.Popen([str(ROOT/'bin/orcan'),'settings'],cwd=ROOT,env=env,stdin=slave,stdout=slave,stderr=slave,close_fds=True)
    os.close(slave)
    output=bytearray()
    def until(needle):
        deadline=time.monotonic()+8
        while time.monotonic()<deadline:
            if select.select([master],[],[],0.1)[0]:
                try: chunk=os.read(master,65536)
                except OSError: break
                output.extend(chunk)
                if needle in output:return
            if proc.poll() is not None:break
        raise AssertionError('Missing terminal guidance: '+repr(needle)+': '+repr(bytes(output[-1200:])))
    try:
        until(b'Orcan settings')
        select_row(master, model, 'home', 'plugins')
        until(b'background executor')
        select_row(master, model, 'plugins', 'ssh')
        until(b'Setup help and examples')
        select_row(master, model, 'plugin:ssh', 'help:plugin:ssh')
        until(b'SSH_AUTH_SOCK')
        os.write(master,b'\x1b\x1b ')
        until(b'unsaved')
        os.write(master,b'r')
        until(b'plugins.ssh.enabled')
        os.write(master,b'q')
        until(b'Discard unsaved changes?')
        os.write(master,b'y\n')
        assert proc.wait(timeout=8)==0
        assert path.read_bytes()==before
        assert not (tmp_path/'mounts').exists()
    finally:
        if proc.poll() is None:proc.terminate();proc.wait(timeout=5)
        os.close(master)


@pytest.mark.parametrize("enabled,sync_status", [(False, 0), (True, 0), (False, 7)])
def test_named_desktop_review_confirms_sync(tmp_path, enabled, sync_status):
    """Stop the nested CLI at the sync boundary. Never touch a runtime."""
    home = tmp_path / "instances" / "private"
    home.mkdir(parents=True)
    path = home / "orcan.config.json"
    path.write_text(json.dumps({"workspaces": [], "plugins": {"desktop": {"enabled": enabled}}}))
    guard = tmp_path / "guard"
    guard.write_text(
        """docker() { exit 91; }
if [[ ${1:-} == sync ]]; then
    printf '%s\\n' "$CONFIG" "$ORCAN_CONFIG_FILE" "$ORCAN_HOME" "$ORCAN_NAMED_INSTANCE" > "$REPORT"
    exit "$SYNC_STATUS"
fi
"""
    )
    report = tmp_path / "selected"
    env = {
        "HOME": str(tmp_path),
        "PATH": os.environ["PATH"],
        "ORCAN_INSTANCES_ROOT": str(tmp_path),
        "ORCAN_DATA": str(tmp_path / "data"),
        "TERM": "xterm-256color",
        "BASH_ENV": str(guard),
        "REPORT": str(report),
        "SYNC_STATUS": str(sync_status),
        "PYTHONDONTWRITEBYTECODE": "1",
        "LANG": "C.UTF-8",
    }
    model = tui.SettingsModel(path, home=home)
    master, slave = pty.openpty()
    termios.tcsetwinsize(slave, (24, 80))
    proc = subprocess.Popen(
        [ROOT / "bin/orcan", "--instance", "private", "settings"],
        cwd=tmp_path, env=env, stdin=slave, stdout=slave, stderr=slave,
    )
    os.close(slave)
    until = terminal_output(master, proc)
    try:
        until(b"Orcan settings")
        select_row(master, model, "home", "plugins")
        until(b"Virtual Desktop")
        select_row(master, model, "plugins", "desktop", action=b" ")
        until(b"unsaved")
        os.write(master, b"r")
        until(b"Save and sync reviewed settings")
        assert not report.exists()
        os.write(master, b"s")
        until(b"Save and sync all reviewed settings now?")
        os.write(master, b"y\n")
        until(b"sync failed" if sync_status else b"orcan up")
        assert (proc.wait(timeout=6) != 0) == bool(sync_status)
        assert report.read_text().splitlines() == [str(path), str(path), str(home), "private"]
        assert json.loads(path.read_text())["plugins"]["desktop"]["enabled"] != enabled
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        os.close(master)
