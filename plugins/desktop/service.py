"""One private X server and an authenticated, same-origin noVNC gateway."""

from __future__ import annotations

import base64
import contextlib
import fcntl
import hmac
import http.client
import json
import os
import re
import secrets
import select
import signal
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
STATE = Path("/tmp/orcan-desktop")
ASSETS = Path("/usr/share/novnc")
LOOPBACK = "127.0.0.1"
BRIDGE = (LOOPBACK, 6081)
VNC = (LOOPBACK, 5900)
WEB = 6080


def configuration():
    resolution = os.environ.get("ORCAN_DESKTOP_RESOLUTION")
    port = int(os.environ.get("ORCAN_DESKTOP_PORT", "0"))
    fields = json.loads((PACKAGE / "plugin.json").read_text())["fields"]
    if (
        os.environ.get("ORCAN_DESKTOP_ENABLED") != "1"
        or resolution not in fields["resolution"]["choices"]
        or not 1 <= port <= 65535
        or os.environ.get("DISPLAY") != ":99"
        or os.environ.get("XAUTHORITY") != str(STATE / "Xauthority")
        or os.environ.get("LIBGL_ALWAYS_SOFTWARE") != "1"
    ):
        raise ValueError("Invalid desktop environment")
    return resolution, LOOPBACK if port == 80 else f"{LOOPBACK}:{port}"


def authorization(password):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{32}", password):
        raise ValueError("Invalid desktop password")
    return "Basic " + base64.b64encode(f"orcan:{password}".encode()).decode()


def handshake(key):
    # Rebuild the upgrade request. Never pass browser credentials or
    # arbitrary client headers to the private websockify listener.
    return (
        "GET / HTTP/1.1\r\nHost: 127.0.0.1:6081\r\nUpgrade: websocket\r\n"
        "Connection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Protocol: binary\r\n\r\n"
    ).encode()


