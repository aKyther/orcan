"""Private fixtures for the desktop package. No display, container or host config."""

from __future__ import annotations

import contextlib
import http.client
import importlib.util
import json
import socket
import subprocess
import threading
from unittest.mock import Mock

import pytest
import settings_sync
from orcan import plugins
from orcan.plugin_registry import resolve

from ._plugin_shell import ROOT
from ._plugin_shell import shell as shell  # noqa: PLC0414
from ._scripts_loader import load_script

PACKAGE = ROOT / "plugins/desktop"
spec = importlib.util.spec_from_file_location("desktop_service", PACKAGE / "service.py")
service = importlib.util.module_from_spec(spec)
spec.loader.exec_module(service)
planner = load_script("plugin-plan.py")
ui = load_script("settings_tui.py")


def test_catalog_and_preview(tmp_path):
    path = tmp_path / "orcan.config.json"
    path.write_text('{"workspaces":[]}')
    assert not resolve({})["desktop"]["enabled"]
    model = ui.SettingsModel(path)
    assert any("Virtual Desktop (noVNC)" in label for _, label, _ in ui.rows(model, "plugins"))
    model.toggle_plugin("desktop")
    model.set_plugin("desktop", "resolution", "1600x900")
    assert "Save and sync" in ui.rows(model, "review")[0][1]
    model.save()
    preview = load_script("up-plan.py").preview(path, tmp_path, [])
    assert preview["ports"] == [
        {"plugin": "desktop", "bind": "127.0.0.1", "host": 6080, "container": 6080}
    ]
    cfg = json.loads(path.read_text())
    plan = planner.plan(cfg, [])
    assert plan["ORCAN_DESKTOP_RESOLUTION"] == "1600x900"
    assert not plan["ORCAN_STARTUP_OVERLAY"]
    assert planner.plan(cfg, ["--without", "desktop"])["ORCAN_DESKTOP_ENABLED"] == 0
    assert planner.plan(cfg, ["--resume"], {"WITH_TTYD": "0"})["ORCAN_DESKTOP_ENABLED"] == 0
    saved = {"plugins": json.loads(plan["ORCAN_PLUGINS_JSON"])}
    assert planner.plan({}, ["--resume"], saved)["ORCAN_DESKTOP_ENABLED"] == 1
    assert "password" not in plan["ORCAN_PLUGINS_JSON"]
    model.toggle_plugin("desktop")
    assert model.desktop_changed
    model.save()
    assert not planner.plan(json.loads(path.read_text()), [])["ORCAN_DESKTOP_ENABLED"]
    model.toggle_plugin("redis")
    assert not model.desktop_changed
    assert "sync" not in ui.rows(model, "review")[0][1]


@pytest.mark.parametrize(
    "bad",
    [
        {"resolution": "1280x720;cmd"},
        {"resolution": "0x0"},
        {"host_port": True},
        {"host_port": 0},
        {"host_port": 65536},
        {"bind": "0.0.0.0"},
        {"password": "private"},
    ],
)
def test_bad_values(bad):
    with pytest.raises(ValueError):
        planner.plan({"plugins": {"desktop": bad}}, ["--with", "desktop"])


@pytest.mark.parametrize(
    "other,fields",
    [("ttyd", {"port": port}) for port in (5900, 6080, 6081)]
    + [
        ("ttyd", {"host_port": 6080}),
        ("redis", {"port": 6080}),
        ("diagnostics", {"host_port": 6080}),
        ("network", {"name": "shared"}),
    ],
)
def test_conflict(other, fields):
    cfg = {"plugins": {other: {"enabled": True, **fields}}}
    with pytest.raises(ValueError):
        planner.plan(cfg, ["--with", "desktop"])
    assert not planner.plan(cfg, [])["ORCAN_DESKTOP_ENABLED"]


def test_sync_pins_config_and_preserves_instance(tmp_path, monkeypatch):
    cfg = tmp_path / "nondefault.json"
    monkeypatch.setenv("ORCAN_NAMED_INSTANCE", "private")
    monkeypatch.setenv("CONFIG", "wrong")
    runner = Mock(side_effect=subprocess.CalledProcessError(7, ["sync"]))
    monkeypatch.setattr(settings_sync.subprocess, "run", runner)
    with pytest.raises(SystemExit, match="saved.*sync failed"):
        settings_sync.sync_saved(cfg)
    assert runner.call_args.args[0] == [str(ROOT / "bin/orcan"), "sync"]
    env = runner.call_args.kwargs["env"]
    assert env["CONFIG"] == env["ORCAN_CONFIG_FILE"] == str(cfg)
    assert env["ORCAN_NAMED_INSTANCE"] == "private"


