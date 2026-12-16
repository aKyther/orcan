"""Private, same-server return routes for in-session review requests."""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import hmac
import json
import os
import re
import stat
import subprocess
import time
import uuid
from pathlib import Path

ACTIONS = {"request", "reply", "status", "retry", "request-group", "group-status"}
NONCE = "@orcan-review-server-id"
IDENTIFIER = re.compile(r"[a-f0-9]{32}")
PANE = re.compile(r"%[0-9]+")
LIMIT = 128
LIFETIME = 7 * 86400
TEXT_LIMIT = 12_000


def register(commands):
    request = commands.add_parser(
        "request", help="Send a tracked review to one exact tmux window"
    )
    request.add_argument("--base", required=True, help="Local Git base ref")
    request.add_argument("--revision", default="HEAD")
    request.add_argument("--to", required=True)
    request.add_argument("--session", help="Exact session name on this tmux server")
    request.add_argument("--text", required=True, help="Review scope and verification")
    group = commands.add_parser(
        "request-group", help="Send separately scoped tracked reviews"
    )
    group.add_argument("--base", required=True, help="Local Git base ref")
    group.add_argument("--revision", default="HEAD")
    group.add_argument(
        "--reviewer",
        action="append",
        nargs=3,
        required=True,
        metavar=("SESSION", "WINDOW", "SCOPE"),
    )
    group_status = commands.add_parser(
        "group-status", help="Show expected and returned reviews"
    )
    group_status.add_argument("id", nargs="?")
    group_status.add_argument(
        "--results", action="store_true", help="Include saved scopes and results"
    )
    group_status.add_argument("--author-key", help="Original requester's recovery key")
    reply = commands.add_parser(
        "reply", help="Save and deliver the result of a tracked review"
    )
    reply.add_argument("id")
    reply.add_argument("--text", required=True)
    reply.add_argument(
        "--revision", help="Reviewed commit SHA; if supplied, it must match the request"
    )
    status = commands.add_parser(
        "status", help="Show a tracked request and its delivery state"
    )
    status.add_argument("id", nargs="?")
    status.add_argument(
        "--result", action="store_true", help="Include the saved result"
    )
    retry = commands.add_parser("retry", help="Deliver a saved request or result")
    retry.add_argument("id")
    retry.add_argument("--to", help="Explicit replacement return window (author only)")
    retry.add_argument("--session", help="Exact replacement session on this server")
    disposition = retry.add_mutually_exclusive_group()
    disposition.add_argument("--confirmed-unsent", action="store_true")
    disposition.add_argument("--mark-submitted", action="store_true")
    for command in (status, retry):
        command.add_argument("--author-key", help="Original requester's recovery key")


def text(value: str) -> str:
    if (
        not value.strip()
        or len(value.encode()) > TEXT_LIMIT
        or any(not c.isprintable() and c not in "\n\t" for c in value)
    ):
        raise ValueError(
            "Request and result text must be printable and at most 12000 bytes"
        )
    return value


def process_start(pid: str) -> str:
    if not pid.isdecimal():
        raise ValueError("Invalid tmux pane process")
    try:
        return (Path("/proc") / pid / "stat").read_text().rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError) as error:
        raise ValueError(
            "Cannot verify the original pane process on this host"
        ) from error


def same(left, right) -> bool:
    return all(left[key] == right[key] for key in ("pane", "pid", "start", "tty"))


