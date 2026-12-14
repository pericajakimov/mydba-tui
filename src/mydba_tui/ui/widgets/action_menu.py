"""
A small modal menu: one letter per item.

Used by the SQL Workspace for ``F2`` (more actions) and ``F6`` (explain). The
user picks an item with its letter (either case), or with ``Up`` / ``Down`` and
``Enter``; ``Esc`` closes the menu. The menu dismisses with the picked item's
``id`` (``None`` when closed), so the caller runs the action in its callback.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import OptionList, Static
from textual.widgets.option_list import Option

from mydba_tui.ui import keymap
from mydba_tui.ui.help_topics import help_topic


@dataclass(frozen=True)
class MenuItem:
    """A selectable line: ``letter`` picks it, ``id`` is what the menu returns."""

    id: str
    letter: str
    label: str


@dataclass(frozen=True)
class MenuHeading:
    """A line that groups the items below it and cannot be picked."""

    text: str


@help_topic(topics=("workspace/more-actions-menu", "workspace/explain-menu"))
class ActionMenu(ModalScreen[str | None]):
    """Modal menu; dismisses with the chosen ``MenuItem.id`` or ``None``."""

    BINDINGS = keymap.bindings("dialog.close")

    DEFAULT_CSS = """
    ActionMenu {
        align: center middle;
    }
    ActionMenu > Vertical {
        width: 46;
        height: auto;
        max-height: 80%;
        padding: 1 2;
        border: thick $primary;
        background: $surface;
    }
    ActionMenu #action-menu-title {
        text-style: bold;
        padding-bottom: 1;
    }
    ActionMenu OptionList {
        height: auto;
        max-height: 20;
        border: none;
        padding: 0;
        background: $surface;
    }
    ActionMenu #action-menu-hint {
        color: $text-muted;
        padding-top: 1;
    }
    """

    def __init__(
        self,
        title: str,
        entries: Sequence[MenuItem | MenuHeading],
        help_topic_name: str | None = None,
    ) -> None:
        super().__init__()
        self._menu_help_topic = help_topic_name
        self._menu_title = title
        self._menu_entries = list(entries)
        self._menu_letters: dict[str, str] = {}
        for entry in self._menu_entries:
            if isinstance(entry, MenuItem):
                letter = entry.letter.lower()
                if letter in self._menu_letters:
                    raise ValueError(f"menu letter used twice: {entry.letter}")
                self._menu_letters[letter] = entry.id

    def help_topic_id(self) -> str | None:
        """The help topic of the menu that opened (the caller names it)."""
        return self._menu_help_topic

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(self._menu_title, id="action-menu-title")
            yield OptionList(*self._options(), id="action-menu-list")
            yield Static("Letter, or Up / Down and Enter.  Esc closes.", id="action-menu-hint")

    def _options(self) -> list[Option]:
        options: list[Option] = []
        for entry in self._menu_entries:
            if isinstance(entry, MenuHeading):
                options.append(Option(Text(entry.text, style="dim italic"), disabled=True))
            else:
                line = Text.assemble((entry.letter.upper(), "bold"), "  ", entry.label)
                options.append(Option(line, id=entry.id))
        return options

    def on_mount(self) -> None:
        menu = self.query_one(OptionList)
        menu.focus()
        # Start on the first item that can be picked (not on a heading).
        for index, entry in enumerate(self._menu_entries):
            if isinstance(entry, MenuItem):
                menu.highlighted = index
                break

    def on_key(self, event: events.Key) -> None:
        """Pick an item by its letter (either case)."""
        character = event.character
        if character and character.lower() in self._menu_letters:
            event.stop()
            event.prevent_default()
            self.dismiss(self._menu_letters[character.lower()])

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        self.dismiss(event.option.id)

    def action_close(self) -> None:
        self.dismiss(None)