TRANSPORT = r"""
source cli/lib/compose.sh
docker() {
    case "$1" in
      ps) echo "${PUBLICATIONS:-}" ;;
      image) echo "${SUPPORT:-1}" ;;
      port) [[ "$2" == orcan-isolated ]] || exit 91
            echo "6080/tcp -> 127.0.0.1:16080" ;;
      compose) echo "TRANSPORT ${ORCAN_DESKTOP_NAMESPACE:-none} $*" ;;
      *) exit 92 ;;
    esac
}
"""


@pytest.mark.integration
@pytest.mark.parametrize("ttyd", [False, True])
def test_plain_up_and_overrides(shell, tmp_path, ttyd):
    path = tmp_path / "orcan.config.json"
    path.write_text(json.dumps({"workspaces": [], "plugins": {"ttyd": {"enabled": ttyd}}}))
    model = ui.SettingsModel(path)
    model.set_plugin("desktop", "host_port", 16080)
    for saved in (True, False):
        model.toggle_plugin("desktop")
        model.save()
        before = path.read_bytes()
        for override in ("", " --without desktop", " --with desktop"):
            active = override == " --with desktop" if override else saved
            result = shell(
                TRANSPORT + "orcan_cmd_up" + override,
                ORCAN_INSTANCE="isolated",
                ORCAN_NAMED_INSTANCE="isolated",
                CONFIG=str(path),
            )
            assert result.returncode == 0, result.stderr
            command = next(line for line in result.stdout.splitlines() if " up -d" in line)
            assert ("plugins/desktop/compose.yml" in command) == active
            assert ("plugins/ttyd/compose.yml" in command) == ttyd
            assert ("docker-compose.keepalive.yml" in command) != ttyd
            assert "--no-build --pull never" in command
            assert ("named-isolated" in command) == active
            assert ("http://127.0.0.1:16080/" in result.stdout) == active
            assert path.read_bytes() == before
    failure = shell(TRANSPORT + "orcan_cmd_up --with desktop", SUPPORT="old", CONFIG=str(path))
    assert failure.returncode != 0 and "TRANSPORT" not in failure.stdout


@pytest.mark.integration
def test_occupied_host_port(shell, tmp_path):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        path = tmp_path / "orcan.config.json"
        path.write_text(json.dumps({"plugins": {"desktop": {"enabled": True, "host_port": port}}}))
        result = shell(
            TRANSPORT + 'docker() { if [[ "$1" == image ]]; then echo 1; fi; }\norcan_cmd_up',
            CONFIG=str(path),
        )
        assert result.returncode != 0 and "port unavailable" in result.stderr


@pytest.mark.integration
def test_url_only_from_running_instance(shell):
    script = """
source cli/commands/url.sh
orcan_running_container_name() { echo orcan-isolated; }
docker() {
    case "$1 $2" in
        "port orcan-isolated") echo "${BIND}:16080";;
        "exec orcan-isolated") [[ "$*" == *"service.py check" ]];;
        *) return 99;;
    esac
}
orcan_cmd_url --desktop"""
    assert shell(script, BIND="127.0.0.1").stdout.strip() == "http://127.0.0.1:16080/"
    assert shell(script, BIND="0.0.0.0").returncode != 0
    assert shell(script + " --password", BIND="127.0.0.1").returncode != 0


@pytest.mark.integration
@pytest.mark.parametrize("mode", ["ttyd", "keepalive"])
def test_supervisor_dry_run(tmp_path, mode):
    root = ROOT / "docker/rootfs"
    for enabled in ("1", "0"):
        env = {
            "HOME": str(tmp_path),
            "PATH": "/usr/bin:/bin",
            "ORCAN_SUPERVISOR_DRY_RUN": "1",
            "ORCAN_DESKTOP_ENABLED": enabled,
            "ORCAN_SUPERVISOR_MODE": mode,
            "ORCAN_SUPERVISOR_STATE_D": str(tmp_path),
            "ORCAN_SUPERVISOR_PLUGINS_D": str(ROOT / "plugins"),
            "ORCAN_SUPERVISOR_CONF_D": str(root / "etc/orcan/supervisor.d"),
            "ORCAN_SUPERVISOR_CONF_TEMPLATE": str(root / "etc/orcan/supervisord.conf"),
        }
        subprocess.run(["bash", root / "usr/local/bin/orcan-supervisord"], env=env, check=True)
        assert (tmp_path / "programs" / (mode + ".conf")).exists()
        assert (tmp_path / "programs/desktop.conf").exists() == (enabled == "1")


