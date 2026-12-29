"""Measure key-to-PTY latency on a private tmux server with optional synthetic load."""

import argparse
import contextlib
import fcntl
import json
import math
import os
import pty
import select
import struct
import subprocess
import sys
import tempfile
import termios
import time
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[2] / "docker/rootfs/etc/tmux"
PROBE = """
import os, tty
tty.setraw(0)
os.write(1, b'probe-ready\\r\\n')
while os.read(0, 1):
    os.write(1, b'key-received\\r\\n')
"""
LOAD = """
import os, sys, time
os.nice(int(sys.argv[1]))
with open(sys.argv[3], "x"):
    pass
end = time.monotonic() + 30
while time.monotonic() < end:
    if sys.argv[2] == "writer":
        os.write(1, b"synthetic terminal output\\n" * 4)
        time.sleep(0.01)
    else:
        sum(range(10000))
"""


def receive(fd, marker):
    end = time.monotonic() + 4
    data = b""
    while marker not in data:
        if not select.select([fd], [], [], max(0, end - time.monotonic()))[0]:
            raise TimeoutError("tmux did not return the probe marker")
        block = os.read(fd, 8192)
        if not block:
            raise EOFError("tmux disconnected")
        data = data[-len(marker) :] + block


def measure(directory, args):
    cmd = ["tmux", "-S", str(directory / "bench.sock"), "-f", "/dev/null"]
    env = {"PATH": os.environ["PATH"], "TERM": "xterm-256color", "HOME": str(directory)}

    def tmux(*arguments):
        subprocess.run(
            [*cmd, *arguments],
            cwd=directory,
            env=env,
            check=True,
            timeout=5,
            stdout=subprocess.DEVNULL,
        )

    with contextlib.ExitStack() as stack:
        master, slave = pty.openpty()
        stack.callback(os.close, master)
        stack.callback(os.close, slave)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 120, 0, 0))
        stack.callback(
            subprocess.run, [*cmd, "kill-server"], env=env, stderr=subprocess.DEVNULL, timeout=5
        )
        setup = []
        for name in ("options", "keybindings", "theme", "status"):
            setup.extend(["source-file", str(CONFIG / (name + ".conf")), ";"])
        tmux(*setup, "new-session", "-ds", "bench", sys.executable, "-I", "-c", PROBE)
        load = ["worker"] * args.workers + ["writer"] * args.writers
        started = time.monotonic()
        for i, kind in enumerate(load):
            tmux(
                "new-window",
                "-d",
                sys.executable,
                "-I",
                "-c",
                LOAD,
                str(args.nice),
                kind,
                str(directory / f"ready-{i}"),
            )
        while len(list(directory.glob("ready-*"))) < len(load):
            if time.monotonic() - started > 8:
                raise TimeoutError("load generators failed to start")
            time.sleep(0.02)
        with subprocess.Popen(
            [*cmd, "attach", "-t", "bench"],
            stdin=slave,
            stdout=slave,
            stderr=slave,
            env=env,
            cwd=directory,
        ) as client:
            try:
                receive(master, b"probe-ready")
                time.sleep(0.25)
                samples = []
                for _ in range(args.samples):
                    start = time.monotonic_ns()
                    os.write(master, b"k")
                    receive(master, b"key-received")
                    samples.append((time.monotonic_ns() - start) / 1e6)
                    time.sleep(0.03)
                if load and time.monotonic() - started >= 30:
                    raise TimeoutError("sample exceeded the synthetic load window")
            finally:
                client.terminate()
                try:
                    client.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    client.kill()
    samples.sort()
    return {
        f"p{q}_ms": round(samples[math.ceil(q * len(samples) / 100) - 1], 3)
        for q in (50, 95, 99, 100)
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=range(5), default=0)
    parser.add_argument("--writers", type=int, choices=range(13), default=0)
    parser.add_argument("--nice", type=int, choices=range(20), default=0)
    parser.add_argument("--samples", type=int, default=100)
    args = parser.parse_args()
    if not 10 <= args.samples <= 400:
        parser.error("--samples must be 10..400")
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        print(json.dumps(vars(args) | measure(Path(tmp), args)))


if __name__ == "__main__":
    main()
