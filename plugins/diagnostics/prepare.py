"""Prepare the dedicated diagnostics bind before recreation."""

import os
import stat
import sys
from pathlib import Path

state = Path(sys.argv[1])
if state.resolve() != state:
    raise SystemExit(
        "Diagnostics state requires a canonical host path without symlinks."
    )
state.mkdir(mode=0o700, parents=True, exist_ok=True)
metadata = state.lstat()
if (
    not stat.S_ISDIR(metadata.st_mode)
    or state.resolve() != state
    or metadata.st_uid != os.getuid()
    or metadata.st_mode & 0o077
):
    raise SystemExit(
        "Diagnostics state requires a directory owned by the Orcan host user with mode 0700."
    )