def test_doctor_and_invalid_environment(monkeypatch):
    for name in ("ORCAN_DESKTOP_ENABLED", "DISPLAY", "XAUTHORITY"):
        monkeypatch.delenv(name, raising=False)
    check = Mock(return_value=Mock(returncode=1))
    monkeypatch.setattr(plugins.subprocess, "run", check)
    assert not plugins.check("desktop")["enabled"]
    check.assert_not_called()
    monkeypatch.setenv("ORCAN_DESKTOP_ENABLED", "1")
    assert not plugins.check("desktop")["ready"]
    check.return_value.returncode = 0
    assert plugins.check("desktop")["ready"]
    with pytest.raises(ValueError):
        service.configuration()


@contextlib.contextmanager
def gateway():
    with service.Gateway(("127.0.0.1", 0), "127.0.0.1:16080", "a" * 32, "fixture") as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(2)


def request(server, path, **headers):
    with contextlib.closing(http.client.HTTPConnection(*server.server_address, timeout=2)) as conn:
        conn.request("GET", path, headers={"Host": server.host, **headers})
        response = conn.getresponse()
        return response.status, response.read()


def test_http_and_websocket_gate(monkeypatch, capsys):
    with gateway() as server:
        valid = {"Authorization": server.auth}
        origin = "http://" + server.host
        assert request(server, "/")[0] == 401
        assert request(server, "/", Authorization="Basic invalid")[0] == 401
        assert request(server, "/", Host="hostile", **valid)[0] == 403
        assert request(server, "/", Origin="https://attacker.invalid", **valid)[0] == 403
        assert request(server, "/", **valid)[0] == 200
        assert request(server, "/key", **valid)[0] == 404
        assert request(server, "/key", **valid, **{"X-Orcan-Desktop": "1"}) == (200, b"fixture")
        assert request(server, "/core/../desktop.js", **valid)[0] == 404
        assert request(server, "/websockify", Origin=origin)[0] == 401
        for headers in ({}, {"Origin": "null"}, {"Origin": "http://127.0.0.1:16081"}):
            assert request(server, "/websockify", **headers, **valid)[0] == 403
        assert request(server, "/websockify", Origin=origin, **valid)[0] == 400
        with socket.socket() as upstream:
            upstream.bind(("127.0.0.1", 0))
            upstream.listen()
            upstream.settimeout(3)
            monkeypatch.setattr(service, "BRIDGE", upstream.getsockname())
            received = []

            def stub():
                with upstream.accept()[0] as peer:
                    received.append(peer.recv(4096))
                    peer.sendall(b"HTTP/1.1 101 Switching Protocols\r\n\r\n")

            thread = threading.Thread(target=stub)
            thread.start()
            headers = {"Sec-WebSocket-Version": "13", "Sec-WebSocket-Key": "a" * 22 + "=="}
            assert (
                request(
                    server, "/websockify", Origin=origin, Upgrade="websocket", **headers, **valid
                )[0]
                == 101
            )
            thread.join(3)
            assert received and b"Authorization" not in received[0]
    assert not capsys.readouterr().err


@pytest.mark.parametrize("fail", [False, True])
def test_service_lifecycle_without_display(tmp_path, monkeypatch, fail):
    monkeypatch.setattr(service, "STATE", tmp_path / "private")
    children = []

    def child(args, **kwargs):
        proc = Mock()
        proc.poll.return_value = None
        proc.args = args
        children.append(proc)
        return proc

    monkeypatch.setattr(service.subprocess, "Popen", child)
    monkeypatch.setattr(service, "run", Mock())
    monkeypatch.setattr(service, "probe_vnc", Mock())
    monkeypatch.setattr(service, "probe_wm", Mock())
    monkeypatch.setattr(service, "private_listeners", Mock())
    monkeypatch.setattr(service, "probe_bridge", Mock())
    stopping = threading.Event()
    fake = Mock()

    def handle():
        if fail:
            children[-1].poll.return_value = 1
        else:
            stopping.set()

    fake.handle_request.side_effect = handle
    monkeypatch.setattr(service, "Gateway", lambda *a: contextlib.nullcontext(fake))
    with pytest.raises(OSError) if fail else contextlib.nullcontext():
        service.serve("1280x720", "127.0.0.1:6080", stopping)
    assert len(children) == 4
    assert "-nolisten" in children[0].args and "-nosel" in children[2].args
    assert "127.0.0.1:6081" in children[-1].args
    for proc in children:
        proc.wait.assert_called_once()
    assert not list(service.STATE.iterdir())


