"""Textual's own keys, read from the installed Textual.

These tests fail when a Textual upgrade adds, removes or renames a key, so the
key reference (``docs/23-key-reference.md``) is looked at again.
"""

from __future__ import annotations

from mydba_tui.ui import keymap


def _all_keys() -> set[str]:
    return {key for items in keymap.textual_keys().values() for key, _ in items}


def test_every_area_has_keys() -> None:
    areas = keymap.textual_keys()
    assert set(areas) == {
        "global",
        "editor",
        "input",
        "grid",
        "tree",
        "tabs",
        "list",
        "select",
        "scroll",
    }
    assert all(areas[a] for a in areas)


def test_known_editor_keys_are_there() -> None:
    editor = dict(keymap.textual_keys()["editor"])
    for key in ("ctrl+z", "ctrl+y", "ctrl+x", "ctrl+c", "ctrl+v", "home", "end", "ctrl+e"):
        assert key in editor, key


def test_keys_the_app_switches_off_or_takes_are_not_listed_for_the_editor() -> None:
    editor = dict(keymap.textual_keys()["editor"])
    assert "f6" not in editor and "f7" not in editor
    assert "ctrl+a" not in editor  # the app makes it select all


def test_global_keys() -> None:
    glob = dict(keymap.textual_keys()["global"])
    for key in ("tab", "shift+tab", "ctrl+c", "ctrl+q", "ctrl+p"):
        assert key in glob, key


def test_protected_keys_are_real_textual_keys() -> None:
    """The keys we protect are keys Textual (or the terminal) really uses."""
    textual = _all_keys() | {"escape"}
    for key in keymap.PROTECTED_KEYS:
        assert key in textual or key in {"ctrl+a"}, key
