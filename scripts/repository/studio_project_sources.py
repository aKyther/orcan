"""Read-only Git and GitHub source lookups for the selected Studio repository."""

from __future__ import annotations

import json
import os
import re
import select
import shutil
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

OID = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})\Z")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z0-9]+\Z")


class Refusal(ValueError):
    def __init__(self, message: str, code: str = "invalid_request"):
        super().__init__(message)
        self.code = code


def git_environment() -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(
            ("GIT_TRACE", "GIT_CONFIG_", "GIT_SSL_NO_VERIFY", "GH_", "GITHUB_")
        )
    }
    for key in (
        "GIT_CONFIG",
        "GIT_DIR",
        "GIT_COMMON_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_NAMESPACE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_SSH",
        "GIT_SSH_COMMAND",
    ):
        env.pop(key, None)
    env.update(
        GIT_TERMINAL_PROMPT="0",
        GIT_SSH_COMMAND="ssh -o BatchMode=yes -o StrictHostKeyChecking=yes",
        GIT_OPTIONAL_LOCKS="0",
    )
    return env


def git_command(repo: Path, *args: str) -> list[str]:
    return [
        "git",
        "-C",
        str(repo),
        "-c",
        "protocol.ext.allow=never",
        "-c",
        "http.sslVerify=true",
        "-c",
        "http.followRedirects=false",
        "-c",
        "core.hooksPath=/dev/null",
        *args,
    ]


