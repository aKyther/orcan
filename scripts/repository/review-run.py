"""Host entry point for controlled agent review."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "docker/rootfs/usr/local/lib"))

from orcan.review import main

main()