class Server:
    def __init__(self):
        socket, separator, suffix = os.environ.get("TMUX", "").rpartition(",")
        socket, _, expected_pid = socket.rpartition(",")
        pane = os.environ.get("TMUX_PANE", "")
        if (
            not separator
            or not suffix.isdecimal()
            or not PANE.fullmatch(pane)
            or not socket
        ):
            raise ValueError("Tracked review requires an Orcan tmux pane")
        info = Path(socket).lstat()
        if info.st_uid != os.getuid() or not stat.S_ISSOCK(info.st_mode):
            raise ValueError("Tmux socket is not owned by the current user")
        self.command = ["tmux", "-S", socket]
        if self.tmux("display-message", "-p", "#{pid}") != expected_pid:
            raise ValueError("Tmux server changed")
        self.nonce = self.tmux(
            "set-option",
            "-soq",
            NONCE,
            uuid.uuid4().hex,
            ";",
            "show-options",
            "-sv",
            NONCE,
        )
        if not IDENTIFIER.fullmatch(self.nonce):
            raise ValueError("Invalid tracked review server identity")
        self.sender = self.route(pane)

    def tmux(self, *args):
        return subprocess.check_output(
            [*self.command, *args],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=4,
        ).removesuffix("\n")

    def route(self, pane):
        fields = self.tmux(
            "display-message",
            "-p",
            "-t",
            pane,
            f"#{{{NONCE}}}\x1f#{{pane_id}}\x1f#{{pane_pid}}\x1f#{{pane_tty}}\x1f"
            "#{session_id}\x1f#{session_name}\x1f#{window_name}\x1f#{pane_dead}\x1f#{window_id}\x1f#{window_index}",
        ).split("\x1f")
        if (
            len(fields) != 10
            or fields[0] != self.nonce
            or fields[1] != pane
            or fields[7] != "0"
        ):
            raise ValueError("Original tmux pane is unavailable")
        _, _, pid, tty, session, session_name, window, _, window_id, index = fields
        return {
            "pane": pane,
            "pid": pid,
            "start": process_start(pid),
            "tty": tty,
            "session": session,
            "session_name": session_name,
            "window": window,
            "window_id": hashlib.sha256(f"window:{self.nonce}:{window_id}".encode()).hexdigest()[:32]
            if re.fullmatch(r"@[0-9]+", window_id) else None,
            "window_index": int(index) if index.isascii() and index.isdecimal() and len(index) <= 9 else None,
        }

    def select(self, window, session=None, *, allow_current=False):
        target = self.sender["session"]
        if session is not None:
            rows = self.tmux(
                "list-sessions", "-F", "#{session_id}\x1f#{session_name}"
            ).splitlines()
            matches = [
                key
                for key, _, name in (row.partition("\x1f") for row in rows)
                if name == session
            ]
            if len(matches) != 1:
                raise ValueError("Choose one exact session on the current tmux server")
            target = matches[0]
        rows = self.tmux(
            "list-panes", "-s", "-t", target, "-F", "#{pane_id}\x1f#{window_name}"
        ).splitlines()
        matches = [
            key
            for key, _, name in (row.partition("\x1f") for row in rows)
            if name == window
        ]
        if len(matches) != 1:
            raise ValueError("Choose one exact tmux window containing one pane")
        route = self.route(matches[0])
        window_id = self.tmux(
            "display-message", "-p", "-t", route["pane"], "#{window_id}"
        )
        if (
            self.tmux("list-windows", "-a", "-F", "#{window_id}")
            .splitlines()
            .count(window_id)
            != 1
        ):
            raise ValueError("Choose a destination window linked to only one session")
        if not allow_current and same(route, self.sender):
            raise ValueError("Choose a destination other than the current pane")
        return {
            **route,
            "session": target,
            "session_name": session or self.sender["session_name"],
        }

    def ready(self, route):
        pane = route["pane"]
        if not same(self.route(pane), route):
            raise ValueError("Original tmux pane was replaced")
        readiness = self.tmux(
            "display-message",
            "-p",
            "-t",
            pane,
            "#{pane_in_mode}:#{pane_current_command}",
        )
        if readiness not in ("0:codex", "0:claude"):
            raise ValueError(
                "Destination must have a ready Claude or Codex outside copy mode"
            )
        return readiness.split(":")[1]

    def tab_id(self, route):
        identity = [
            self.nonce,
            *(route[key] for key in ("pane", "pid", "start", "tty")),
        ]
        return hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:32]

    def telemetry_identity(self, route):
        name = route["window"]
        return {
            "tab_id": self.tab_id(route),
            "server_id": hashlib.sha256(f"server:{self.nonce}".encode()).hexdigest()[:32],
            "window_id": route.get("window_id"),
            "window_label": name if re.fullmatch(r"[a-zA-Z0-9][-a-zA-Z0-9 ._]{0,63}", name) else None,
            "window_index": route.get("window_index"),
        }

    def send(self, route, command):
        client = self.ready(route)
        pane = route["pane"]
        identity = f"#{{&&:#{{==:#{{{NONCE}}},{self.nonce}}},#{{==:#{{pane_pid}},{route['pid']}}}}}"
        agent = f"#{{==:#{{pane_current_command}},{client}}}"
        ready = "#{&&:" + identity + ",#{&&:#{==:#{pane_in_mode},0}," + agent + "}}"
        if (
            self.tmux(
                "if-shell",
                "-F",
                "-t",
                pane,
                ready,
                command,
                "display-message -p refused",
            )
            == "refused"
        ):
            raise ValueError("Destination changed during delivery")
        return client