def git(
    repo: Path,
    *args: str,
    required: bool = True,
    timeout: int = 8,
    environment: dict[str, str] | None = None,
    strip: bool = True,
) -> str:
    try:
        result = subprocess.run(
            git_command(repo, *args),
            env=git_environment() if environment is None else environment,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        if not required:
            return ""
        raise Refusal(
            "Git did not respond. Check the server connection and Git installation.",
            "git_unavailable",
        ) from None
    if result.returncode:
        if not required:
            return ""
        code = "git_refused"
        message = "Git refused the operation. Refresh and check the checkout or Git access on the server."
        if args[0] in ("fetch", "ls-remote"):
            code = "git_access"
            message = "Git could not read the selected remote. Check Git credentials, SSH trust, CA and network on the server."
        raise Refusal(message, code)
    return result.stdout.strip() if strip else result.stdout


@contextmanager
def lock_branch_at(repo: Path, ref: str, oid: str):
    """Hold Git's own ref lock while attaching HEAD to the reviewed branch."""
    process = subprocess.Popen(
        git_command(repo, "update-ref", "--stdin"),
        env=git_environment(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        bufsize=0,
    )
    try:
        assert process.stdin is not None and process.stdout is not None
        try:
            process.stdin.write(f"start\nverify {ref} {oid}\nprepare\n".encode())
            for expected in (b"start: ok\n", b"prepare: ok\n"):
                readable, _, _ = select.select([process.stdout], [], [], 5)
                if not readable or process.stdout.readline() != expected:
                    raise Refusal(
                        "The branch changed or is busy. Review again.", "stale"
                    )
        except BrokenPipeError:
            raise Refusal(
                "The branch changed or is busy. Review again.", "stale"
            ) from None
        yield
    finally:
        try:
            process.communicate(b"abort\n", timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()


def branch_ref(repo: Path, value: str) -> str:
    ref = f"refs/heads/{value}"
    if (
        not value
        or len(value) > 200
        or value.startswith("-")
        or not git(repo, "check-ref-format", "--normalize", ref, required=False) == ref
    ):
        raise Refusal("Enter a valid branch name.")
    return ref


@dataclass(frozen=True)
class Remote:
    name: str
    url: str
    github: tuple[str, str, str] | None

    @property
    def display(self) -> str:
        return "/".join(self.github) if self.github else self.name


def parse_remote(url: str) -> tuple[str, str, str] | None:
    if not url or url.startswith("-") or any(c.isspace() or ord(c) < 32 for c in url):
        raise Refusal(
            "The configured fetch remote uses an unsupported URL.", "bad_remote"
        )
    if url.startswith("/"):
        return None
    authority = None
    if "://" in url:
        try:
            parts = urlsplit(url)
            if (
                parts.scheme == "file"
                and not parts.netloc
                and parts.path.startswith("/")
                and not parts.query
                and not parts.fragment
            ):
                return None
            if (
                parts.scheme not in ("https", "ssh")
                or not parts.hostname
                or parts.query
                or parts.fragment
                or parts.password is not None
                or (parts.scheme == "https" and parts.username is not None)
            ):
                raise ValueError
            path = parts.path.lstrip("/")
            if parts.port in (None, 443 if parts.scheme == "https" else 22) and (
                parts.scheme == "https" or parts.username == "git"
            ):
                authority = parts.hostname.lower()
        except ValueError:
            raise Refusal(
                "The configured fetch remote uses an unsupported URL.", "bad_remote"
            ) from None
    else:
        match = re.fullmatch(r"(?:([A-Za-z0-9._-]+)@)?([A-Za-z0-9.-]+):([^:]+)", url)
        if not match:
            raise Refusal(
                "The configured fetch remote uses an unsupported transport.",
                "bad_remote",
            )
        user, host, path = match.groups()
        if user == "git":
            authority = host.lower()
    segments = path.removesuffix(".git").split("/")
    if (
        authority
        and HOST.fullmatch(authority)
        and len(segments) == 2
        and all(NAME.fullmatch(item) for item in segments)
    ):
        return authority, segments[0], segments[1]
    return None


def resolve_remote(repo: Path, name: str, *, pr: bool = False) -> Remote:
    if not NAME.fullmatch(name) or name not in git(repo, "remote").splitlines():
        raise Refusal("Choose a configured fetch remote.", "bad_remote")
    raw = git(repo, "config", "--get-all", f"remote.{name}.url").splitlines()
    effective = git(repo, "remote", "get-url", "--all", name).splitlines()
    if len(raw) != 1 or len(effective) != 1:
        raise Refusal(
            "The remote has multiple fetch URLs. Configure one fetch URL or choose a different remote.",
            "ambiguous_remote",
        )
    if raw != effective:
        raise Refusal(
            "The fetch URL is rewritten by Git. Choose a remote with an unambiguous fetch URL.",
            "bad_remote",
        )
    url = effective[0]
    if url.startswith("https://"):
        # A URL-specific Git setting wins over a general command-line default.
        verify = git(
            repo,
            "config",
            "--type=bool",
            "--get-urlmatch",
            "http.sslVerify",
            url,
            required=False,
        )
        redirects = git(
            repo,
            "config",
            "--get-urlmatch",
            "http.followRedirects",
            url,
            required=False,
        )
        if verify == "false" or redirects.lower() not in (
            "",
            "false",
            "no",
            "off",
            "0",
        ):
            raise Refusal(
                "The fetch URL has an unsafe Git TLS or redirect override.",
                "bad_remote",
            )
    identity = parse_remote(effective[0])
    if pr and identity and effective[0].startswith(("git@", "ssh://")):
        # A Git SSH alias may be valid for Git, but is not proof of API authority.
        host = identity[0]
        try:
            ssh = subprocess.run(
                ["ssh", "-G", "-l", "git", host],
                env=git_environment(),
                capture_output=True,
                timeout=5,
                text=True,
                check=False,
            )
            options = dict(
                line.split(" ", 1) for line in ssh.stdout.splitlines() if " " in line
            )
        except (OSError, subprocess.TimeoutExpired):
            options = {}
        if (
            options.get("hostname", "").lower() != host
            or options.get("port") != "22"
            or options.get("user") != "git"
        ):
            raise Refusal(
                "The Git SSH destination is aliased or could not be verified for GitHub metadata.",
                "bad_remote",
            )
    return Remote(name, effective[0], identity)


# These Git settings affect authentication and trust for the already approved
# fetch URL. URL rewrites, includes, alternate commands and verification
# overrides are intentionally absent from the transport repository.
_HTTP_AUTH_OPTIONS = frozenset(
    {
        "extraheader",
        "emptyauth",
        "proxy",
        "proxyauthmethod",
        "proxysslcainfo",
        "proxysslcert",
        "proxysslkey",
        "sslcainfo",
        "sslcapath",
        "sslcert",
        "sslkey",
        "sslcertpasswordprotected",
        "useragent",
    }
)


@contextmanager
def frozen_transport(repo: Path):
    effective = git(
        repo,
        "config",
        "--includes",
        "--null",
        "--get-regexp",
        r"^(credential|http)\.",
        required=False,
        strip=False,
    )
    credentials = []
    for entry in effective.split("\0"):
        key, separator, value = entry.partition("\n")
        if separator and (
            key.startswith("credential.")
            or (
                key.startswith("http.")
                and key.rsplit(".", 1)[-1].lower() in _HTTP_AUTH_OPTIONS
            )
        ):
            credentials.append((key, value))
    env = git_environment()
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    env["GIT_CONFIG_COUNT"] = str(len(credentials))
    for index, (key, value) in enumerate(credentials):
        env[f"GIT_CONFIG_KEY_{index}"] = key
        env[f"GIT_CONFIG_VALUE_{index}"] = value
    object_format = git(repo, "rev-parse", "--show-object-format")
    if object_format not in ("sha1", "sha256"):
        raise Refusal("Git did not report a supported repository object format.")
    with TemporaryDirectory(prefix="orcan-studio-transport-") as directory:
        transport = Path(directory)
        git(
            transport,
            "init",
            "--bare",
            "--template=",
            f"--object-format={object_format}",
            environment=env,
        )
        yield transport, env


def remote_branches(
    repo: Path, remote: Remote, ref: str = "refs/heads/*"
) -> dict[str, str]:
    with frozen_transport(repo) as (transport, env):
        advertised = git(
            transport, "ls-remote", "--refs", "--", remote.url, ref, environment=env
        )
    result = {}
    for line in advertised.splitlines():
        oid, sep, name = line.partition("\t")
        if sep and OID.fullmatch(oid) and name.startswith("refs/heads/"):
            result[name] = oid
    return result


def fetch_reviewed_ref(repo: Path, remote: Remote, ref: str, oid: str) -> None:
    with frozen_transport(repo) as (transport, env):
        objects = repo / ".git" / "objects"
        if not objects.is_dir() or objects.resolve() != objects:
            raise Refusal("The repository has an unsupported Git object directory.")
        env["GIT_OBJECT_DIRECTORY"] = str(objects)
        temporary = "refs/orcan/reviewed"
        git(
            transport,
            "fetch",
            "--no-tags",
            "--no-recurse-submodules",
            "--no-write-fetch-head",
            "--refmap=",
            "--",
            remote.url,
            f"{ref}:{temporary}",
            timeout=35,
            environment=env,
        )
        if git(transport, "rev-parse", "--verify", temporary, environment=env) != oid:
            raise Refusal(
                "The remote branch changed during fetch. Review the new head.", "stale"
            )


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def github_api(remote: Remote, enterprise: str, suffix: str) -> object:
    if not remote.github:
        raise Refusal(
            "The selected remote has no supported GitHub repository address.",
            "bad_remote",
        )
    host, owner, repo = remote.github
    if host != "github.com" and host != enterprise.lower():
        raise Refusal(
            "Authorize this exact Enterprise hostname in Orcan GitHub settings first.",
            "github_host",
        )
    cloud = host == "github.com" or host.endswith(".ghe.com")
    token = os.environ.get("GH_TOKEN" if cloud else "GH_ENTERPRISE_TOKEN", "")
    if not token:
        executable = shutil.which("gh")
        if not executable:
            raise Refusal(
                "Install GitHub CLI on the selected server or configure a repository-scoped host token.",
                "gh_missing",
            )
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith(("GH_", "GITHUB_", "DEBUG"))
        }
        env["GH_PROMPT_DISABLED"] = "1"
        try:
            login = subprocess.run(
                [executable, "auth", "token", "--hostname", host],
                env=env,
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except (subprocess.TimeoutExpired, OSError):
            raise Refusal(
                "Could not check the GitHub CLI login on the selected server.",
                "github_auth",
            ) from None
        if login.returncode == 0:
            token = login.stdout.strip()
    if not re.fullmatch(r"[!-~]{1,2048}", token):
        raise Refusal(
            f"Sign in to GitHub CLI for {host} or configure a repository-scoped host token.",
            "github_auth",
        )
    authority = f"api.{host}" if cloud else f"{host}/api/v3"
    request = Request(
        f"https://{authority}/repos/{owner}/{repo}/pulls{suffix}",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "Orcan-Studio",
        },
    )
    try:
        with build_opener(NoRedirect()).open(request, timeout=8) as response:
            payload = response.read(2_000_001)
            if len(payload) > 2_000_000:
                raise Refusal(
                    "GitHub returned too much data for this lookup.", "github_response"
                )
            return json.loads(payload)
    except HTTPError as error:
        if error.code in (401, 403, 404):
            raise Refusal(
                "GitHub denied access to the repository. Check the login, permissions and repository on the server.",
                "github_auth",
            ) from None
        raise Refusal(
            "GitHub refused the repository lookup or returned a redirect.",
            "github_response",
        ) from None
    except (URLError, OSError) as error:
        import ssl

        reason = getattr(error, "reason", error)
        if isinstance(reason, ssl.SSLCertVerificationError):
            raise Refusal(
                "The server could not verify GitHub's TLS certificate. Install the trusted CA on the server.",
                "github_ca",
            ) from None
        raise Refusal(
            "GitHub is unreachable from the selected server.", "github_network"
        ) from None
    except (ValueError, UnicodeError) as error:
        if isinstance(error, Refusal):
            raise
        raise Refusal(
            "GitHub returned an invalid response.", "github_response"
        ) from None


def pull_request(repo: Path, remote: Remote, item: object) -> dict | None:
    if (
        not isinstance(item, dict)
        or item.get("state") != "open"
        or type(item.get("number")) is not int
        or not 1 <= item["number"] <= 2_147_483_647
    ):
        return None
    assert remote.github
    host, owner, name = remote.github
    base, head = item.get("base"), item.get("head")
    if not isinstance(base, dict) or not isinstance(head, dict):
        return None
    target, source = base.get("repo"), head.get("repo")
    if (
        not isinstance(target, dict)
        or not isinstance(source, dict)
        or type(target.get("id")) is not int
        or target["id"] != source.get("id")
    ):
        return None
    expected = f"{owner}/{name}".lower()
    if any(
        str(record.get("full_name", "")).lower() != expected
        or str(record.get("html_url", "")).lower().rstrip("/")
        != f"https://{host}/{expected}"
        for record in (target, source)
    ):
        return None
    ref, oid = head.get("ref"), head.get("sha")
    if not isinstance(ref, str) or not isinstance(oid, str) or not OID.fullmatch(oid):
        return None
    try:
        branch_ref(repo, ref)
    except Refusal:
        return None
    user = item.get("user")
    return {
        "number": item["number"],
        "title": str(item.get("title", ""))[:240],
        "author": str(user.get("login", ""))[:80] if isinstance(user, dict) else "",
        "branch": ref,
        "commit": oid,
        "repository": f"{owner}/{name}",
        "repository_id": target["id"],
        "url": f"https://{host}/{owner}/{name}/pull/{item['number']}",
    }
