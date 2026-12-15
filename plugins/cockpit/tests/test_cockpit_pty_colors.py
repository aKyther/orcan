"""Color mapping for the embedded tmux PTY renderer."""

import pytest
from orcan_cockpit.pty_colors import pyte_color_to_rich


@pytest.mark.parametrize(
    "token, color",
    [
        ("brown", "yellow"),
        ("brightred", "bright_red"),
        ("brightbrown", "bright_yellow"),
        ("0d1520", "#0d1520"),
        ("red", "red"),
        ("norange", None),
        ("grey", None),
        ("lightgray", None),
        ("default", None),
        ("", None),
    ],
)
def test_pyte_color_mapping(token, color):
    assert pyte_color_to_rich(token) == color