class Gateway(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, host, password, vnc_key):
        self.host = host
        self.auth = authorization(password)
        self.vnc_key = vnc_key
        self.slots = threading.BoundedSemaphore(24)
        super().__init__(address, Handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        request.settimeout(8)
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        pass  # Never log request data.


class Handler(BaseHTTPRequestHandler):
    rbufsize = 0

    def log_message(self, format, *args):
        pass

    def reply(self, status, body=b"", mime="text/plain"):
        self.send_response(status)
        if status == 401:
            self.send_header("WWW-Authenticate", 'Basic realm="Orcan Desktop"')
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            f"connect-src 'self' ws://{self.server.host}; img-src 'self' data: blob:; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        host = self.server.host
        origin = self.headers.get_all("Origin", [])
        if (
            self.headers.get_all("Host") != [host]
            or (origin and origin != ["http://" + host])
            or self.headers.get("Sec-Fetch-Site", "none") not in ("none", "same-origin")
        ):
            return self.reply(403)
        if self.path == "/websockify" and not origin:
            return self.reply(403)
        auth = self.headers.get_all("Authorization", [])
        if len(auth) != 1 or not hmac.compare_digest(auth[0].encode(), self.server.auth.encode()):
            return self.reply(401)
        if self.path == "/websockify":
            return self.upgrade()
        if self.path == "/key" and self.headers.get("X-Orcan-Desktop") == "1":
            return self.reply(200, self.server.vnc_key.encode())
        if self.path == "/":
            return self.reply(
                200, (PACKAGE / "index.html").read_bytes(), "text/html; charset=utf-8"
            )
        if self.path == "/desktop.js":
            return self.reply(200, (PACKAGE / "desktop.js").read_bytes(), "text/javascript")
        if re.fullmatch(r"/(?:core|vendor)/[a-zA-Z0-9_./-]+\.js", self.path):
            path = ASSETS / self.path[1:]
            if ".." not in path.parts and path.is_file():
                return self.reply(200, path.read_bytes(), "text/javascript")
        return self.reply(404)

    def upgrade(self):
        key = self.headers.get("Sec-WebSocket-Key", "")
        if (
            self.headers.get("Upgrade", "").lower() != "websocket"
            or self.headers.get("Sec-WebSocket-Version") != "13"
            or not re.fullmatch(r"[a-zA-Z0-9+/]{22}==", key)
        ):
            return self.reply(400)
        with socket.create_connection(BRIDGE, timeout=3) as upstream:
            # noVNC may omit the optional binary subprotocol.
            request = handshake(key)
            if "binary" not in self.headers.get("Sec-WebSocket-Protocol", "").split(", "):
                request = request.replace(b"Sec-WebSocket-Protocol: binary\r\n", b"")
            upstream.sendall(request)
            upstream.settimeout(10)
            while True:
                ready, _, _ = select.select([upstream, self.connection], [], [], 60)
                if not ready:
                    continue
                for source in ready:
                    chunk = source.recv(65536)
                    if not chunk:
                        return
                    target = self.connection if source is upstream else upstream
                    target.sendall(chunk)


def run(*args, data=None):
    subprocess.run(
        args,
        check=True,
        input=data,
        timeout=5,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def probe_wm():
    properties = subprocess.check_output(
        ["/usr/bin/xprop", "-root", "_NET_SUPPORTING_WM_CHECK"],
        stderr=subprocess.DEVNULL,
        timeout=1,
    )
    if not re.search(rb"window id # 0x[1-9a-fA-F]", properties):
        raise OSError("Window manager unavailable")


def private_listeners():
    listeners = subprocess.check_output(
        ["/usr/bin/ss", "-H", "-ltn", "( sport = :5900 or sport = :6081 )"],
        stderr=subprocess.DEVNULL,
        timeout=2,
        text=True,
    )
    addresses = {line.split()[3] for line in listeners.splitlines() if len(line.split()) >= 4}
    if addresses != {"127.0.0.1:5900", "127.0.0.1:6081"}:
        raise OSError("Expected private IPv4 listeners")


def probe_vnc():
    with socket.create_connection(VNC, timeout=1) as sock, sock.makefile("rb") as stream:
        if not stream.read(12).startswith(b"RFB 003.00"):
            raise OSError("VNC banner missing")
        sock.sendall(b"RFB 003.008\n")
        if stream.read(2) != b"\x01\x02":
            raise OSError("Expected VNC password authentication")


def probe_bridge():
    with socket.create_connection(BRIDGE, timeout=1) as sock:
        sock.sendall(handshake(base64.b64encode(secrets.token_bytes(16)).decode()))
        with sock.makefile("rb") as stream:
            if b" 101 " not in stream.readline(256):
                raise OSError("WebSocket unavailable")


def check(host):
    run("/usr/bin/xdpyinfo")
    probe_wm()
    private_listeners()
    probe_vnc()
    probe_bridge()
    auth = authorization((STATE / "password").read_text())
    for headers, expected in (({}, 401), ({"Authorization": auth}, 200)):
        with contextlib.closing(http.client.HTTPConnection(LOOPBACK, WEB, timeout=2)) as conn:
            conn.request("GET", "/", headers={"Host": host, **headers})
            if conn.getresponse().status != expected:
                raise OSError("Gateway unavailable")


def stop(children):
    for proc in reversed(children):
        if proc.poll() is None:
            proc.terminate()
    deadline = time.monotonic() + 3
    for proc in reversed(children):
        try:
            proc.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def serve(resolution, host, stopping):
    STATE.mkdir(mode=0o700, exist_ok=True)
    metadata = STATE.lstat()
    if (
        STATE.is_symlink()
        or not STATE.is_dir()
        or metadata.st_uid != os.getuid()
        or metadata.st_mode & 0o077
    ):
        raise ValueError("Unsafe desktop directory")
    # A second launch must never rotate a running desktop's credentials.
    directory = os.open(STATE, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run_stack(resolution, host, stopping)
    finally:
        os.close(directory)


def run_stack(resolution, host, stopping):
    children = []

    def start(*args):
        children.append(
            subprocess.Popen(
                args,
                cwd=STATE,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        )

    def wait_for(probe):
        for _ in range(50):
            if stopping.is_set() or any(p.poll() is not None for p in children):
                break
            try:
                probe()
                return
            except (OSError, subprocess.SubprocessError):
                stopping.wait(0.1)
        raise OSError("Desktop startup failed")

    password = secrets.token_urlsafe(24)
    vnc_key = secrets.token_urlsafe(6)
    auth = STATE / "Xauthority"
    files = (auth, STATE / "vnc", STATE / "password")
    try:
        for path in files:
            path.unlink(missing_ok=True)
        for path, value in zip(files, ("", vnc_key + "\n", password), strict=True):
            with path.open("x") as output:
                output.write(value)
        run(
            "/usr/bin/xauth",
            "-f",
            str(auth),
            "source",
            "-",
            data=f"add :99 MIT-MAGIC-COOKIE-1 {secrets.token_hex(16)}\n".encode(),
        )
        start(
            "/usr/bin/Xvfb",
            ":99",
            "-screen",
            "0",
            resolution + "x24",
            "-nolisten",
            "tcp",
            "-noreset",
            "-auth",
            str(auth),
        )
        wait_for(lambda: run("/usr/bin/xdpyinfo"))
        run("/usr/bin/glxinfo", "-B")
        start("/usr/bin/openbox", "--sm-disable")
        wait_for(probe_wm)
        start(
            "/usr/bin/x11vnc",
            "-norc",
            "-display",
            ":99",
            "-auth",
            str(auth),
            "-listen",
            LOOPBACK,
            "-no6",
            "-rfbportv6",
            "0",
            "-rfbport",
            str(VNC[1]),
            "-passwdfile",
            str(STATE / "vnc"),
            "-forever",
            "-shared",
            "-nosel",
            "-noremote",
            "-novncconnect",
        )
        wait_for(probe_vnc)
        start("/usr/bin/websockify", "127.0.0.1:6081", "127.0.0.1:5900")
        wait_for(probe_bridge)
        private_listeners()
        with Gateway(("0.0.0.0", WEB), host, password, vnc_key) as server:
            server.timeout = 0.4
            while not stopping.is_set():
                if any(p.poll() is not None for p in children):
                    raise OSError("Desktop process stopped")
                server.handle_request()
    finally:
        stop(children)
        for path in files:
            path.unlink(missing_ok=True)


def main(args):
    os.umask(0o077)
    resolution, host = configuration()
    if args in (["check"], ["password"]):
        check(host)
        if args == ["password"]:
            print((STATE / "password").read_text())
        return
    if args:
        raise ValueError
    stopping = threading.Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stopping.set())
    serve(resolution, host, stopping)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, subprocess.SubprocessError, http.client.HTTPException):
        sys.exit("Virtual Desktop unavailable. Check the image, settings and service status.")
