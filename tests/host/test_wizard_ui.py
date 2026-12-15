"""Shared prompt and output behavior for Orcan's configuration wizards."""

from __future__ import annotations

import pytest
import wizard_ui as wu


@pytest.mark.parametrize("color, expected", [(True, "\033[31mx\033[0m"), (False, "x")])
def test_paint_respects_color_setting(monkeypatch, color, expected):
    monkeypatch.setattr(wu, "_COLOR", color)
    assert wu._paint("31", "x") == expected


@pytest.mark.parametrize(
    "answer, expected",
    [("delete", "delete"), ("2", "delete"), ("d", "delete"), ("", "keep")],
)
def test_menu_accepts_id_number_first_letter_or_default(monkeypatch, answer, expected):
    monkeypatch.setattr("builtins.input", lambda prompt: answer)
    options = [("keep", "keep it"), ("delete", "remove it")]
    assert wu.ask_menu("", options, default="keep") == expected


@pytest.mark.parametrize("indent", ["", "  ", "    "])
def test_success_preserves_indent_before_checkmark(monkeypatch, capsys, indent):
    monkeypatch.setattr(wu, "_COLOR", False)
    wu.success(f"{indent}saved config")
    assert capsys.readouterr().out == f"{indent}✓ saved config\n"


@pytest.mark.parametrize(
    "answer, default, expected",
    [("y", False, True), ("n", True, False), ("", True, True), ("", False, False)],
)
def test_yes_no_accepts_explicit_answers_and_default(monkeypatch, answer, default, expected):
    monkeypatch.setattr("builtins.input", lambda prompt: answer)
    assert wu.ask_yes_no("ok?", default=default) is expected
