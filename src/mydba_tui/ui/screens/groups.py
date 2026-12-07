"""
Profile groups screens.

``GroupsScreen`` lists the profile groups (opened with G from the Connection
Profiles screen) and lets the user add, edit, delete and reorder them.
``GroupFormScreen`` is the add/edit form. Changes are saved to profiles.yaml
and take effect at once.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

from textual.app import ComposeResult
from textual.binding import Binding
from textual.color import Color, ColorParseError
from textual.containers import Horizontal, Vertical
from textual.markup import escape
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, ListItem, ListView, Static

from mydba_tui.config.profiles import (
    load_profile_groups,
    load_profiles,
    save_profile_groups,
    save_profiles,
)
from mydba_tui.models.profile import (
    UNGROUPED_NAME,
    ProfileGroup,
    count_in_group,
    group_name_error,
    rename_profile_group,
)
from mydba_tui.ui.widgets import ConfirmDialog

_log = logging.getLogger("mydba.ui")


def is_valid_color(color: str) -> bool:
    """Return True when Textual can parse the colour (name or hex value)."""
    try:
        Color.parse(color)
    except ColorParseError:
        return False
    return True


def group_style(group: ProfileGroup) -> str:
    """Return a markup-safe colour for a group: its own colour, or ``white``."""
    return group.color if is_valid_color(group.color) else "white"


class GroupFormScreen(ModalScreen[ProfileGroup | None]):
    """Form for adding or editing one profile group."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    CSS = """
    GroupFormScreen {
        align: center middle;
    }

    #group-form-container {
        width: 50;
        height: auto;
        padding: 1 2;
        border: thick $primary;
        background: $surface;
    }

    #group-form-title {
        text-align: center;
        text-style: bold;
        padding-bottom: 1;
    }

    .form-label {
        margin-top: 1;
    }

    #group-preview {
        margin-top: 1;
        height: 1;
    }

    #group-button-row {
        margin-top: 1;
        align: center middle;
        height: auto;
        layout: horizontal;
    }

    #group-button-row Button {
        margin: 0 1;
    }
    """

    def __init__(self, group: ProfileGroup | None, groups: Sequence[ProfileGroup]) -> None:
        """Initialize the form.

        Args:
            group: The group to edit, or None for a new group.
            groups: All defined groups (to reject a duplicate name).
        """
        super().__init__()
        self._edited = group
        self._existing = groups

    def compose(self) -> ComposeResult:
        """Build the form layout."""
        g = self._edited or ProfileGroup("")
        with Vertical(id="group-form-container"):
            yield Static("Edit Group" if self._edited else "New Group", id="group-form-title")
            yield Label("Name:", classes="form-label")
            yield Input(value=g.name, placeholder="e.g. Primaries", id="input-group-name")
            yield Label("Color (name or #rrggbb):", classes="form-label")
            yield Input(value=g.color, placeholder="e.g. red or #5cacee", id="input-group-color")
            yield Static("", id="group-preview")
            with Horizontal(id="group-button-row"):
                yield Button("Save", variant="primary", id="btn-group-save")
                yield Button("Cancel", id="btn-group-cancel")

    def on_mount(self) -> None:
        """Show the first preview."""
        self._update_preview()

    def on_input_changed(self, event: Input.Changed) -> None:
        """Refresh the preview while typing."""
        self._update_preview()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Enter in a field saves."""
        self._save()

    def _update_preview(self) -> None:
        name = self.query_one("#input-group-name", Input).value.strip() or "Preview"
        color = self.query_one("#input-group-color", Input).value.strip()
        style = group_style(ProfileGroup(name, color))
        self.query_one("#group-preview", Static).update(f"[{style} bold]{escape(name)}[/]")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle Save and Cancel."""
        if event.button.id == "btn-group-save":
            self._save()
        else:
            self.dismiss(None)

    def _save(self) -> None:
        name = self.query_one("#input-group-name", Input).value.strip()
        color = self.query_one("#input-group-color", Input).value.strip()
        editing = self._edited.name if self._edited else None
        error = group_name_error(name, self._existing, editing)
        if error is None and color and not is_valid_color(color):
            error = f"'{color}' is not a valid colour (use a name like red, or #rrggbb)."
        if error is not None:
            self.notify(error, severity="error")
            return
        self.dismiss(ProfileGroup(name, color))

    def action_cancel(self) -> None:
        """Cancel (Esc)."""
        self.dismiss(None)


class GroupsScreen(ModalScreen[None]):
    """List and manage the profile groups."""

    BINDINGS = [
        Binding("a", "add_group", "Add"),
        Binding("e", "edit_group", "Edit"),
        Binding("d", "delete_group", "Delete"),
        Binding("u", "move_up", "Move up"),
        Binding("n", "move_down", "Move down"),
        Binding("escape", "close", "Close"),
    ]

    CSS = """
    GroupsScreen {
        align: center middle;
    }

    #groups-container {
        width: 50;
        height: auto;
        max-height: 80%;
        padding: 1 2;
        border: thick $primary;
        background: $surface;
    }

    #groups-title {
        text-align: center;
        text-style: bold;
        padding-bottom: 1;
    }

    #group-list {
        height: auto;
        max-height: 20;
        overflow-y: auto;
    }

    #groups-hint {
        color: $text-muted;
        padding-top: 1;
    }
    """

    def compose(self) -> ComposeResult:
        """Build the screen layout."""
        with Vertical(id="groups-container"):
            yield Static("[b]Profile Groups[/b]", id="groups-title")
            yield ListView(id="group-list")
            yield Static(
                "[dim]A[/dim]    Add        [dim]E[/dim]  Edit\n"
                "[dim]D[/dim]    Delete     [dim]U[/dim]  Move up\n"
                "[dim]Esc[/dim]  Close      [dim]N[/dim]  Move down",
                id="groups-hint",
            )

    def on_mount(self) -> None:
        """Show the groups."""
        self._refresh_list(None)

    # -- helpers ---------------------------------------------------------

    def _current(self) -> list[ProfileGroup]:
        return load_profile_groups()

    def _selected_name(self) -> str | None:
        item = self.query_one("#group-list", ListView).highlighted_child
        return item.name if item is not None else None

    def _refresh_list(self, select: str | None) -> None:
        """Rebuild the list (with a profile count per group), keeping ``select`` highlighted.

        The rebuild is async: the old rows must be fully removed and the new
        ones mounted before the index is set, otherwise the highlight is set on
        rows that are about to disappear and the cursor looks stuck.
        """
        self.call_later(self._rebuild_list, select)

    async def _rebuild_list(self, select: str | None) -> None:
        view = self.query_one("#group-list", ListView)
        profiles = load_profiles()
        items: list[ListItem] = []
        index = 0
        for i, group in enumerate(self._current()):
            count = count_in_group(profiles, group.name)
            style = group_style(group)
            label = f"[{style} bold]{escape(group.name)}[/]  [dim]({count})[/dim]"
            items.append(ListItem(Label(label), name=group.name))
            if group.name == select:
                index = i
        await view.clear()
        await view.extend(items)
        view.index = index
        view.focus()

    def _persist(self, groups: list[ProfileGroup]) -> bool:
        """Save the groups to profiles.yaml (the profile list reads them from there)."""
        try:
            save_profile_groups(groups)
        except OSError as exc:
            _log.warning("Saving profile groups failed: %s", exc)
            self.notify(f"Could not save profiles: {exc}", severity="error")
            return False
        return True

    # -- actions ---------------------------------------------------------

    def action_add_group(self) -> None:
        """Open the form for a new group."""
        groups = self._current()

        def on_result(new: ProfileGroup | None) -> None:
            if new is None:
                return
            current = self._current()
            if self._persist([*current, new]):
                self._refresh_list(new.name)

        self.app.push_screen(GroupFormScreen(None, groups), callback=on_result)

    def action_edit_group(self) -> None:
        """Open the form for the selected group; a rename moves its profiles too."""
        name = self._selected_name()
        groups = self._current()
        group = next((g for g in groups if g.name == name), None)
        if group is None:
            return

        def on_result(updated: ProfileGroup | None) -> None:
            if updated is None:
                return
            current = self._current()
            new_groups = [updated if g.name == group.name else g for g in current]
            if not self._persist(new_groups):
                return
            if updated.name != group.name:
                profiles = load_profiles()
                if rename_profile_group(profiles, group.name, updated.name):
                    save_profiles(profiles)
            self._refresh_list(updated.name)

        self.app.push_screen(GroupFormScreen(group, groups), callback=on_result)

    def action_delete_group(self) -> None:
        """Delete the selected group after confirmation (never the last one)."""
        name = self._selected_name()
        groups = self._current()
        if name is None:
            return
        if len(groups) <= 1:
            self.notify("At least one group is required.", severity="warning")
            return
        count = count_in_group(load_profiles(), name)
        message = f"Delete group '{escape(name)}'?"
        if count:
            message += (
                f"\n\n{count} profile(s) will be listed under '{UNGROUPED_NAME}' "
                "until you change them."
            )

        def on_confirm(confirmed: bool | None) -> None:
            if not confirmed:
                return
            remaining = [g for g in self._current() if g.name != name]
            if self._persist(remaining):
                self._refresh_list(None)

        self.app.push_screen(ConfirmDialog(message), callback=on_confirm)

    def _move(self, step: int) -> None:
        name = self._selected_name()
        groups = self._current()
        index = next((i for i, g in enumerate(groups) if g.name == name), None)
        if index is None or not 0 <= index + step < len(groups):
            return
        groups[index], groups[index + step] = groups[index + step], groups[index]
        if self._persist(groups):
            self._refresh_list(name)

    def action_move_up(self) -> None:
        """Move the selected group one place up."""
        self._move(-1)

    def action_move_down(self) -> None:
        """Move the selected group one place down."""
        self._move(1)

    def action_close(self) -> None:
        """Close the screen."""
        self.dismiss(None)