@pytest.mark.integration
def test_private_tmux_retains_display(tmp_path):
    import os
    import pty
    import time

    env = {
        "HOME": str(tmp_path),
        "TERM": "xterm-256color",
        "PATH": "/usr/bin:/bin:/usr/local/bin",
        "DISPLAY": ":99",
        "XAUTHORITY": str(tmp_path / "fake"),
        "ORCAN_DESKTOP_ENABLED": "1",
        "LIBGL_ALWAYS_SOFTWARE": "1",
    }
    cmd = [
        "tmux",
        "-S",
        str(tmp_path / "socket"),
        "-f",
        str(ROOT / "docker/rootfs/etc/tmux/options.conf"),
    ]

    def tmux(*args):
        return subprocess.check_output([*cmd, *args], text=True, env=env, timeout=4)

    tmux("new", "-ds", "fixture", "sleep 25")
    try:
        for i in range(2):
            master, slave = pty.openpty()
            proc = subprocess.Popen(
                [*cmd, "attach", "-t", "fixture"],
                env={**env, "DISPLAY": ":invalid", "XAUTHORITY": "/invalid"},
                stdin=slave,
                stdout=slave,
                stderr=slave,
            )
            os.close(slave)
            try:
                for _ in range(50):
                    if tmux("list-clients").strip():
                        break
                    time.sleep(0.04)
                assert tmux("list-clients").strip()
                output = tmp_path / f"display{i}"
                tmux(
                    "new-window",
                    "-dt",
                    "fixture",
                    "/bin/sh",
                    "-c",
                    f'/usr/bin/printenv DISPLAY XAUTHORITY LIBGL_ALWAYS_SOFTWARE > "{output}"',
                )
                for _ in range(50):
                    if output.exists() and output.stat().st_size:
                        break
                    time.sleep(0.04)
                assert output.read_text().splitlines() == [":99", env["XAUTHORITY"], "1"]
                tmux("detach-client", "-s", "fixture")
            finally:
                os.close(master)
                if proc.poll() is None:
                    proc.terminate()
                proc.wait(timeout=4)
    finally:
        tmux("kill-server")


@pytest.mark.integration
def test_watch_play_and_reconnect_js():
    import shutil

    if not shutil.which("node"):
        pytest.skip("Node unavailable")
    source = (PACKAGE / "desktop.js").read_text().split("\n", 1)[1]
    fixture = """
    import assert from 'node:assert/strict';
    const nodes = {}, calls = [];
    globalThis.document = {querySelector(s){return nodes[s] = {setAttribute(){}}}};
    globalThis.location = {host:'127.0.0.1:6080'};
    globalThis.fetch = async () => ({ok:true,text:async ()=>'fixture'});
    class RFB {
      constructor(screen,url,options){calls.push(this);assert.equal(options.shared,true)}
      addEventListener(event,cb){this[event]=cb}
      focus(){}
    }
    """
    checks = """
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(calls[0].viewOnly,true);
    calls[0].connect();
    nodes['#play'].onclick();
    assert.equal(calls[0].viewOnly,false);
    nodes['#watch'].onclick();
    assert.equal(calls[0].viewOnly,true);
    assert.equal(calls.length,1);
    nodes['#play'].onclick();
    calls[0].disconnect();
    await nodes['#retry'].onclick();
    assert.equal(calls[1].viewOnly,true);
    """
    subprocess.run(
        ["node", "--input-type=module"],
        input=fixture + source + checks,
        text=True,
        check=True,
        timeout=5,
    )


@pytest.mark.integration
def test_existing_publication_blocks_before_compose(shell, tmp_path):
    path = tmp_path / "orcan.config.json"
    path.write_text('{"workspaces":[]}')
    result = shell(
        TRANSPORT + "orcan_cmd_up --with desktop",
        CONFIG=str(path),
        ORCAN_INSTANCE="isolated",
        PUBLICATIONS="orcan-other 127.0.0.1:6080->6080/tcp",
    )
    assert result.returncode != 0
    assert "published by another container" in result.stderr
    assert "TRANSPORT" not in result.stdout


