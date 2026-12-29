"""Instance defaults for selected builds launched by the project tool wrapper."""

import os
from pathlib import Path

PROFILES = {"normal": None, "balanced": (5, 2), "interactive": (10, 1)}
CARGO_COMMANDS = {"build", "b", "test", "t", "check", "c", "bench"}
JVM_TASKS = {
    "gradle": {"build", "assemble", "check", "test", "classes", "compileJava", "compileScala"},
    "sbt": {"compile", "test", "package", "assembly", "Test/compile"},
}


def profile_name(config):
    name = config.get("performance_profile", "normal")
    if not isinstance(name, str) or name not in PROFILES:
        raise ValueError("performance_profile must be normal, balanced or interactive")
    return name


def cargo_build(args):
    # Recognize the subcommand, never a flag value or a program argument.
    options = args[: args.index("--")] if "--" in args else args
    if any(arg in {"-h", "--help", "-V", "--version", "--list"} for arg in options):
        return False
    if options and options[0].startswith("+"):
        options = options[1:]
    for arg in options:
        if arg not in {
            "-q",
            "--quiet",
            "-v",
            "-vv",
            "--verbose",
            "--locked",
            "--offline",
            "--frozen",
        }:
            return arg in CARGO_COMMANDS
    return False


def cargo_config_present(options, env):
    # Either build.jobs or [env] can set lower limits. Never read project config.
    if any(arg.partition("=")[0] == "--config" for arg in options):
        return True
    cwd = Path.cwd()
    folders = [Path(env["CARGO_HOME"]), *(path / ".cargo" for path in (cwd, *cwd.parents))]
    for folder in folders:
        for name in ("config.toml", "config"):
            try:
                (folder / name).lstat()
            except FileNotFoundError:
                continue
            except OSError:
                return True
            return True
    return False


def apply(profile, tool, args, cargo_args, env, *, explicit=False):
    limits = PROFILES[profile]
    if limits is None:
        return
    if not explicit:
        if cargo_args is not None:
            if not cargo_build(cargo_args):
                return
        else:
            tasks = JVM_TASKS.get(tool.removesuffix("w"), set())
            if not args or not all(arg in tasks for arg in args):
                return
    nice, threads = limits
    if os.getpriority(os.PRIO_PROCESS, 0) < nice:
        os.setpriority(os.PRIO_PROCESS, 0, nice)
    if cargo_args is None:
        return
    options = cargo_args[: cargo_args.index("--")] if "--" in cargo_args else cargo_args
    if not explicit and cargo_config_present(options, env):
        return
    job_flags = any(arg.startswith("-j") or arg.partition("=")[0] == "--jobs" for arg in options)
    if explicit or not (job_flags or "MAKEFLAGS" in env or "CARGO_MAKEFLAGS" in env):
        env.setdefault("CARGO_BUILD_JOBS", str(threads))
    if explicit or not any(arg.partition("=")[0] == "--test-threads" for arg in cargo_args):
        env.setdefault("RUST_TEST_THREADS", str(threads))
    if explicit or "RAYON_RS_NUM_CPUS" not in env:
        env.setdefault("RAYON_NUM_THREADS", str(threads))