def private_root():
    home = Path.home().resolve()
    root = home / ".local/state/orcan-review-routes"
    for path in (home / ".local", home / ".local/state", root):
        path.mkdir(mode=0o700, exist_ok=True)
        info = path.lstat()
        if (
            not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_mode & 0o022
        ):
            raise ValueError(
                "Tracked review state requires user-owned private directories"
            )
    if root.stat().st_mode & 0o077:
        raise ValueError("Tracked review state directory must have mode 0700")
    return root


@contextlib.contextmanager
def lock(path):
    descriptor = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def lock_path(root, category, key):
    # Fixed stripes bound the number of lock files, including after expiry.
    stripe = hashlib.sha256(key.encode()).digest()[0] % 64
    return root / f"{category}-{stripe}.lock"


def prune_expired(root):
    for path in root.glob("*.json"):
        if not IDENTIFIER.fullmatch(path.stem):
            continue
        with lock(lock_path(root, "request", path.stem)):
            record = json.loads(path.read_text())
            if record.get("group_id"):
                continue
            # Other tmux servers may be active for the same Unix user.
            # Expiry cannot establish whether a pasted draft is still present.
            active_reservation = "ambiguous" in (
                record["request_delivery"],
                record.get("result_delivery"),
            )
            if not active_reservation and time.time() - record["created"] >= LIFETIME:
                path.unlink()


def public(record, *, result=False):
    view = {
        key: value
        for key, value in record.items()
        if key not in {"author_key", "scope", "result"}
    }
    if result and "result" in record:
        view["result"] = record["result"]
    return view


def destination_reserved(root, server, target):
    for path in root.glob("*.json"):
        if not IDENTIFIER.fullmatch(path.stem):
            continue
        try:
            candidate = json.loads(path.read_text())
        except FileNotFoundError:
            continue
        if candidate["server"] != server:
            continue
        if candidate["request_delivery"] == "ambiguous" and same(
            candidate["reviewer"], target
        ):
            return True
        destination = candidate.get("return_to", candidate["author"])
        if candidate.get("result_delivery") == "ambiguous" and same(
            destination, target
        ):
            return True
    return False


def observe(
    record,
    kind,
    event_key,
    captured=None,
    *,
    attempt=None,
    payload_bytes=None,
    tab_id=None,
    agent=None,
    destination_session=None,
    server_id=None,
    window_id=None,
    window_label=None,
    window_index=None,
):
    if os.environ.get("ORCAN_DIAGNOSTICS_ENABLED") != "1":
        return
    from orcan.diagnostics import ReviewEvent, emit_review_event, observed_workspace

    emit_review_event(
        ReviewEvent(
            event_id=f"{record['id']}:{event_key}",
            captured=time.time() if captured is None else captured,
            kind=kind,
            request_id=record["id"],
            group_id=record.get("group_id"),
            workspace=observed_workspace(
                session=destination_session or record["author"]["session_name"]
            ),
            mode="tracked",
            reviewer_count=record.get("reviewer_count", 1),
            base_sha=record["base"],
            revision=record["revision"],
            monotonic_seconds=record.get("created_monotonic")
            if kind == "review_started"
            else time.monotonic(),
            attempt=attempt,
            payload_bytes=payload_bytes,
            tab_id=tab_id,
            agent=agent,
            server_id=server_id,
            window_id=window_id,
            window_label=window_label,
            window_index=window_index,
        )
    )


