"""Private Collector sink and same-user launch registration."""

import contextlib
import json
import os
import re
import secrets
import socket
import socketserver
import sqlite3
import stat
import struct
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer

from orcan import diagnostics, usage_export
from orcan import interactive_usage as usage
from orcan.review_routes import process_start

MAX_BODY = 1024 * 1024
MAX_LAUNCHES = 256
MAX_TRACES = 1024
COLLECTOR_PORT = 14317
INGEST_PORT = 14318
REGISTRY = "usage-launch.sock"
STANDARD_SCHEMA = re.compile(
    r"https://opentelemetry\.io/schemas/[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}"
)


def standard_schema(node):
    value = node.get("schemaUrl", "")
    return isinstance(value, str) and (
        not value or STANDARD_SCHEMA.fullmatch(value) is not None
    )


def resource_envelopes(payload, key, scope_key):
    # Collector OTTL cannot clear the wrapper schema URLs. Consume only
    # standard or absent schema identifiers, never caller-selected URLs.
    for resource in usage.children(payload, key):
        if standard_schema(resource):
            yield {
                "resource": resource.get("resource"),
                scope_key: [
                    scope
                    for scope in usage.children(resource, scope_key)
                    if standard_schema(scope)
                ],
            }


@dataclass
class Launch:
    id: str
    agent: str
    started_ns: int
    pid: int
    process_start_ticks: str
    exited_at: float | None = None
    anchors: dict = field(default_factory=dict)
    pending: dict = field(default_factory=dict)


def collector_ready():
    try:
        with socket.create_connection(("127.0.0.1", COLLECTOR_PORT), timeout=0.15):
            return True
    except OSError:
        return False


class Registration(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(1)
        try:
            line = self.rfile.readline(1024)
            if not line.endswith(b"\n"):
                return
            request = json.loads(line)
            if not isinstance(request, dict):
                return
            if request.get("kind") == "review":
                self.wfile.write(self.server.sink.review_token.encode() + b"\n")
                return
            agent, workspace, tab_id = (
                request[key] for key in ("agent", "workspace", "tab_id")
            )
            if agent not in usage.VERSIONS or not collector_ready():
                return
            workspace = diagnostics.required_id(workspace)
            tab_id = diagnostics.required_id(tab_id)
            now = time.time()
            pid, uid, _ = struct.unpack(
                "3i",
                self.connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12),
            )
            if uid != os.getuid():
                return
            launch = Launch(
                secrets.token_hex(16),
                agent,
                time.time_ns(),
                pid,
                process_start(str(pid)),
            )
            capability = secrets.token_hex(24)
            sink = self.server.sink
            with sink.lock:
                for key, old in list(sink.launches.items()):
                    try:
                        running = process_start(str(old.pid)) == old.process_start_ticks
                    except (OSError, ValueError, IndexError):
                        running = False
                    if not running and old.exited_at is None:
                        old.exited_at = now
                    if now - old.started_ns / 1e9 >= diagnostics.RETENTION_SECONDS or (
                        old.exited_at is not None and now - old.exited_at >= 10
                    ):
                        del sink.launches[key]
                if len(sink.launches) >= MAX_LAUNCHES:
                    return
                identity = diagnostics.window_identity_values(
                    request.get("server_id"),
                    request.get("window_id"),
                    request.get("window_label"),
                    request.get("window_index"),
                )
                role = diagnostics.identifier(request.get("role_at_launch"))
                with diagnostics.connect(sink.state) as db:
                    db.execute(
                        "INSERT INTO usage_launches (id, captured, agent, workspace, tab_id, "
                        "server_id, window_id, window_label, window_index, role_at_launch) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (launch.id, now, agent, workspace, tab_id, *identity, role),
                    )
                sink.launches[capability] = launch
            self.wfile.write(capability.encode() + b"\n")
        except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
            return


def codex_observations(launch, envelope):
    touched = set()
    for trace, found in usage.codex_spans(envelope):
        if isinstance(found, str):
            launch.anchors.setdefault(trace, found)
            if launch.anchors[trace] != found:
                launch.anchors[trace] = None
        else:
            pending = launch.pending.setdefault(trace, {})
            if len(pending) < 32:
                pending.setdefault(found.span, found)
        touched.add(trace)
    for trace in touched & launch.anchors.keys():
        anchor = launch.anchors[trace]
        completed = launch.pending.pop(trace, {})
        if anchor:
            yield from ((anchor, found) for found in completed.values())
    for collection in (launch.anchors, launch.pending):
        while len(collection) > MAX_TRACES:
            collection.pop(next(iter(collection)))


