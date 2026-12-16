"""Allowlisted result envelopes for managed review clients."""

import json
import subprocess

VERSIONS = {
    "codex": "codex-cli 0.177.4",
    "claude": "2.1.347 (Claude Code)",
}


def supported(client, executable):
    try:
        version = (
            subprocess.run(
                [executable, "--version"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=2,
                check=True,
            )
            .stdout.decode("ascii")
            .strip()
        )
    except (UnicodeError, OSError, subprocess.SubprocessError):
        return False
    return version == VERSIONS.get(client)


def read_usage(client, output):
    """Return a structured verdict, if any, and validated counters only."""
    verdict = None
    try:
        if client == "codex":
            rows = [json.loads(line) for line in output.splitlines() if line.strip()]
            terminal = [
                row
                for row in rows
                if isinstance(row, dict)
                and row.get("type") in {"turn.completed", "turn.failed"}
            ]
            if len(terminal) != 1 or terminal[0]["type"] != "turn.completed":
                return None, {}
            usage = terminal[0].get("usage")
            cached = "cached_input_tokens"
            written = "cache_write_input_tokens"
        else:
            envelope = json.loads(output)
            if not isinstance(envelope, dict) or envelope.get("type") != "result":
                return None, {}
            if isinstance(envelope.get("result"), str):
                verdict = envelope["result"].encode("utf-8")
            if (
                envelope.get("subtype") != "success"
                or envelope.get("is_error") is not False
            ):
                return verdict, {}
            usage = envelope.get("usage")
            cached = "cache_read_input_tokens"
            written = "cache_creation_input_tokens"
    except (ValueError, UnicodeError, RecursionError):
        return verdict, {}
    if not isinstance(usage, dict):
        return verdict, {}

    def counter(key):
        value = usage.get(key)
        return value if type(value) is int and 0 <= value < 2**63 else None

    input_tokens = counter("input_tokens")
    output_tokens = counter("output_tokens")
    if input_tokens is None or output_tokens is None:
        return verdict, {}
    cached_tokens = counter(cached)
    write_tokens = counter(written)
    if client == "claude":
        # Claude reports uncached input, cache reads and cache creation separately.
        # Combine only when every counter is present.
        if cached_tokens is None or write_tokens is None:
            return verdict, {}
        input_tokens += cached_tokens + write_tokens
    elif cached_tokens is not None and cached_tokens > input_tokens:
        return verdict, {}
    if input_tokens >= 2**63:
        return verdict, {}
    return verdict, {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cached_input_tokens": cached_tokens,
        "cache_write_tokens": write_tokens,
    }
