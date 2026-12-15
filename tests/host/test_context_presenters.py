"""Pure context presentation contracts."""

from pathlib import Path

import context_presenters as presenters
import context_selection as selection
import pytest


@pytest.mark.parametrize(
    "text, width, expected",
    [
        ("hello", 10, "hello"),
        ("hello", 5, "hello"),
        ("a very long path name", 10, "a very lo…"),
        ("hello", 0, ""),
        ("hello", 1, "…"),
    ],
)
def test_ellipsize_handles_terminal_width(text, width, expected):
    assert presenters._ellipsize(text, width) == expected


def test_selection_keeps_only_outside_paths_in_pick_order():
    api, web, docs = map(Path, ("/api", "/web", "/docs"))
    selected = [web, docs, api]
    assert presenters.selection_outside_scan(selected, [(docs, False)]) == [web, api]
    assert presenters.selection_outside_scan(selected, [(path, False) for path in selected]) == []


def test_will_add_panel_keeps_pick_order_and_reports_hidden_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(selection, "is_git_repo", lambda path: False)
    api, web, notes, docs, assets = [tmp_path / name for name in ("api", "web", "notes", "docs", "assets")]
    selected = [notes, api, web, docs, assets]
    repos = [(api, True), (web, True), (docs, True)]
    assert selection.format_will_add_lines([], repos, width=40, max_lines=4) == [
        "(empty — Space to pick)"
    ]
    assert selection.format_will_add_lines(
        selected, repos, width=40, max_lines=4,
        names_in_ws={"api"}, paths_in_ws={str(api)}, path_ws={str(web): "other"},
        workspace="acme",
    ) == ["+ notes  (mount · elsewhere)", "+ api  (in ws)", "+ web  (other ws)", "… +2 more"]


def test_apply_summary_counts_new_and_already_connected_paths(tmp_path):
    api, web = tmp_path / "api", tmp_path / "web"
    assert presenters.stack_apply_summary([api, web], paths_in_ws={str(api.resolve())}) == (1, 1)


def test_review_explains_the_effect_of_existing_connections():
    assert presenters.review_outcome([]) == "new project"
    assert presenters.review_outcome(["in ws", "other ws"]) == (
        "already connected — no change · also used in another workspace"
    )


def test_manage_rows_hide_only_projects_of_collapsed_workspace():
    workspaces = [
        {"name": "one", "projects": [{"name": "api"}]},
        {"name": "two", "projects": [{"name": "web"}]},
    ]
    assert presenters.manage_rows(workspaces, {0}) == [("ws", 0, None), ("ws", 1, None), ("proj", 1, 0)]


@pytest.mark.parametrize(
    "seconds, expected", [(-5, "0s"), (30, "30s"), (90, "1m"), (3600, "1h"), (172800, "2d")]
)
def test_humanize_uses_the_largest_completed_time_unit(seconds, expected):
    assert presenters._humanize(seconds) == expected


def test_pick_history_moves_reselected_path_to_front(tmp_path):
    api, web = tmp_path / "api", tmp_path / "web"
    api.mkdir()
    web.mkdir()
    history = selection.update_pick_history([], [api, web], now=100.0)
    assert [row["path"] for row in history] == [str(web), str(api)]
    assert selection.update_pick_history(history, [api], now=200.0) == [
        {"path": str(api), "ts": 200.0}, {"path": str(web), "ts": 100.0},
    ]
