"""Quick Review transport. Never fetch in a selected source checkout."""

import json
import os
import re
import select
import subprocess
import time
from pathlib import Path

ERRORS = (ValueError, TypeError, AttributeError, OSError, RuntimeError, subprocess.SubprocessError)


class Refused(ValueError):
    """Only these fixed messages are safe for the terminal."""


def require(condition, message="Unsafe or incomplete Quick Review data"):
    if not condition:
        raise Refused(message)


PART = r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}"
REPO = rf"{PART}/{PART}"
NUMBER = r"[1-9][0-9]{0,9}"
OID = r"[0-9a-f]{40}"


def host():
    value = (os.environ.get("GH_HOST") or "github.com").lower()
    require(
        len(value) <= 253 and re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z0-9-]+", value),
        "Invalid GitHub host",
    )
    return value


def sandbox():
    path = Path(os.environ.get("ORCAN_PROJECTS_ROOT", ""))
    require(
        path.is_absolute()
        and path.name
        and path.resolve(strict=True) == path
        and path.is_dir()
        and str(path).isprintable(),
        "Mounted sandbox unavailable",
    )
    return path


def project(name):
    parts = name.split("/")
    require(1 <= len(parts) <= 4 and all(re.fullmatch(PART, p) for p in parts), "Invalid project")
    path = sandbox() / name
    require(path.resolve(strict=True) == path and path.is_dir(), "Project unavailable")
    return path


def projects():
    root = sandbox()
    pending = [(root, 0)]
    found = []
    budget = 4096
    while pending:
        parent, depth = pending.pop()
        with os.scandir(parent) as entries:
            for entry in entries:
                budget -= 1
                require(budget >= 0, "Sandbox entry limit (4096) exceeded")
                if not re.fullmatch(PART, entry.name) or not entry.is_dir(follow_symlinks=False):
                    continue
                path = Path(entry.path)
                marker = path / ".git"
                if marker.is_symlink():
                    continue
                if marker.is_dir() or marker.is_file():
                    found.append(str(path.relative_to(root)))
                elif depth < 3:
                    pending.append((path, depth + 1))
    return sorted(found)


