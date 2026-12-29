"""Run an explicit local JUnit command and emit one bounded result."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from xml.etree.ElementTree import ParseError

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from orcan_executor import reports


def checkout():
    def git(*args):
        return subprocess.check_output(
            ["git", "--no-optional-locks", *args], stderr=subprocess.DEVNULL, timeout=5
        ).strip()

    try:
        revision = git("rev-parse", "--verify", "HEAD").decode("ascii")
        dirty = bool(git("status", "--porcelain", "--untracked-files=normal"))
        return revision, dirty
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None, None


def collect(directory, minimum):
    path = directory / "results.xml"
    if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
        return {"error": "missing or empty JUnit report"}
    if path.stat().st_size > 32 * 1024 * 1024:
        return {"error": "JUnit report exceeds 32 MiB"}
    if list(directory.glob("*.xml")) != [path]:
        return {"error": "unexpected additional XML reports"}
    try:
        counts = reports.junit(directory)
    except (ParseError, ValueError, LookupError, OSError):
        return {"error": "invalid JUnit report"}
    failures = counts.pop("failures")
    if failures:
        counts["cases"] = [f["test"][:120] for f in failures[:3]]
    if counts["tests"] - counts["skipped"] < minimum:
        counts["error"] = "too few non-skipped tests"
    return counts


def main():
    parser = argparse.ArgumentParser(
        prog="orcan-verify",
        description="Run tests here, without isolation or reuse. Use -- COMMAND ... {junit}.",
    )
    parser.add_argument("--json", action="store_true", help="use JSON even for success")
    parser.add_argument("--minimum", type=int, default=1, help="minimum non-skipped tests")
    parser.add_argument(
        "--failure-tail", action="store_true", help="include last 1024 output bytes on failure"
    )
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command
    if command[:1] == ["--"]:
        command = command[1:]
    if args.minimum < 1 or not command or sum(s.count("{junit}") for s in command) != 1:
        parser.error("supply a positive minimum and a command with one {junit} placeholder")

    revision, dirty = checkout()
    result = {"head": revision, "dirty": dirty}
    with tempfile.TemporaryDirectory(prefix="orcan-verify-", dir="/tmp") as tmp:
        directory = Path(tmp)
        argv = [s.replace("{junit}", str(directory / "results.xml")) for s in command]
        started = time.monotonic()
        size = 0
        tail = b""
        try:
            with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
                while chunk := proc.stdout.read(65536):
                    size += len(chunk)
                    if args.failure_tail:
                        tail = (tail + chunk)[-1024:]
            code = proc.returncode
            if code < 0:
                code = 128 - code
        except OSError as exc:
            code = 127 if isinstance(exc, FileNotFoundError) else 126
            result["error"] = os.strerror(exc.errno)
        result.update(
            exit_code=code, output_bytes=size, ms=round((time.monotonic() - started) * 1000)
        )
        if "error" not in result:
            result.update(collect(directory, args.minimum))

    if checkout() != (revision, dirty):
        result["error"] = "checkout changed during verification"
    if result.get("failed") or result.get("errors"):
        code = code or 1
    if "error" in result:
        code = code or 2
    if code and tail:
        result["tail"] = tail.decode("utf-8", errors="replace")
    result["status"] = "FAIL" if code else "PASS"
    if code or args.json:
        print(json.dumps(result, separators=(",", ":")))
    else:
        state = revision[:12] + (" dirty" if dirty else " clean") if revision else "unknown"
        print(
            f"PASS {result['passed']}/{result['tests']} {result['skipped']} skipped "
            f"{state} {result['ms']}ms {size}B"
        )
    return code


if __name__ == "__main__":
    sys.exit(main())