def test_listener_and_vnc_probes_fail_closed(monkeypatch):
    commands = Mock(
        return_value="LISTEN 0 1 127.0.0.1:5900 0.0.0.0:*\nLISTEN 0 1 127.0.0.1:6081 0.0.0.0:*"
    )
    monkeypatch.setattr(service.subprocess, "check_output", commands)
    service.private_listeners()
    commands.return_value += "\nLISTEN 0 1 [::]:5900 [::]:*"
    with pytest.raises(OSError):
        service.private_listeners()
    for security in (b"\x01\x02", b"\x01\x01", b"\x02\x01\x02"):
        client, peer = socket.socketpair()
        with peer:
            peer.sendall(b"RFB 003.008\n" + security)
            monkeypatch.setattr(service.socket, "create_connection", Mock(return_value=client))
            if security == b"\x01\x02":
                service.probe_vnc()
            else:
                with pytest.raises(OSError):
                    service.probe_vnc()


def test_defaults_and_no_host_mounts(monkeypatch):
    overlay = (PACKAGE / "compose.yml").read_text()
    assert "volumes:" not in overlay and "command:" not in overlay
    assert "5900" not in overlay and "6081" not in overlay
    assert 'host_ip: "127.0.0.1"' in overlay
    for key, value in {
        "DISPLAY": ":99",
        "XAUTHORITY": "/tmp/orcan-desktop/Xauthority",
        "ORCAN_DESKTOP_ENABLED": "1",
        "ORCAN_DESKTOP_PORT": "6080",
        "ORCAN_DESKTOP_RESOLUTION": "1280x720",
        "LIBGL_ALWAYS_SOFTWARE": "1",
    }.items():
        monkeypatch.setenv(key, value)
    assert service.configuration() == ("1280x720", "127.0.0.1:6080")
    monkeypatch.setenv("ORCAN_DESKTOP_RESOLUTION", "1280x720 -ac")
    with pytest.raises(ValueError):
        service.configuration()


@pytest.mark.integration
def test_desktop_save_freshness_and_plain_start(shell, tmp_path):
    """Use the host generator and stale guard with isolated synthetic paths."""
    import os

    home = tmp_path / "config"
    home.mkdir()
    path = home / "orcan.config.json"
    path.write_text(
        json.dumps(
            {
                "workspaces": [],
                "plugins": {"git": {"enabled": False}, "desktop": {"host_port": 16080}},
            }
        )
    )
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "CONFIG": str(path),
        "ORCAN_HOME": str(home),
        "ORCAN_ROOT": str(ROOT),
        "ORCAN_DATA": str(tmp_path / "data"),
        "ORCAN_RUNTIME_DIR": str(home / "mounts"),
        "ORCAN_INSTANCE": "isolated",
        "ORCAN_NAMED_INSTANCE": "isolated",
        "PYTHONDONTWRITEBYTECODE": "1",
    }

    def generate():
        subprocess.run(
            ["bash", ROOT / "scripts/repository/sync-runtime.sh"],
            env=env,
            cwd=home,
            check=True,
            capture_output=True,
            timeout=20,
        )

    generate()
    start = (
        TRANSPORT
        + """
orcan_startup_check_inputs() { bash "$ORCAN_SCRIPTS/require-generated.sh"; }
orcan_cmd_up
"""
    )
    for enabled in (True, False):
        model = ui.SettingsModel(path, home=home)
        model.toggle_plugin("desktop")
        model.save()
        stale = shell(start, **env)
        assert stale.returncode != 0 and "changed since last" in stale.stderr
        assert "TRANSPORT" not in stale.stdout
        generate()
        started = shell(start, **env)
        assert started.returncode == 0, started.stderr
        assert ("plugins/desktop/compose.yml" in started.stdout) == enabled


def test_sequential_wizard_sync_only_after_confirmation(tmp_path, monkeypatch):
    wizard = load_script("settings-wizard.py")
    path = tmp_path / "chosen.json"
    path.write_text('{"workspaces":[]}')
    saved = Mock()
    monkeypatch.setattr(wizard, "sync_saved", saved)
    monkeypatch.setattr("sys.argv", ["settings-wizard.py", "--config", str(path)])
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    for confirmed in (False, True):

        def answer(label, default=False, allow=confirmed):
            if label.startswith("Save and sync"):
                return allow
            return label.startswith(("Choose startup", "Enable Virtual Desktop")) or default

        monkeypatch.setattr(wizard, "ask_yes_no", answer)
        wizard.main()
        assert resolve(json.loads(path.read_text()))["desktop"]["enabled"] == confirmed
        assert saved.call_count == int(confirmed)
    saved.assert_called_once_with(path)