def deliver(server, record, field, target, payload, path, send, save):
    guard = lock_path(path.parent, "pane", server.nonce + target["pane"])
    with lock(guard):
        result = field == "result_delivery"
        prefix = "delivery" if result else "request"
        count = field + "_attempts"
        number = record.get(count, 0) + 1
        record[count] = number
        save(path, record)
        route_facts = {}
        if os.environ.get("ORCAN_DIAGNOSTICS_ENABLED") == "1":
            route_facts = {
                "tab_id": server.tab_id(target),
                "destination_session": target["session_name"],
            }
            try:
                current = server.route(target["pane"])
                if same(current, target):
                    route_facts.update(server.telemetry_identity(current))
                    route_facts["destination_session"] = current["session_name"]
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
        observe(
            record,
            prefix + "_attempted",
            f"{prefix}:attempt:{number}",
            attempt=number,
            **route_facts,
        )
        try:
            if destination_reserved(path.parent, server.nonce, target):
                raise ValueError("Destination has an unresolved review draft")
            server.ready(target)
        except (ValueError, OSError, subprocess.SubprocessError):
            observe(
                record,
                prefix + "_pending",
                f"{prefix}:pending:{number}",
                attempt=number,
                **route_facts,
            )
            return
        record[field] = "ambiguous"
        save(path, record)
        agent = None

        def submit(command):
            nonlocal agent
            agent = server.send(target, command)

        try:
            size = send(server.command, target["pane"], payload, submit)
        except (ValueError, OSError, subprocess.SubprocessError):
            observe(
                record,
                prefix + "_ambiguous",
                f"{prefix}:ambiguous:{number}",
                attempt=number,
                **route_facts,
            )
            return
        record[field] = "submitted"
        save(path, record)
        if os.environ.get("ORCAN_DIAGNOSTICS_ENABLED") == "1":
            observe(
                record,
                prefix + "_submitted",
                f"{prefix}:submitted:{number}",
                attempt=number,
                payload_bytes=size,
                tab_id=server.tab_id(target),
                agent=agent,
                destination_session=target["session_name"],
            )


def run(args, send, resolve_revision, git, save):
    server = Server()
    root = private_root()
    if args.action == "request-group":
        request_group(server, root, args, send, resolve_revision, git, save)
        return
    if args.action == "group-status":
        group_status(server, root, args, save)
        return
    if args.action == "request":
        request(server, root, args, send, resolve_revision, git, save)
        return
    if args.action == "status" and args.id is None:
        if args.result or args.author_key:
            raise ValueError("Select a tracked request ID to read its result")
        views = []
        for path in sorted(root.glob("*.json")):
            if not IDENTIFIER.fullmatch(path.stem):
                continue
            try:
                record = json.loads(path.read_text())
            except FileNotFoundError:
                continue
            if (
                record["server"] == server.nonce
                and (
                    time.time() - record["created"] < LIFETIME
                    or "ambiguous"
                    in (record["request_delivery"], record.get("result_delivery"))
                )
                and any(
                    same(server.sender, record[key]) for key in ("author", "reviewer")
                )
            ):
                views.append(public(record))
        print(json.dumps(views))
        return
    if not IDENTIFIER.fullmatch(args.id):
        raise ValueError("Invalid tracked review request ID")
    path = root / (args.id + ".json")
    # Keep the request inode replaceable without moving its lock.
    with lock(lock_path(root, "request", args.id)):
        try:
            record = json.loads(path.read_text())
        except FileNotFoundError:
            raise ValueError("Unknown tracked review request") from None
        if record["server"] != server.nonce:
            raise ValueError("Request belongs to a different tmux server lifetime")
        if time.time() - record["created"] >= LIFETIME and "ambiguous" not in (
            record["request_delivery"],
            record.get("result_delivery"),
        ):
            raise ValueError("Tracked review request expired")
        author = same(server.sender, record["author"])
        key = getattr(args, "author_key", None)
        if key:
            author |= hmac.compare_digest(
                hashlib.sha256(key.encode()).hexdigest(), record["author_key"]
            )
        respondent = same(server.sender, record["reviewer"])
        if not (author or respondent):
            raise ValueError("This pane is not a participant in the request")
        if args.action == "reply":
            if not respondent or record["request_delivery"] != "submitted":
                raise ValueError(
                    "Only the selected reviewer can reply to a submitted request"
                )
            if args.revision is not None and args.revision != record["revision"]:
                raise ValueError("Result revision does not match the tracked request")
            result = text(args.text)
            if "result" in record:
                if result != record["result"]:
                    raise ValueError(
                        "A different result is already saved; use status or retry"
                    )
                print(json.dumps(public(record)))
                return
            record["result"] = result
            record["returned"] = time.time()
            record["request_delivery"] = "submitted"
            record["result_delivery"] = "pending"
            save(path, record)
            observe(record, "result_saved", "result", record["returned"])
            deliver_result(server, record, path, send, save)
        elif args.action == "retry":
            retry(server, args, author, record, path, send, save)
        print(json.dumps(public(record, result=getattr(args, "result", False))))


