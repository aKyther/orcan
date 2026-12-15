"""Shared-queue routing and independent worker liveness, including real Celery execution."""

import fcntl
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from contextlib import ExitStack
from unittest.mock import Mock

import pytest
from conftest import commit

from orcan_executor import cli, engine, readiness, settings, store, tasks


@pytest.mark.parametrize("workers", [1, 2, 3, 4, 5, 10])
def test_shared_queue_ignores_profile_lane(repo, monkeypatch, workers):
    monkeypatch.setenv("ORCAN_EXECUTOR_WORKERS", str(workers))
    path = repo / ".orcan/checks.json"
    config = json.loads(path.read_text())
    config["profiles"]["quality"]["lane"] = "heavy"
    path.write_text(json.dumps(config))
    commit(repo)
    job = engine.submit(repo, "HEAD", "shared", "quality", [], 30)
    assert job["lane"] == "default"
    send = Mock()
    monkeypatch.setattr(tasks.verify, "apply_async", send)
    monkeypatch.setattr(readiness, "lanes", lambda: {"default": {"ready": True}})
    cli.enqueue(job["id"])
    assert send.call_args.kwargs["queue"] == settings.queue_name()


@pytest.mark.parametrize("count", [5, 10])
def test_each_worker_needs_its_own_lease_and_lock(monkeypatch, count):
    monkeypatch.setenv("ORCAN_EXECUTOR_WORKERS", str(count))
    root = settings.state_dir()
    root.mkdir()
    leases = {
        readiness.worker_lease(settings.queue_name(), slot): store.now() for slot in range(1, count+1)
    }
    monkeypatch.setattr(readiness.events, "client", lambda: Mock(get=leases.get))
    with ExitStack() as stack:
        for slot in (1, 2):
            handle = stack.enter_context((root / readiness.worker_lock("default", slot)).open("a"))
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert (
            readiness.lanes()["default"]["ready_workers"] == 2
        )  # Slot 3 lease alone is insufficient.
        del leases[readiness.worker_lease(settings.queue_name(), 1)]
        lane = readiness.lanes()["default"]
        assert lane["ready_workers"] == 1 and lane["configured_workers"] == count
        assert lane["ready"]  # Slot 2 survives slot 1 shutdown.
        assert store.board()["worker_running"]


@pytest.mark.parametrize("value", ["0", "11", "true"])
def test_runtime_rejects_invalid_worker_count(monkeypatch, value):
    monkeypatch.setenv("ORCAN_EXECUTOR_WORKERS", value)
    with pytest.raises(ValueError):
        settings.effective()


def test_runtime_rejects_combined_pool_and_split_lanes(monkeypatch):
    monkeypatch.setenv("ORCAN_EXECUTOR_WORKERS", "5")
    monkeypatch.setenv("ORCAN_EXECUTOR_SPLIT_LANES", "1")
    with pytest.raises(ValueError, match="split lanes"):
        settings.effective()


def wait_until(predicate, description, timeout=40):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.05)
    pytest.fail(f"Isolated worker pool timed out waiting for {description}")


def test_five_real_workers_share_queue_and_survive_one_shutdown(repo, tmp_path, monkeypatch):
    if not shutil.which("redis-server"):
        pytest.skip("redis-server unavailable")
    import redis

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    monkeypatch.setenv("ORCAN_EXECUTOR_BROKER_URL", f"redis://127.0.0.1:{port}/0")
    monkeypatch.setenv("ORCAN_EXECUTOR_WORKERS", "5")
    monkeypatch.setenv("ORCAN_EXECUTOR_MAX_RUNNING", "5")
    gate = tmp_path / "gate"
    gate.mkdir()
    release = tmp_path / "release-jobs"
    # The parent releases jobs only after five workers reach the barrier.
    (repo / "check.py").write_text(
        "import time\nfrom pathlib import Path\n"
        f"gate = Path({str(gate)!r})\n"
        f"release = Path({str(release)!r})\n"
        "(gate / Path.cwd().parent.name).touch()\n"
        "while not release.exists(): time.sleep(0.05)\n"
    )
    commit(repo)
    processes = []
    with ExitStack() as stack:

        def spawn(argv, name):
            log = stack.enter_context((tmp_path / (name + ".log")).open("w"))
            process = subprocess.Popen(argv, env=dict(os.environ), stdout=log, stderr=log)
            processes.append(process)
            return process

        try:
            spawn(
                [
                    "redis-server",
                    "--bind",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--save",
                    "",
                    "--appendonly",
                    "no",
                    "--dir",
                    str(tmp_path),
                ],
                "redis",
            )
            connection = redis.Redis.from_url(settings.broker_url())

            def redis_ready():
                try:
                    return connection.ping()
                except redis.exceptions.ConnectionError:
                    return False

            wait_until(redis_ready, 'Redis startup')
            workers = [
                spawn(
                    [sys.executable, "-m", "orcan_executor.cli", "worker", "--slot", str(slot)],
                    f"worker-{slot}",
                )
                for slot in (1, 2, 3, 4, 5)
            ]
            wait_until(
                lambda: readiness.lanes()["default"]["ready_workers"] == 5,
                "five worker leases",
            )
            jobs = [engine.submit(repo, "HEAD", f"pool-{n}", "quality", [], 90) for n in range(5)]
            job_ids = [job["id"] for job in jobs]

            def publish(*job_ids):
                # Celery may already have cached its original broker in pytest.
                sender = subprocess.run(
                    [
                        sys.executable,
                        "-c",
                        "import sys\n"
                        "from orcan_executor.cli import enqueue\n"
                        "from orcan_executor.tasks import app\n"
                        "from orcan_executor.settings import broker_url\n"
                        "assert app.conf.broker_url == broker_url()\n"
                        "for job_id in sys.argv[1:]: enqueue(job_id)\n",
                        *job_ids,
                    ],
                    env=dict(os.environ),
                    capture_output=True,
                    text=True,
                    timeout=20,
                    check=False,
                )
                assert sender.returncode == 0, sender.stderr[-1500:]

            def job_states(*ids):
                statuses = {job_id: store.get(job_id)["status"] for job_id in ids}
                assert not set(statuses.values()) & (store.TERMINAL - {"passed"}), statuses
                return statuses

            def reached_barrier():
                statuses = job_states(*job_ids)
                return set(statuses.values()) == {"running"} and len(list(gate.iterdir())) == 5

            def all_passed(*ids):
                return set(job_states(*ids).values()) == {"passed"}

            publish(*job_ids)
            wait_until(reached_barrier, "all five jobs running together")
            release.touch()
            wait_until(lambda: all_passed(*job_ids), "five verified results")
            assert all(store.get(job_id)["attempts"] == 1 for job_id in job_ids)
            workers[0].terminate()
            workers[0].wait(timeout=10)
            lane = readiness.lanes()["default"]
            assert lane["ready_workers"] == 4 and lane["ready"]
            job = engine.submit(repo, "HEAD", "after-stop", "quality", [], 30)
            publish(job["id"])
            wait_until(lambda: all_passed(job["id"]), "verification after worker shutdown")
            connection.close()
        finally:
            for process in reversed(processes):
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()


def test_shared_pool_defaults_to_three_workers_and_three_slots(monkeypatch):
    monkeypatch.delenv('ORCAN_EXECUTOR_MAX_RUNNING', raising=False)
    assert settings.worker_count() == 3
    assert settings.max_running() == 3
