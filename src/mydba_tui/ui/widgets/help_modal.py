"""
The ``F1`` help modal.

For now it is empty on purpose: it shows which screen and which part of the
screen the help is for. The content (what the screen shows, how it works, its
keys) is written in the spec ``contextual-help``; that spec only has to add
text for a ``(screen name, focus path)`` pair.
"""

from __future__ import annotations

from collections.abc import Iterator

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import ModalScreen, Screen
from textual.widget import Widget
from textual.widgets import Static

from mydba_tui.ui import keymap


def focus_path(screen: Screen[object]) -> tuple[str, ...]:
    """Names of the focused widget and its parents up to the screen, innermost first.

    A name is the widget's id when it has one, else its class name.
    """
    focused = screen.focused
    return tuple(_names(focused, screen))


def _names(widget: Widget | None, screen: Screen[object]) -> Iterator[str]:
    node: Widget | None = widget
    while node is not None and node is not screen:
        yield node.id or type(node).__name__
        parent = node.parent
        node = parent if isinstance(parent, Widget) else None


class HelpModal(ModalScreen[None]):
    """Help for one screen and one part of it (content comes later)."""

    BINDINGS = keymap.bindings("dialog.close")

    DEFAULT_CSS = """
    HelpModal {
        align: center middle;
    }
    HelpModal > Vertical {
        width: 64;
        height: auto;
        padding: 1 2;
        border: thick $primary;
        background: $surface;
    }
    HelpModal #help-title {
        text-style: bold;
        padding-bottom: 1;
    }
    HelpModal #help-hint {
        color: $text-muted;
        padding-top: 1;
    }
    """

    def __init__(self, screen_name: str, path: tuple[str, ...]) -> None:
        super().__init__()
        self.help_screen_name = screen_name
        self.help_focus_path = path

    def compose(self) -> ComposeResult:
        part = self.help_focus_path[0] if self.help_focus_path else "screen"
        with Vertical():
            yield Static(f"Help: {self.help_screen_name} ({part})", id="help-title")
            yield Static("Help for this screen is not written yet.", id="help-body")
            yield Static("Esc or F1 closes.", id="help-hint")

    def action_close(self) -> None:
        self.dismiss(None)
