"""Run the regular sync after an explicitly confirmed desktop save."""

import os
import subprocess
from pathlib import Path


def sync_saved(config: Path) -> None:
    # Preserve the selected instance, data paths and home from CLI bootstrap.
    # Pin both config selectors, including when invoked from another cwd.
    selected = str(config.resolve())
    command = Path(__file__).resolve().parents[2] / "bin/orcan"
    try:
        subprocess.run(
            [str(command), "sync"],
            env={**os.environ, "CONFIG": selected, "ORCAN_CONFIG_FILE": selected},
            check=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(
            f"Settings saved to {selected}, but sync failed. Fix the error and retry orcan sync before up."
        ) from error