class Ingest(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(2)
        super().setup()

    def log_message(self, *_):
        pass

    def send_error(self, code, message=None, explain=None):
        self.send_response(code)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        if self.path not in ("/v1/metrics", "/v1/traces", "/v1/logs"):
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if (
                not 0 < length <= MAX_BODY
                or self.headers.get_content_type() != "application/json"
                or self.headers.get("Content-Encoding", "identity") != "identity"
            ):
                self.send_error(400)
                return
            deadline = time.monotonic() + 2
            data = bytearray()
            while len(data) < length and time.monotonic() < deadline:
                chunk = self.rfile.read1(min(65536, length - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
            if len(data) != length:
                self.send_error(400)
                return
            self.server.sink.ingest(self.path, json.loads(data))
        except (OSError, ValueError, TypeError, RecursionError, sqlite3.Error):
            self.send_error(503)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")


class Sink:
    def __init__(self, state):
        self.state = state
        self.launches = {}
        self.review_token = secrets.token_hex(24)
        self.lock = threading.Lock()

    def ingest(self, route, payload):
        if route == "/v1/logs":
            self.ingest_review(payload)
            return
        metric = route == "/v1/metrics"
        key = "resourceMetrics" if metric else "resourceSpans"
        context_key = "orcan.launch" if metric else "env"
        now = time.time()
        with self.lock:
            for resource in resource_envelopes(
                payload, key, "scopeMetrics" if metric else "scopeSpans"
            ):
                capability = usage.attributes(
                    resource.get("resource"), {context_key}
                ).get(context_key)
                if not isinstance(capability, str):
                    continue
                launch = self.launches.get(capability)
                if (
                    not launch
                    or launch.agent != ("claude" if metric else "codex")
                    or now - launch.started_ns / 1e9 >= diagnostics.RETENTION_SECONDS
                ):
                    continue
                envelope = {key: [resource]}
                if metric:
                    observations = (
                        (point.session, point)
                        for point in usage.claude_counters(envelope)
                    )
                else:
                    observations = codex_observations(launch, envelope)
                observations = list(observations)
                if observations:
                    with diagnostics.connect(self.state) as db:
                        db.execute("BEGIN IMMEDIATE")
                        usage.store_observations(db, launch, observations, now)
                        diagnostics.retain(db, now)

    def ingest_review(self, payload):
        events = []
        for resource in resource_envelopes(payload, "resourceLogs", "scopeLogs"):
            key = usage.attributes(resource.get("resource"), {"orcan.review"}).get(
                "orcan.review"
            )
            if not isinstance(key, str) or not secrets.compare_digest(
                key, self.review_token
            ):
                continue
            for scope in usage.children(resource, "scopeLogs"):
                for entry in usage.children(scope, "logRecords"):
                    values = usage.attributes(
                        entry, usage_export.EVENT_FIELDS, numbers=True
                    )
                    try:
                        event = diagnostics.ReviewEvent(**values)
                        diagnostics.review_values("collector", event)
                    except (TypeError, ValueError):
                        continue
                    events.append(event)
        if events:
            runtime = diagnostics.current_runtime()
            with diagnostics.connect(self.state) as db:
                diagnostics.remember_run(db, runtime)
                for event in events:
                    try:
                        diagnostics.remember_event(db, runtime.id, event)
                    except ValueError:
                        continue
                diagnostics.retain(db, time.time())


@contextlib.contextmanager
def serve(state):
    address = state / REGISTRY
    if address.is_socket() and address.lstat().st_uid == os.getuid():
        address.unlink()
    sink = Sink(state)
    with (
        HTTPServer(("127.0.0.1", INGEST_PORT), Ingest) as http,
        socketserver.UnixStreamServer(str(address), Registration) as registry,
    ):
        try:
            address.chmod(stat.S_IRUSR | stat.S_IWUSR)
            threads = []
            for server in (registry, http):
                server.sink = sink
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                threads.append((thread, server))
            yield sink
        finally:
            for thread, server in threads:
                server.shutdown()
                thread.join(timeout=3)
            address.unlink()
