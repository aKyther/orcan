"""Measure key-to-PTY latency on a private tmux server with optional synthetic load."""

import argparse
import contextlib
import fcntl
import json
import math
import os
import pty
import select
import shutil
import signal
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


def probe(fd):
    start = time.monotonic_ns()
    os.write(fd, b"k")
    receive(fd, b"key-received")
    return start, time.monotonic_ns()


def menu_fixture(directory, env, count):
    # Use the checkout's code even inside an older installed image.
    runtime = CONFIG.parents[1] / "usr/local"
    tool = directory / "orcan-workspaces"
    tool.write_text(
        (runtime / "bin/orcan-workspaces")
        .read_text()
        .replace('"/usr/local/lib"', repr(str(runtime / "lib")))
    )
    tool.chmod(0o700)
    env.update(PATH=f"{directory}:{env['PATH']}", ORCAN_PROJECTS_ROOT=str(directory))
    config = directory / "config.json"
    env["ORCAN_CONFIG"] = str(config)
    names = [f"project-{i}" for i in range(count - 2)] + ["peer", "bench"]
    config.write_text(
        json.dumps(
            {"workspaces": [{"name": name, "root": str(directory / name)} for name in names]}
        )
    )


def menu_sessions(directory, tmux, count):
    menu = CONFIG / "scripts/session-switch.sh"
    tmux("bind-key", "w", "run-shell", f"{menu} #{{q:client_name}}")
    tmux("set-environment", "-t", "bench", "ORCAN_WORKSPACE_NAME", "bench")
    tmux(
        "new-session",
        "-ds",
        "peer",
        "-e",
        "ORCAN_WORKSPACE_NAME=peer",
        sys.executable,
        "-I",
        "-c",
        PROBE.replace("probe-ready", "peer-ready"),
    )
    for i in range(count // 5):
        key = f"{i:064x}"
        folder = directory / ".reviews/default" / key
        folder.mkdir(parents=True, mode=0o700)
        (folder / "name").write_text(f"review-{i}")
        tmux(
            "new-session",
            "-ds",
            f"review-{i}",
            "-e",
            f"ORCAN_QUICK_REVIEW={key}",
            "-e",
            f"ORCAN_WORKSPACE_NAME=review-{i}",
            "sleep 120",
        )


def navigation(fd, count):
    menus, switches = [], []
    for i in range(count + 2):
        key, marker = (b"1", b"probe-ready") if i % 2 else (b"2", b"peer-ready")
        start = time.monotonic_ns()
        os.write(fd, b"\0w")
        receive(fd, b"Search names")
        visible = time.monotonic_ns()
        os.write(fd, key)
        receive(fd, marker)
        end = time.monotonic_ns()
        if i >= 2:
            menus.append((visible - start) / 1e6)
            switches.append((end - visible) / 1e6)
        time.sleep(0.03)
    return {"open": percentiles(menus), "switch": percentiles(switches)}


def measure(directory, args, profile=None):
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
        if args.menu:
            tools = stack.enter_context(
                tempfile.TemporaryDirectory(prefix=".orcan-test.menu-", dir=CONFIG.parents[2])
            )
            menu_fixture(Path(tools), env, args.menu)
        tmux(*setup, "new-session", "-ds", "bench", sys.executable, "-I", "-c", PROBE)
        if args.menu:
            menu_sessions(Path(tools), tmux, args.menu)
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
                if profile:
                    return cargo_samples(directory, args.cargo_bin, profile, master)
                extra = navigation(master, args.samples) if args.menu else {}
                samples = []
                for _ in range(args.samples):
                    start, end = probe(master)
                    samples.append((end - start) / 1e6)
                    time.sleep(0.03)
                if load and time.monotonic() - started >= 30:
                    raise TimeoutError("sample exceeded the synthetic load window")
            finally:
                client.terminate()
                try:
                    client.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    client.kill()
    return percentiles(samples) | extra


def percentiles(samples):
    if not samples:
        raise RuntimeError("no complete key round trips during the measurement")
    samples.sort()
    return {
        f"p{q}_ms": round(samples[math.ceil(q * len(samples) / 100) - 1], 3)
        for q in (50, 95, 99, 100)
    }


# Time the real Cargo dispatch inside the leased wrapper, after locate-project.
# Only the managed runtime root and the timer around the original runner change.
DRIVER = """
import json, os, resource, runpy, sys, time
from pathlib import Path
tool = Path(sys.argv[1])
sys.path.insert(0, str(tool.parents[1] / "lib"))
from orcan import project_runtime
project_runtime.RUNTIME_ROOT = Path.cwd().parent / "runtime"
main = runpy.run_path(str(tool))["main"]
run = main.__globals__["run_with_descendants"]
def timed(command, env, lease, **kwargs):
    if not Path(env["CARGO_TARGET_DIR"]).is_relative_to(project_runtime.RUNTIME_ROOT):
        raise RuntimeError("expected an isolated Cargo target")
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = time.monotonic_ns()
    status = run(command, env, lease, **kwargs)
    end = time.monotonic_ns()
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime
    print(json.dumps(dict(start=start, end=end, cpu_s=round(cpu, 3),
                          nice=os.getpriority(os.PRIO_PROCESS, 0),
                          jobs=env.get("CARGO_BUILD_JOBS"))))
    return status
main.__globals__["run_with_descendants"] = timed
sys.argv = ["orcan-project-tool", "cargo", "build", "--workspace", "--offline", "--quiet"]
sys.exit(main())
"""


def cargo_fixture(directory, profile):
    project = directory / "fixture"
    project.mkdir()
    config = {
        "workspaces": [{"name": "bench", "projects": [{"path": str(project)}]}],
        "performance_profile": profile,
    }
    (directory / "config.json").write_text(json.dumps(config))
    (project / "Cargo.toml").write_text(
        '[workspace]\nmembers = ["unit*"]\nresolver = "2"\n'
        "[profile.dev]\ndebug = 0\nincremental = false\ncodegen-units = 1\n"
    )
    for n in range(8):
        package = project / f"unit{n}"
        (package / "src").mkdir(parents=True)
        (package / "Cargo.toml").write_text(
            f'[package]\nname = "unit{n}"\nversion = "0.1.0"\nedition = "2021"\n'
        )
        (package / "src/lib.rs").write_text(
            "".join(
                f"pub fn mix{i}(x:u64)->u64 {{ x.rotate_left({i % 64}).wrapping_mul({i + n + 1}) ^ x }}\n"
                for i in range(600)
            )
        )
    return project


def during_build(samples, start, end):
    return [(b - a) / 1e6 for a, b in samples if start <= a <= b <= end]


def cargo_samples(directory, tools, profile, master):
    if shutil.disk_usage(directory).free < 256 * 1024**2:
        raise RuntimeError("need 256 MiB free in the private temporary filesystem")
    for parent in directory.parents:
        for name in ("config", "config.toml"):
            try:
                (parent / ".cargo" / name).lstat()
            except FileNotFoundError:
                continue
            raise RuntimeError("an ancestor Cargo configuration could affect the fixture")
    project = cargo_fixture(directory, profile)
    env = {
        "HOME": str(directory),
        "TMPDIR": str(directory),
        "CARGO_HOME": str(directory / "cargo"),
        "ORCAN_CONFIG": str(directory / "config.json"),
        "CARGO_NET_OFFLINE": "true",
        "PATH": f"{tools}:/usr/bin:/bin",
    }
    tool = CONFIG.parents[1] / "usr/local/bin/orcan-python-tool"
    samples = []
    with subprocess.Popen(
        [sys.executable, "-IB", "-c", DRIVER, tool],
        env=env,
        cwd=project,
        stdout=subprocess.PIPE,
        text=True,
        start_new_session=True,
    ) as child:
        try:
            deadline = time.monotonic() + 60
            while child.poll() is None:
                if time.monotonic() > deadline:
                    raise TimeoutError("Cargo trial exceeded 60 seconds")
                samples.append(probe(master))
                time.sleep(0.01)
            if child.returncode:
                raise RuntimeError(f"Cargo trial failed ({child.returncode})")
            report = json.load(child.stdout)
        finally:
            if child.poll() is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGKILL)
    start, end = report.pop("start"), report.pop("end")
    elapsed = (end - start) / 1e9
    measured = during_build(samples, start, end)
    return dict(
        profile=profile,
        samples=len(measured),
        build_s=round(elapsed, 3),
        **report,
        **percentiles(measured),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=range(5), default=0)
    parser.add_argument("--writers", type=int, choices=range(13), default=0)
    parser.add_argument("--nice", type=int, choices=range(20), default=0)
    parser.add_argument("--menu", type=int, choices=(5, 20, 50, 100))
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument(
        "--cargo-bin", type=Path, help="real Rust toolchain bin directory for six offline builds"
    )
    args = parser.parse_args()
    if args.cargo_bin:
        if args.menu or args.workers or args.writers or args.nice or args.samples != 100:
            parser.error("Cargo trials use their own load and sampling window")
        args.cargo_bin = args.cargo_bin.resolve()
        if os.pathsep in str(args.cargo_bin) or not all(
            os.access(args.cargo_bin / name, os.X_OK) and (args.cargo_bin / name).is_file()
            for name in ("cargo", "rustc")
        ):
            parser.error("provide the toolchain directory containing cargo and rustc")
        profiles = ("normal", "balanced", "interactive")
        for profile in (*profiles, *reversed(profiles)):
            with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
                result = measure(Path(tmp), args, profile)
            print(json.dumps(result), flush=True)
        return
    del args.cargo_bin  # Keep the original synthetic benchmark JSON shape.
    if not 10 <= args.samples <= 400:
        parser.error("--samples must be 10..400")
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        print(
            json.dumps(
                {k: v for k, v in vars(args).items() if v is not None} | measure(Path(tmp), args)
            )
        )


if __name__ == "__main__":
    main()
