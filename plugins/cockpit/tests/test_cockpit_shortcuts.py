"""Keep documented shortcuts aligned with the active tmux bindings."""

from pathlib import Path

from orcan_cockpit import shortcuts
from orcan_cockpit.shortcuts_cli import render_plaintext

KEYBINDINGS = (
    Path(__file__).resolve().parents[3] / "docker/rootfs/etc/tmux/keybindings.conf"
)


def test_manifest_entries_have_unique_keys_and_known_contexts():
    assert shortcuts.SHORTCUTS
    seen = set()
    for entry in shortcuts.SHORTCUTS:
        assert entry.layer in {"tmux", "app"}, entry
        assert set(entry.contexts).issubset(shortcuts.VALID_CONTEXTS), entry
        identity = (entry.layer, entry.keys)
        assert identity not in seen, entry
        seen.add(identity)


def test_documented_tmux_tokens_appear_in_active_bindings():
    bindings = [
        line.strip()
        for line in KEYBINDINGS.read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    entries = [entry for entry in shortcuts.SHORTCUTS if entry.layer == "tmux"]
    assert entries
    for entry in entries:
        assert entry.tmux_tokens, entry
        for token in entry.tmux_tokens:
            assert any(
                line == token or line.startswith(token + " ") for line in bindings
            ), (
                entry.keys,
                token,
            )


def test_cli_explains_mouse_selection_before_codex_hint():
    rendered = render_plaintext()
    start = rendered.index("Drag and hold the left mouse button.")
    selection = rendered[start : rendered.index("Codex · Ctrl+O")]
    assert "↑/↓ move the selection end by one line" in selection
    assert "PageUp/PageDown move it by one page" in selection
    assert "Wheel scrolls" in selection
    assert "Release to copy" in selection
    assert "To cancel, press Esc" in selection


def test_cli_shows_codex_copy_shortcut_near_close_prompt():
    assert render_plaintext().splitlines()[-2] == (
        "Codex · Ctrl+O copies the last completed response."
    )


def test_cli_advertises_attention_popup():
    assert "Ctrl+Space R" in render_plaintext()
    assert "Ctrl+Space L" in render_plaintext()
    assert "Ctrl+Space A" in render_plaintext()
    assert "Ctrl+Space N" in render_plaintext()
    assert "bind N " in KEYBINDINGS.read_text()
    assert any(
        line.startswith("bind A ") and "orcan-attention --popup" in line
        for line in KEYBINDINGS.read_text().splitlines()
    )


def test_cli_explains_embedded_and_browser_shortcut_limits():
    rendered = render_plaintext()
    assert "orcan cockpit" in rendered
    assert "native attach" in shortcuts.EMBED_DISCLAIMER
    assert "Alt+" in shortcuts.BROWSER_KEY_LIMIT
    assert "ttyd" in shortcuts.BROWSER_KEY_LIMIT
    assert shortcuts.DOCS_URL.startswith("https://")
    assert shortcuts.DOCS_URL in rendered
    assert shortcuts.EMBED_DISCLAIMER in rendered
    assert shortcuts.BROWSER_KEY_LIMIT in rendered