def request(server, root, args, send, resolve_revision, git, save):
    scope = text(args.text)
    recipient = server.select(args.to, args.session)
    server.ready(recipient)
    checkout = Path(git(Path.cwd(), "rev-parse", "--show-toplevel")).resolve()
    base = resolve_revision(checkout, args.base)
    revision = resolve_revision(checkout, args.revision)
    identifier = uuid.uuid4().hex
    key = uuid.uuid4().hex
    path = root / (identifier + ".json")
    record = {
        "id": identifier,
        "server": server.nonce,
        "author": server.sender,
        "reviewer": recipient,
        "base": base,
        "revision": revision,
        "created": time.time(),
        "created_monotonic": time.monotonic(),
        "scope": scope,
        "author_key": hashlib.sha256(key.encode()).hexdigest(),
        "request_delivery": "pending",
    }
    with lock(root / "index.lock"):
        recover_groups(root, save)
        prune_expired(root)
        prune_groups(root)
        if (
            sum(
                IDENTIFIER.fullmatch(path.stem) is not None
                for path in root.glob("*.json")
            )
            >= LIMIT
        ):
            raise ValueError(
                "Tracked review storage is full; requests expire after seven days"
            )
        save(path, record)
    observe(record, "review_started", "start", record["created"])
    with lock(lock_path(root, "request", identifier)):
        record = json.loads(path.read_text())
        if record["request_delivery"] == "pending":
            deliver_request(server, record, path, send, save)
    print(json.dumps({**public(record), "author_key": key}))


def group_path(root, identifier):
    return root / ("group-" + identifier + ".json")


def recover_groups(root, save):
    # The atomically published parent is a creation journal until every child
    # exists. Recovery creates missing records only; it never sends a message.
    for path in root.glob("group-*.json"):
        group = json.loads(path.read_text())
        if children := group.pop("initial_children", []):
            for child in children:
                destination = root / (child["id"] + ".json")
                if not destination.exists():
                    save(destination, child)
            save(path, group)


def prune_groups(root):
    for path in root.glob("group-*.json"):
        group = json.loads(path.read_text())
        if time.time() - group["created"] < LIFETIME:
            continue
        identifiers = group["children"]
        locks = {lock_path(root, "request", identifier) for identifier in identifiers}
        with contextlib.ExitStack() as context:
            for guard in sorted(locks):
                context.enter_context(lock(guard))
            children = [
                root / (identifier + ".json")
                for identifier in identifiers
                if (root / (identifier + ".json")).exists()
            ]
            for child in children:
                record = json.loads(child.read_text())
                if "ambiguous" in (
                    record["request_delivery"],
                    record.get("result_delivery"),
                ):
                    break
            else:
                for child in children:
                    child.unlink()
                path.unlink()


def request_group(server, root, args, send, resolve_revision, git, save):
    if not 2 <= len(args.reviewer) <= 8:
        raise ValueError("Choose between two and eight explicit reviewers")
    recipients = []
    for session, window, scope in args.reviewer:
        route = server.select(window, session)
        if any(same(route, peer) for peer, _ in recipients):
            raise ValueError("Choose a distinct pane for each reviewer")
        recipients.append((route, text(scope)))
    checkout = Path(git(Path.cwd(), "rev-parse", "--show-toplevel")).resolve()
    identifier, key = uuid.uuid4().hex, uuid.uuid4().hex
    common = {
        "server": server.nonce,
        "author": server.sender,
        "base": resolve_revision(checkout, args.base),
        "revision": resolve_revision(checkout, args.revision),
        "created": time.time(),
        "created_monotonic": time.monotonic(),
        "author_key": hashlib.sha256(key.encode()).hexdigest(),
    }
    children = [
        {
            **common,
            "id": uuid.uuid4().hex,
            "group_id": identifier,
            "reviewer": route,
            "scope": scope,
            "request_delivery": "pending",
            "reviewer_count": len(recipients),
        }
        for route, scope in recipients
    ]
    group = {
        **common,
        "id": identifier,
        "children": [child["id"] for child in children],
    }
    with lock(root / "index.lock"):
        recover_groups(root, save)
        prune_expired(root)
        prune_groups(root)
        records = sum(
            IDENTIFIER.fullmatch(path.stem) is not None for path in root.glob("*.json")
        )
        if records + len(children) > LIMIT:
            raise ValueError(
                "Tracked review storage is full; requests expire after seven days"
            )
        save(group_path(root, identifier), {**group, "initial_children": children})
        recover_groups(root, save)
    for child in group["children"]:
        path = root / (child + ".json")
        with lock(lock_path(root, "request", child)):
            record = json.loads(path.read_text())
            observe(record, "review_started", "start", record["created"])
            if record["request_delivery"] == "pending":
                deliver_request(server, record, path, send, save)
    print(json.dumps({**group_view(root, group), "author_key": key}))


