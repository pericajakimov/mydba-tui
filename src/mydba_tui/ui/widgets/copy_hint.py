"""
The last line of a detail view: the keys that work in it, built from the keymap.

The detail views (``Enter`` on a grid row) are modals with no footer, so they show
``G Copy   F Save copy   Esc Close`` themselves. The text comes from the key table
(``ui/keymap.py``), so a changed key cannot leave a stale hint.
"""

from __future__ import annotations

from textual.widgets import Static

from mydba_tui.ui import keymap


def copy_hint_text() -> str:
    """``G Copy   F Save copy   Esc Close`` (markup), from the ``copy`` and close rows."""
    rows = [*keymap.rows("copy"), *keymap.rows("dialog.close")]
    return "   ".join(f"[bold]{row.footer_text}[/bold] {row.label}" for row in rows)


def copy_hint(widget_id: str = "copy-hint") -> Static:
    """A one-line ``Static`` with the hint, dimmed, for the end of a detail view."""
    return Static(copy_hint_text(), id=widget_id, classes="copy-hint")
