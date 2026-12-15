import json
import os
from contextlib import contextmanager
from pathlib import Path

import pytest

from orcan_executor import engine, snapshots, store


def project(tmp_path):
    root = tmp_path / "plain"
    (root / ".orcan").mkdir(parents=True)
    (root / ".orcan/checks.json").write_text(
        json.dumps(
            {"version": 1, "profiles": {"check": {"steps": [{"argv": ["python3", "check.py"]}]}}}
        )
    )
    (root / "check.py").write_text(
        'from pathlib import Path\nassert Path("input.txt").read_text() == "original"\n'
    )
    (root / "input.txt").write_text("original")
    return root


def test_plain_directory_snapshot_is_pinned_isolated_and_reusable(tmp_path):
    source = project(tmp_path)
    (source / ".env").write_text("NEVER_COPY")
    with snapshots.snapshot(source, ["check.py", "input.txt"]) as repository:
        job = engine.submit(repository, "HEAD", "plain", "check", [], 30)
        first_sha = job["sha"]
        first_repository = repository
        assert not (repository / ".env").exists()
    (source / "input.txt").write_text("editing")
    assert engine.run_job(job["id"])["status"] == "passed"
    assert not (source / ".git").exists()
    assert (source / "input.txt").read_text() == "editing"
    (source / "input.txt").write_text("original")
    with snapshots.snapshot(source, ["input.txt", "check.py"]) as repository:
        assert repository == first_repository
        assert engine.git(repository, "rev-parse", "HEAD") == first_sha


@pytest.mark.parametrize(
    "name, diagnostic",
    [
        (".env", "Secret and Git metadata"),
        (".env.local", "Secret and Git metadata"),
        ("runtime.conf", "Secret and Git metadata"),
        (".git/config", "Secret and Git metadata"),
        ("../escape", "Paths must stay within the snapshot"),
    ],
)
def test_sensitive_and_outside_paths_are_rejected_before_read(tmp_path, name, diagnostic):
    source = project(tmp_path)
    with pytest.raises(ValueError, match=diagnostic), snapshots.snapshot(source, [name]):
        pytest.fail("Invalid include reached the snapshot body")
    assert not (snapshots.state_dir() / "snapshots").exists()


def test_source_changed_during_read_leaves_no_snapshot_for_reuse(tmp_path, monkeypatch):
    source = project(tmp_path)
    selected = source / "input.txt"
    real_open = Path.open

    @contextmanager
    def read_then_edit(path, *args, **kwargs):
        with real_open(path, *args, **kwargs) as stream:
            yield stream
        selected.write_text("changed by the editor")

    def open_path(path, mode="r", *args, **kwargs):
        opener = read_then_edit if path == selected and mode == "rb" else real_open
        return opener(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", open_path)
    with (
        pytest.raises(ValueError, match="Source changed during snapshot"),
        snapshots.snapshot(source, ["input.txt"]),
    ):
        pytest.fail("An inconsistent snapshot was made available")

    assert selected.read_text() == "changed by the editor"
    assert not (snapshots.state_dir() / "snapshots").exists()


def test_symlinks_and_oversized_files_are_rejected(tmp_path):
    source = project(tmp_path)
    (source / "linked.py").symlink_to(source / "check.py")
    with pytest.raises(ValueError, match="symlink"):
        with snapshots.snapshot(source, ["linked.py"]):
            pass
    with (source / "large").open("wb") as stream:
        stream.truncate(snapshots.MAX_FILE_BYTES + 1)
    with pytest.raises(ValueError, match="8 MiB"):
        with snapshots.snapshot(source, ["large"]):
            pass


def test_cache_ttl_preserves_referenced_snapshots_then_removes_unreferenced(tmp_path):
    source = project(tmp_path)
    with snapshots.snapshot(source, ["check.py", "input.txt"]) as repository:
        job = engine.submit(repository, "HEAD", "plain", "check", [], 30)
        marker = repository / ".git/orcan-directory-snapshot"
    os.utime(marker, (1, 1))
    assert snapshots.prune_snapshots() == 0
    assert repository.exists()
    with store.database() as db:
        db.execute("DELETE FROM jobs WHERE id=?", (job["id"],))
    assert snapshots.prune_snapshots() == 1
    assert not repository.exists()


def test_explicit_file_selection_is_required(tmp_path):
    source = project(tmp_path)
    with pytest.raises(ValueError, match="explicit"):
        with snapshots.snapshot(source, []):
            pass
