"""Filesystem state transitions and exclusive claims for agent handoffs."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from ._orcan_lib_loader import load_orcan_module

agent_inbox = load_orcan_module("agent_inbox")


def test_default_proposal_requires_approval_to_enter_inbox(tmp_path):
    proposed = agent_inbox.propose(tmp_path, {"title": "Check workspace"})
    assert proposed.is_file()
    assert agent_inbox.list_tasks(tmp_path, "inbox") == []
    task, = agent_inbox.list_tasks(tmp_path, "proposals")
    assert task["execution"]["policy"] == "approve"
    assert task["status"] == "proposed"

    approved = agent_inbox.approve(tmp_path, proposed.stem)

    assert not proposed.exists()
    assert approved.is_file()
    approved_task, = agent_inbox.list_tasks(tmp_path, "inbox")
    assert approved_task["id"] == task["id"]
    assert approved_task["status"] == "approved"


def test_draft_remains_in_proposals_after_rejected_approval(tmp_path):
    proposed = agent_inbox.propose(tmp_path, {"execution": {"policy": "draft"}})
    with pytest.raises(ValueError, match="policy=draft"):
        agent_inbox.approve(tmp_path, proposed.stem)
    assert proposed.is_file()
    assert agent_inbox.list_tasks(tmp_path, "inbox") == []


def test_unknown_policy_cannot_create_task(tmp_path):
    with pytest.raises(ValueError, match="unknown execution policy"):
        agent_inbox.propose(tmp_path, {"execution": {"policy": "invalid"}})
    assert agent_inbox.list_tasks(tmp_path, "proposals") == []
    assert agent_inbox.list_tasks(tmp_path, "inbox") == []


def test_approval_requires_existing_proposal(tmp_path):
    with pytest.raises(FileNotFoundError, match="no proposed task"):
        agent_inbox.approve(tmp_path, "task-does-not-exist")


def test_one_concurrent_claim_wins_and_can_complete_auto_task(tmp_path):
    task = agent_inbox.propose(tmp_path, {"execution": {"policy": "auto"}})
    pending, = agent_inbox.list_tasks(tmp_path, "inbox")
    assert pending["status"] == "approved"
    assert not agent_inbox.list_tasks(tmp_path, "proposals")

    ready = Barrier(8)

    def claim(index):
        ready.wait(timeout=5)
        return agent_inbox.claim_next(tmp_path, f"worker-{index}")

    with ThreadPoolExecutor(max_workers=8) as workers:
        outcomes = list(workers.map(claim, range(8)))

    winner, = [claimed for claimed in outcomes if claimed is not None]
    assert winner["id"] == task.stem
    assert winner["status"] == "processing"
    stored, = agent_inbox.list_tasks(tmp_path, "processing")
    assert stored["claimed_by"] == winner["claimed_by"]
    assert stored["claimed_by"] == f"worker-{outcomes.index(winner)}"
    assert agent_inbox.list_tasks(tmp_path, "inbox") == []
    assert agent_inbox.claim(tmp_path, task.stem, "late-worker") is None
    assert agent_inbox.claim_next(tmp_path, "late-worker") is None

    agent_inbox.complete(tmp_path, task.stem, outcome="done", result={"ok": True})

    assert agent_inbox.list_tasks(tmp_path, "processing") == []
    completed, = agent_inbox.list_tasks(tmp_path, "done")
    assert completed["result"] == {"ok": True}


def test_invalid_completion_keeps_task_claimed_until_failed_completion(tmp_path):
    task = agent_inbox.propose(tmp_path, {"execution": {"policy": "auto"}})
    assert agent_inbox.claim(tmp_path, task.stem, "worker")
    with pytest.raises(ValueError, match="unknown outcome"):
        agent_inbox.complete(tmp_path, task.stem, outcome="invalid")
    processing, = agent_inbox.list_tasks(tmp_path, "processing")
    assert processing["id"] == task.stem

    agent_inbox.complete(tmp_path, task.stem, outcome="failed")

    failed, = agent_inbox.list_tasks(tmp_path, "failed")
    assert failed["id"] == task.stem
    assert agent_inbox.list_tasks(tmp_path, "processing") == []


def test_vanished_inbox_file_sorts_after_existing_entries(tmp_path):
    assert agent_inbox._safe_mtime(tmp_path / "vanished.json") == float("inf")