def run(command, cwd, timeout=15, index=None, *, nul_record=None):
    env = os.environ.copy()
    for name in list(env):
        if name.startswith(("GIT_", "GH_DEBUG")) or name == "DEBUG":
            del env[name]
    env.update(
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_TERMINAL_PROMPT="0",
        GIT_OPTIONAL_LOCKS="0",
        GIT_NO_REPLACE_OBJECTS="1",
        GH_PROMPT_DISABLED="1",
        GH_PAGER="cat",
        LC_ALL="C",
    )
    if index:
        env["GIT_INDEX_FILE"] = index
    limit = 1024 * 1024
    output = bytearray()
    deadline = time.monotonic() + timeout
    with subprocess.Popen(
        command,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as process:
        assert process.stdout is not None
        try:
            while len(output) <= limit:
                left = deadline - time.monotonic()
                require(
                    left > 0 and select.select([process.stdout], [], [], left)[0],
                    "Request timed out",
                )
                block = process.stdout.read1(65536)
                if not block:
                    require(
                        process.wait(timeout=max(0, deadline - time.monotonic())) == 0,
                        "Git or GitHub request failed. Check access, remote and revision.",
                    )
                    if nul_record is not None:
                        require(not output, "Truncated Git index entry")
                        return ""
                    return output.decode().removesuffix("\n")
                if nul_record is None:
                    output.extend(block)
                    continue
                # Bound the unfinished record, not the aggregate index. Keep paths binary.
                rows = block.split(b"\0")
                for row in rows[:-1]:
                    output.extend(row)
                    require(len(output) <= limit, "Git index entry too long")
                    nul_record(bytes(output))
                    output.clear()
                output.extend(rows[-1])
            raise Refused("Response limit exceeded")
        finally:
            if process.poll() is None:
                process.kill()


def git(path, *args, timeout=15, index=None, nul_record=None):
    return run(
        [
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "core.fsmonitor=false",
            "-c",
            "protocol.allow=never",
            "-c",
            "protocol.https.allow=always",
            "-c",
            "http.followRedirects=false",
            "-c",
            "credential.helper=",
            "-c",
            "credential.helper=!gh auth git-credential",
            "-c",
            "gc.auto=0",
            "-c",
            "fetch.fsckObjects=true",
            *args,
        ],
        path,
        timeout,
        index,
        nul_record=nul_record,
    )


def common_dir(name):
    path = project(name)
    marker = path / ".git"
    require(not marker.is_symlink())
    if marker.is_file():
        # A mounted worktree may point outside the sandbox. Never follow it there.
        require(marker.stat().st_size <= 4096)
        line = marker.read_text().strip()
        require(line.startswith("gitdir: "))
        admin = (path / line[8:]).resolve(strict=True)
        require(
            admin.is_relative_to(sandbox())
            and admin.parent.name == "worktrees"
            and admin.parent.parent.name == ".git"
            and (admin / "gitdir").is_file()
            and not (admin / "gitdir").is_symlink()
            and (admin / "gitdir").stat().st_size <= 4096
            and (admin / (admin / "gitdir").read_text().strip()).resolve() == marker
        )
        marker = admin.parent.parent
    cfg = marker / "config"
    require(
        marker.is_dir() and not cfg.is_symlink() and cfg.is_file() and cfg.stat().st_size <= 262144
    )
    return marker


def origin(name):
    cfg = common_dir(name) / "config"
    url = git(
        Path("/"), "config", "--no-includes", "--file", str(cfg), "--get-all", "remote.origin.url"
    )
    match = re.fullmatch(
        rf"(?:https://|ssh://git@){re.escape(host())}/({REPO})/?|git@{re.escape(host())}:({REPO})",
        url,
        re.IGNORECASE,
    )
    require(match, "Origin must match the configured GitHub host without credentials")
    repo = (match[1] or match[2]).removesuffix(".git").lower()
    require(re.fullmatch(REPO, repo))
    return repo


def number(repo, value):
    if re.fullmatch(NUMBER, value):
        return value
    match = re.fullmatch(
        rf"https://{re.escape(host())}/{re.escape(repo)}/pull/({NUMBER})/?", value, re.IGNORECASE
    )
    require(match, "Enter a PR number or matching HTTPS pull URL")
    return match[1]


def api(endpoint, fields, *, timeout=30):
    # Project only identifiers. Do not retain PR text, user data or diagnostics.
    return json.loads(
        run(["gh", "api", "--hostname", host(), endpoint, "--jq", fields], Path("/"), timeout)
    )


def matching_project(url):
    match = re.fullmatch(
        rf"https://{re.escape(host())}/({REPO})/pull/({NUMBER})/?", url, re.IGNORECASE
    )
    require(match, "Invalid pull URL or host")
    candidates = projects()
    require(len(candidates) <= 256, "Too many projects. Select one first.")
    matches = []
    for name in candidates:
        try:
            if origin(name) == match[1].lower():
                matches.append(name)
        except (ValueError, OSError, RuntimeError, subprocess.SubprocessError):
            continue
    require(matches, "No matching project in this sandbox")
    require(len(matches) == 1, "Multiple projects match. Select one first.")
    return matches[0]


def branch(value):
    # Historical records may contain display-only branch names.
    return isinstance(value, str) and 0 < len(value) <= 255 and value.isprintable()


def safe_ref(value):
    # Conservative subset for refs, Git config subsections and display.
    return (
        branch(value)
        and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._/-]*", value)
        and not value.startswith(("refs/", "HEAD/"))
        and value not in ("HEAD", "head")
        and not re.fullmatch(OID, value)
        and ".." not in value
        and all(
            part and not part.startswith(".") and not part.endswith((".", ".lock"))
            for part in value.split("/")
        )
    )


