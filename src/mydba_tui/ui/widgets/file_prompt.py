"""
Modal file browser: pick or type a file path.

Used by the SQL Workspace (save and open a SQL file, export, save the session log)
and by the copy actions (save the copy text to a file). It dismisses with the
chosen path (an empty string when closed without one) and also calls ``callback``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Input, Static

from mydba_tui.logging.nav import LoggedScreen
from mydba_tui.ui import keymap


class FilePromptScreen(LoggedScreen, Screen[str]):
    """Modal file browser for selecting or entering file paths."""

    BINDINGS = keymap.bindings("dialog.cancel")

    DEFAULT_CSS = """
    FilePromptScreen {
        align: center middle;
        background: $background 80%;
    }

    #file-dialog {
        width: 80;
        height: 24;
        border: solid $accent;
        padding: 1 2;
        background: $surface;
    }

    #file-tree {
        height: 1fr;
        margin-bottom: 1;
        border: solid $panel-darken-1;
    }

    #file-path-input {
        width: 100%;
    }
    """

    def __init__(
        self, prompt: str, callback: Any, start_dir: str = "~", initial_name: str = ""
    ) -> None:
        super().__init__()
        self._prompt = prompt
        self._callback = callback
        self._start_dir = start_dir
        self._initial_name = initial_name
        self._current_dir: Path = Path(start_dir).expanduser()

    def compose(self) -> ComposeResult:
        from textual.widgets import DirectoryTree

        with Vertical(id="file-dialog"):
            yield Static(self._prompt)
            yield DirectoryTree(self._current_dir, id="file-tree")
            yield Input(
                placeholder="Enter file path or select above...",
                id="file-path-input",
                value=str(self._current_dir) + "/" + self._initial_name,
            )

    def on_mount(self) -> None:
        """Focus the input."""
        self.query_one("#file-path-input", Input).focus()

    def on_directory_tree_file_selected(self, event: Any) -> None:
        """When a file is selected in the tree, put its full path in the input."""
        inp = self.query_one("#file-path-input", Input)
        inp.value = str(event.path)

    def on_directory_tree_directory_selected(self, event: Any) -> None:
        """When a directory is selected, update the input with the directory path."""
        self._current_dir = Path(event.path)
        inp = self.query_one("#file-path-input", Input)
        # Only update if user hasn't typed a full path
        current_val = inp.value.strip()
        if not current_val or current_val.endswith("/"):
            inp.value = str(self._current_dir) + "/"

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Handle Enter key in the input field."""
        path = event.value.strip()
        if not path:
            return

        # If path is not absolute, prepend the current directory
        p = Path(path)
        if not p.is_absolute():
            p = self._current_dir / p

        result = str(p)
        self.dismiss(result)
        self._callback(result)

    def action_cancel(self) -> None:
        """Cancel without action."""
        self.dismiss("")
