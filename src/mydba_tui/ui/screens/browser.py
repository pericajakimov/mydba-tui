"""
Object Browser screen.

Placeholder for the database object browser module.
"""

from textual.app import ComposeResult
from textual.screen import Screen
from textual.widgets import Header, Static

from mydba_tui.logging.nav import LoggedScreen
from mydba_tui.ui import keymap
from mydba_tui.ui.widgets.key_footer import KeyFooter


class BrowserScreen(LoggedScreen, Screen[None]):
    """Object Browser — browse database schemas and objects."""

    BINDINGS = keymap.bindings("stub.back")

    def compose(self) -> ComposeResult:
        """Build the browser screen layout."""
        yield Header()
        yield Static(
            "[b]Object Browser[/b]\n\n  [dim]Connect to a database to browse objects.[/dim]",
            id="browser-content",
        )
        yield KeyFooter()
