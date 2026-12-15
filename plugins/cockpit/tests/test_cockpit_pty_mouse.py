"""Mouse frames accepted by the embedded tmux terminal."""

from types import SimpleNamespace

import pytest
from orcan_cockpit.pty_mouse import mouse_bytes


def event(**overrides):
    defaults = {"x": 4, "y": 2, "button": 1, "shift": False, "meta": False, "ctrl": False}
    return SimpleNamespace(**(defaults | overrides))


@pytest.mark.parametrize(
    "overrides, options, sgr, legacy",
    [
        ({}, {}, b"\x1b[<0;5;3M", b"\x1b[M\x20\x25\x23"),
        ({}, {"release": True}, b"\x1b[<0;5;3m", b"\x1b[M\x23\x25\x23"),
        ({}, {"scroll": 65}, b"\x1b[<65;5;3M", b"\x1b[M\x61\x25\x23"),
        ({"x": 0, "y": 0}, {"scroll": 64}, b"\x1b[<64;1;1M", b"\x1b[M\x60\x21\x21"),
        ({"button": 3, "ctrl": True}, {"release": True}, b"\x1b[<18;5;3m", b"\x1b[M\x33\x25\x23"),
        ({"shift": True}, {"scroll": 65}, b"\x1b[<69;5;3M", b"\x1b[M\x65\x25\x23"),
    ],
    ids=["press", "release", "wheel-down", "wheel-up", "modified-release", "modified-wheel"],
)
def test_mouse_frames_match_selected_protocol(overrides, options, sgr, legacy):
    mouse = event(**overrides)
    assert mouse_bytes(mouse, rows=24, cols=80, sgr=True, **options) == sgr
    assert mouse_bytes(mouse, rows=24, cols=80, sgr=False, **options) == legacy


def test_sgr_clamps_coordinates_to_the_terminal():
    assert mouse_bytes(event(x=999, y=999), scroll=65, rows=10, cols=20) == b"\x1b[<65;20;10M"


@pytest.mark.parametrize(
    "x, y, expected",
    [
        (222, 2, b"\x1b[M\x20\xff\x23"),
        (223, 2, None),
        (4, 223, None),
    ],
)
def test_legacy_mouse_rejects_coordinates_outside_one_byte(x, y, expected):
    assert mouse_bytes(event(x=x, y=y), rows=400, cols=400, sgr=False) == expected
