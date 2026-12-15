"""Tests for ephemeral cockpit reconnect state."""

from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location(
    "cockpit_state", ROOT / "plugins/cockpit" / "src" / "orcan_cockpit" / "state.py"
)
assert SPEC is not None and SPEC.loader is not None
state = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(state)


class CockpitStateTests(unittest.TestCase):
    def test_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "last-session"
            with mock.patch.dict(os.environ, {"ORCAN_COCKPIT_STATE_PATH": str(path)}):
                self.assertIsNone(state.read_last_session())
                state.remember_session("workspace-one")
                self.assertEqual(state.read_last_session(), "workspace-one")
                self.assertEqual(state.read_recent_sessions(), ["workspace-one"])

    def test_recent_sessions_are_newest_first_and_unique(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "last-session"
            with mock.patch.dict(os.environ, {"ORCAN_COCKPIT_STATE_PATH": str(path)}):
                state.remember_session("one")
                state.remember_session("two")
                state.remember_session("one")
                self.assertEqual(state.read_recent_sessions(), ["one", "two"])
                self.assertEqual(state.previous_recent_session("one"), "two")
                self.assertEqual(state.previous_recent_session("two"), "one")
                self.assertEqual(state.previous_recent_session("missing"), "one")

    def test_invalid_state_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "last-session"
            path.write_text("one\ntwo\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"ORCAN_COCKPIT_STATE_PATH": str(path)}):
                self.assertIsNone(state.read_last_session())

    def test_unwritable_last_session_still_updates_recent_sessions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "directory"
            directory.mkdir()
            with mock.patch.dict(
                os.environ,
                {
                    "ORCAN_COCKPIT_STATE_PATH": str(directory),
                    "ORCAN_COCKPIT_RECENT_SESSIONS_PATH": str(Path(tmp) / "recent"),
                },
            ):
                state.remember_session("workspace-one")
                self.assertIsNone(state.read_last_session())
                self.assertEqual(state.read_recent_sessions(), ["workspace-one"])
            self.assertTrue(directory.is_dir())
            self.assertEqual(sorted(path.name for path in Path(tmp).iterdir()), ["directory", "recent"])


if __name__ == "__main__":
    unittest.main()


def test_oversized_reconnect_files_are_rejected(tmp_path, monkeypatch):
    path = tmp_path / "state"
    monkeypatch.setenv("ORCAN_COCKPIT_STATE_PATH", str(path))
    path.write_text("x" * 100000)
    assert state.read_last_session() is None
    path.with_name("state-recent").write_text('["' + "x" * 100000 + '"]')
    assert state.read_recent_sessions() == []
