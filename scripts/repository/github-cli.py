#!/usr/bin/env python3
"""Use the selected Orcan GitHub file profile from its Linux host."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

from config_io import load_config

sys.path.insert(
    0, str(Path(__file__).resolve().parents[2] / "docker/rootfs/usr/local/lib")
)
from orcan.github_profile import launch, prepare, profile_environment
from orcan.plugin_registry import resolve

# This is the Linux binary version whose Secret Service behavior Orcan verifies.
SUPPORTED_VERSION = "2.96.0"


def main(args: list[str]) -> int:
    if sys.platform != "linux":
        raise ValueError("The Orcan GitHub file profile requires Linux gh")
    config, home, *arguments = args
    settings = resolve(load_config(Path(config)))["github"]
    if not (settings["enabled"] and settings["file_profile"]):
        raise ValueError("Enable the GitHub file profile on this Orcan instance first")
    try:
        profile = prepare(Path(home), create=False)
    except FileNotFoundError:
        raise ValueError(
            "Start this Orcan instance with the file profile and sign in inside it first"
        ) from None
    executable = shutil.which("gh")
    if executable is None:
        raise ValueError(f"Install Linux GitHub CLI {SUPPORTED_VERSION} on this host")
    environment = profile_environment(profile)
    result = subprocess.run(
        [executable, "--version"],
        env=environment,
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    if result.returncode or not re.match(
        rf"gh version {re.escape(SUPPORTED_VERSION)}(?:\s|$)", result.stdout
    ):
        raise ValueError(
            f"The Orcan file profile requires Linux GitHub CLI {SUPPORTED_VERSION}"
        )
    return launch(executable, arguments, profile)


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        raise SystemExit(f"orcan gh: {error}") from None
    except KeyboardInterrupt:
        raise SystemExit(130) from None