def revisions(repo, pr):
    require(re.fullmatch(REPO, repo) and re.fullmatch(NUMBER, pr))
    row = api(
        f"repos/{repo}/pulls/{pr}",
        "[.number,.html_url,.base.repo.full_name,.base.sha,.head.sha,.base.ref,.head.ref,"
        ".head.repo.full_name,.head.repo.html_url,.head.repo.id,.base.repo.id,.state]",
    )
    require(isinstance(row, list) and len(row) == 12, "Invalid pull request metadata")
    (
        n,
        url,
        source,
        base,
        head,
        base_branch,
        head_branch,
        remote,
        remote_url,
        remote_id,
        base_id,
        state,
    ) = row
    require(
        all(isinstance(x, str) for x in (source, url, base, head, remote, remote_url))
        and re.fullmatch(REPO, remote)
        and remote_url.lower() == f"https://{host()}/{remote.lower()}"
        and all(type(i) is int and i > 0 for i in (remote_id, base_id))
        and (remote_id == base_id) == (remote.lower() == repo)
        and state == "open",
        "Missing or invalid PR source",
    )
    remote = remote.lower()
    require(
        str(n) == pr
        and source.lower() == repo
        and url.lower() == f"https://{host()}/{repo}/pull/{pr}"
        and re.fullmatch(OID, base)
        and re.fullmatch(OID, head)
        and safe_ref(base_branch)
        and safe_ref(head_branch)
        and (remote != repo or base_branch != head_branch),
        "Invalid pull request metadata",
    )
    target = "refs/heads/" + head_branch
    advertised = git(
        Path("/"), "ls-remote", "--refs", f"https://{host()}/{remote}.git", target, timeout=30
    )
    require(advertised == f"{head}\t{target}", "PR source branch missing or changed. Check again.")
    return base, head, base_branch, head_branch, remote, remote_id, base_id


def inbox():
    rows = api(
        "search/issues?q=is%3Apr+is%3Aopen+review-requested%3A%40me&per_page=50",
        "[.items[].html_url]",
    )
    require(isinstance(rows, list) and len(rows) <= 50)
    for url in rows:
        match = re.fullmatch(
            rf"https://{re.escape(host())}/({REPO})/pull/({NUMBER})", url, re.IGNORECASE
        )
        if match:
            yield match[1].lower(), match[2]


DEPTHS = (8, 32, 128, 512, 1024)


def complete(store, base, head):
    # A shallow commit in either exclusive set could conceal another common
    # ancestor or missing side-branch commits. Shared cuts cannot affect the diff.
    from orcan.quick_registry import read

    path = store / "shallow"
    if os.path.lexists(path):
        boundary = set(read(path).splitlines())
        require(all(re.fullmatch(OID, line) for line in boundary))
        if boundary.intersection(git(store, "rev-list", base + "..." + head).splitlines()):
            return False
    return bool(git(store, "merge-base", base, head))


def fetch(store, repo, pr, base, head):
    import tempfile

    # --depth on an existing store can shorten earlier generations after
    # a rebase. Import only the verified pins through Git's shallow protocol.
    if not git(store, "for-each-ref", "--count=1", "--format=%(refname)", "refs/quick/pins"):
        download(store, repo, pr, base, head)
        return
    with tempfile.TemporaryDirectory(dir=store.parent) as tmp:
        stage = Path(tmp)
        git(stage, "init", "--bare", "--template=")
        download(stage, repo, pr, base, head)
        refs = [f"refs/quick/pins/{sha}:refs/quick/pins/{sha}" for sha in sorted({head, base})]
        local = (
            "-c",
            "protocol.file.allow=always",
            "-c",
            "protocol.https.allow=never",
            "fetch",
            "--update-shallow",
            "--no-tags",
            "--no-recurse-submodules",
            "--no-write-fetch-head",
        )
        git(store, *local, stage.as_uri(), *refs, timeout=120)
        if not complete(store, base, head):
            # Extend a previous short boundary from the bounded local stage.
            git(store, *local, f"--deepen={DEPTHS[-1]}", stage.as_uri(), base, head, timeout=120)
            require(complete(store, base, head), "Incomplete imported PR history")


def download(store, repo, pr, base, head):
    # A killed fetch may have left an unrelated tip under the old destination.
    incoming = "refs/quick/incoming/" + os.urandom(16).hex()
    for depth in DEPTHS:
        git(
            store,
            "fetch",
            "--no-tags",
            "--no-recurse-submodules",
            "--no-write-fetch-head",
            f"--depth={depth}",
            f"https://{host()}/{repo}.git",
            f"refs/pull/{pr}/head:{incoming}",
            base,
            timeout=120,
        )
        actual = git(store, "rev-parse", incoming)
        # Keeping an up-to-date destination ref lets fetch omit the pull tip
        # on the next depth request, leaving its side branches truncated.
        git(store, "update-ref", "-d", incoming, actual)
        require(actual == head, "PR changed during fetch. Retry.")
        for sha in (head, base):
            require(git(store, "cat-file", "-t", sha) == "commit")
        if complete(store, base, head):
            for sha in (head, base):
                git(store, "update-ref", f"refs/quick/pins/{sha}", sha)
            return
    raise Refused(f"Cannot prove complete PR history at depth {DEPTHS[-1]}. Fetch stopped.")