def group_view(root, group, *, results=False):
    reviews = []
    for identifier in group["children"]:
        try:
            child = json.loads((root / (identifier + ".json")).read_text())
        except FileNotFoundError:
            reviews.append({"id": identifier, "request_delivery": "expired"})
            continue
        view = public(child, result=results)
        if results:
            view["scope"] = child["scope"]
        reviews.append(view)
    return {
        "id": group["id"],
        "base": group["base"],
        "revision": group["revision"],
        "author": group["author"],
        "created": group["created"],
        "expected": len(reviews),
        "returned": sum("returned" in child for child in reviews),
        "submitted": sum(
            child.get("result_delivery") == "submitted" for child in reviews
        ),
        "reviews": reviews,
    }


def group_status(server, root, args, save):
    if args.id is None and (args.results or args.author_key):
        raise ValueError("Select one group to show its saved scopes and results")
    with lock(root / "index.lock"):
        recover_groups(root, save)
    if args.id is None:
        groups = [json.loads(path.read_text()) for path in root.glob("group-*.json")]
        print(
            json.dumps(
                [
                    group_view(root, group)
                    for group in groups
                    if group["server"] == server.nonce
                    and same(server.sender, group["author"])
                ]
            )
        )
        return
    if not IDENTIFIER.fullmatch(args.id):
        raise ValueError("Invalid tracked review group ID")
    try:
        group = json.loads(group_path(root, args.id).read_text())
    except FileNotFoundError:
        raise ValueError("Unknown tracked review group") from None
    key = args.author_key
    authorized = same(server.sender, group["author"]) or (
        key is not None
        and hmac.compare_digest(
            hashlib.sha256(key.encode()).hexdigest(), group["author_key"]
        )
    )
    if group["server"] != server.nonce or not authorized:
        raise ValueError("Only the requester on this server can inspect the group")
    print(json.dumps(group_view(root, group, results=args.results)))


def deliver_request(server, record, path, send, save):
    payload = (
        f"Review {record['revision']} against {record['base']}.\n{record['scope']}\n\n"
        f"Request {record['id']}. Reply with orcan-review reply {record['id']} --text RESULT"
    )
    deliver(
        server,
        record,
        "request_delivery",
        record["reviewer"],
        payload,
        path,
        send,
        save,
    )


def deliver_result(server, record, path, send, save):
    payload = f"Review {record['id']} · {record['revision']}\n{record['result']}"
    target = record.get("return_to", record["author"])
    deliver(server, record, "result_delivery", target, payload, path, send, save)


def retry(server, args, author, record, path, send, save):
    result = "result" in record
    field = "result_delivery" if result else "request_delivery"
    current = record[field]
    if current == "submitted":
        raise ValueError("This delivery was submitted already")
    if not result and not author:
        raise ValueError("Only the requester can retry the review request")
    if current == "ambiguous" and not (args.confirmed_unsent or args.mark_submitted):
        raise ValueError(
            "Inspect the destination before confirming the delivery outcome"
        )
    if args.session and not args.to:
        raise ValueError("A replacement session requires an exact window name")
    if args.to:
        if not author or not result or args.mark_submitted:
            raise ValueError(
                "Only the requester can choose a replacement return window for a saved result"
            )
        destination = server.select(args.to, args.session, allow_current=True)
        history = record.setdefault("retarget_history", [])
        if len(history) >= 16:
            raise ValueError("Request has reached its retarget limit")
        history.append(
            {
                "from": record.get("return_to", record["author"]),
                "to": destination,
                "at": time.time(),
            }
        )
        record["return_to"] = destination
    if args.mark_submitted:
        if current != "ambiguous":
            raise ValueError("Only an uncertain delivery can be marked submitted")
        record[field] = "submitted"
        save(path, record)
        kind = "delivery_confirmed" if result else "request_confirmed"
        observe(
            record,
            kind,
            f"{field}:confirmed:{record.get(field + '_attempts')}",
            attempt=record.get(field + "_attempts"),
        )
        return
    record[field] = "pending"
    save(path, record)
    delivery = deliver_result if result else deliver_request
    delivery(server, record, path, send, save)
