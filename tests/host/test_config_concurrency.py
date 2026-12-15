"""Real cooperating processes cannot both commit the same config revision."""

import multiprocessing

import config_io
import pytest

pytestmark = pytest.mark.integration


def write_snapshot(path, ready, result, name):
    snapshot = config_io.load_config(path)
    snapshot[name] = True
    ready.wait(timeout=10)
    try:
        config_io.dump_config(path, snapshot)
        result.put((name, "saved"))
    except ValueError as error:
        result.put((name, str(error)))

def test_simultaneous_writers_commit_only_one_revision(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"original": "keep"}\n')
    context = multiprocessing.get_context("fork")
    ready, result = context.Barrier(2), context.Queue()
    processes = [
        context.Process(target=write_snapshot, args=(path, ready, result, name))
        for name in ("one", "two")
    ]
    try:
        for process in processes:
            process.start()
        outcomes = dict(result.get(timeout=10) for _ in processes)
        winner, = [name for name, outcome in outcomes.items() if outcome == "saved"]
        loser = "two" if winner == "one" else "one"
        assert outcomes[loser] == "configuration changed; reload before applying"
        for process in processes:
            process.join(timeout=10)
            assert process.exitcode == 0
        assert config_io.load_config(path) == {"original": "keep", winner: True}
    finally:
        for process in processes:
            if process.is_alive():
                process.terminate()
                process.join()
        result.close()
        result.join_thread()
