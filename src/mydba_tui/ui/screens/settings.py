"""
Settings screen.

Placeholder for the application settings module.
"""

from textual.app import ComposeResult
from textual.screen import Screen
from textual.widgets import Header, Static

from mydba_tui.logging.nav import LoggedScreen
from mydba_tui.ui import keymap
from mydba_tui.ui.widgets.key_footer import KeyFooter


class SettingsScreen(LoggedScreen, Screen[None]):
    """Settings — application configuration."""

    BINDINGS = keymap.bindings("stub.back")

    def compose(self) -> ComposeResult:
        """Build the settings screen layout."""
        yield Header()
        yield Static(
            "[b]Settings[/b]\n\n  [dim]Application settings will be available here.[/dim]",
            id="settings-content",
        )
        yield KeyFooter()
