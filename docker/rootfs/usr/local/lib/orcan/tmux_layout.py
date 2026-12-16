"""Resolve authored and generated settings for new tmux workspace sessions."""

from __future__ import annotations

TMUX_DEFAULTS = {"initial_windows": 1, "history_limit": 20000, "window_prefix": "tab"}
ROLE_PRESET = ("assistant", "coder", "reviewer")
NAMES_FIELD = "initial_window_names"


def validate_names(value: object) -> list[str]:
    if not isinstance(value, list) or not 1 <= len(value) <= 9:
        raise ValueError(f"tmux.{NAMES_FIELD} must be a list of 1 to 9 names")
    if any(
        not isinstance(name, str)
        or not name
        or name != name.strip()
        or len(name) > 64
        or not name.isprintable()
        for name in value
    ):
        raise ValueError(
            "Tab names must be printable, 1 to 64 characters, without surrounding spaces"
        )
    if len(set(value)) != len(value):
        raise ValueError("Tab names must be unique")
    return value.copy()


def resolve(tmux: object) -> dict:
    settings = tmux if isinstance(tmux, dict) else {}
    names = validate_names(settings[NAMES_FIELD]) if NAMES_FIELD in settings else None
    count = (
        len(names)
        if names
        else int(settings.get("initial_windows", TMUX_DEFAULTS["initial_windows"]))
    )
    history = settings.get("history_limit", TMUX_DEFAULTS["history_limit"])
    if type(history) is not int or not 1000 <= history <= 200000:
        raise ValueError("tmux.history_limit must be an integer from 1000 to 200000")
    prefix = str(settings.get("window_prefix") or "tab").strip() or "tab"
    return {
        "initial_windows": max(1, min(9, count)),
        "history_limit": history,
        "window_prefix": prefix,
        **({NAMES_FIELD: names} if names else {}),
    }


def window_names(settings: dict) -> list[str]:
    if NAMES_FIELD in settings:
        return settings[NAMES_FIELD]
    return [
        f"{settings['window_prefix']}-{index}"
        for index in range(1, settings["initial_windows"] + 1)
    ]
