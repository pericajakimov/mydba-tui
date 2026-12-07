"""
Connection profiles screen.

Displays the list of saved connection profiles and allows
the user to add, edit, delete, and select profiles.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.markup import escape
from textual.screen import ModalScreen
from textual.widgets import Label, ListItem, ListView, Static

from mydba_tui.config.profiles import (
    load_profile_groups,
    load_profiles,
    remove_profile,
    save_profiles,
)
from mydba_tui.logging.nav import LoggedScreen
from mydba_tui.logging.timing import worker_span
from mydba_tui.models.profile import UNGROUPED_NAME, Profile, ProfileGroup, group_profiles
from mydba_tui.ui.errors import notify_failure
from mydba_tui.ui.screens.groups import GroupsScreen, group_style
from mydba_tui.ui.screens.password_prompt import Credentials, CredentialsPromptScreen
from mydba_tui.ui.screens.profile_form import ProfileFormScreen
from mydba_tui.ui.widgets import ConfirmDialog

if TYPE_CHECKING:
    from mysql.connector.errors import Error as MySQLError

    from mydba_tui.connection import ConnectionSet
    from mydba_tui.server import ServerInfo


class ProfilesScreen(LoggedScreen, ModalScreen[None]):
    """Connection profile list and management screen."""

    BINDINGS = [
        Binding("a", "add_profile", "Add"),
        Binding("e", "edit_profile", "Edit"),
        Binding("d", "delete_profile", "Delete"),
        Binding("c", "copy_profile", "Copy"),
        Binding("g", "manage_groups", "Groups"),
        Binding("escape", "go_back", "Back"),
        Binding("f10", "quit", "Exit"),
    ]

    CSS = """
    ProfilesScreen {
        align: center middle;
    }

    #profiles-container {
        width: 50;
        height: auto;
        max-height: 80%;
        padding: 1 2;
        border: thick $primary;
        background: $surface;
    }

    #profiles-title {
        text-align: center;
        text-style: bold;
        padding-bottom: 1;
    }

    #profile-list {
        height: auto;
        max-height: 20;
        overflow-y: auto;
    }

    #profile-list > ListItem.group-header:disabled {
        opacity: 100%;
    }

    #profiles-hint {
        color: $text-muted;
        padding-top: 1;
    }

    #profiles-status {
        text-align: center;
        height: 1;
    }
    """

    def compose(self) -> ComposeResult:
        """Build the profiles screen layout."""
        with Vertical(id="profiles-container"):
            yield Static("[b]Connection Profiles[/b]", id="profiles-title")
            yield ListView(id="profile-list")
            yield Static("", id="profiles-status")
            yield Static(
                "[dim]A[/dim]      Add         [dim]E[/dim]      Edit\n"
                "[dim]C[/dim]      Copy        [dim]D[/dim]      Delete\n"
                "[dim]G[/dim]      Groups      [dim]Enter[/dim]  Connect\n"
                "[dim]Esc[/dim]    Close",
                id="profiles-hint",
            )

    def on_mount(self) -> None:
        """Load and display profiles on mount."""
        self._refresh_list()
        # Clear any stale connecting message
        try:
            self.query_one("#profiles-status", Static).update("")
        except Exception:
            pass

    def on_screen_resume(self) -> None:
        """Refresh list when screen becomes visible."""
        self._refresh_list()
        try:
            self.query_one("#profiles-status", Static).update("")
        except Exception:
            pass

    def _refresh_list(self) -> None:
        """Reload profiles from disk and update the list view."""
        list_view = self.query_one("#profile-list", ListView)
        list_view.clear()

        profiles = load_profiles()

        if not profiles:
            list_view.append(
                ListItem(Label("[dim]No profiles configured. Press 'a' to add one.[/dim]"))
            )
            return

        for group, members in group_profiles(profiles, self._groups()):
            style = group_style(group)
            list_view.append(
                ListItem(
                    Label(f"[{style} bold]{escape(group.name)}[/{style} bold]"),
                    classes="group-header",
                    disabled=True,  # headers are not selectable; the cursor skips them
                )
            )
            for profile in members:
                list_view.append(
                    ListItem(
                        Label(f"  {escape(profile.name)}"),
                        name=profile.name,
                    )
                )
        self.call_after_refresh(self._select_first_profile)

    def _select_first_profile(self) -> None:
        """Put the cursor on the first real profile, not on a group header."""
        list_view = self.query_one("#profile-list", ListView)
        for index, item in enumerate(list_view.children):
            if not item.disabled:
                list_view.index = index
                return

    def _groups(self) -> list[ProfileGroup]:
        """Return the profile groups from profiles.yaml."""
        return load_profile_groups()

    def _get_selected_profile_name(self) -> str | None:
        """Get the name of the currently selected profile."""
        list_view = self.query_one("#profile-list", ListView)
        if list_view.highlighted_child is None:
            return None
        return list_view.highlighted_child.name

    def action_manage_groups(self) -> None:
        """Open the profile groups screen; refresh the list when it closes."""
        self.app.push_screen(GroupsScreen(), callback=lambda _: self._refresh_list())

    def action_add_profile(self) -> None:
        """Open the form to add a new profile."""

        def on_result(profile: Profile | None) -> None:
            if profile is not None:
                profiles = load_profiles()
                profiles.append(profile)
                save_profiles(profiles)
                self._refresh_list()

        self.app.push_screen(ProfileFormScreen(None, self._groups()), callback=on_result)

    def action_edit_profile(self) -> None:
        """Open the form to edit the selected profile."""
        name = self._get_selected_profile_name()
        if name is None:
            return

        profiles = load_profiles()
        profile = next((p for p in profiles if p.name == name), None)
        if profile is None:
            return

        def on_result(updated: Profile | None) -> None:
            if updated is not None:
                current_profiles = load_profiles()
                for i, p in enumerate(current_profiles):
                    if p.name == name:
                        current_profiles[i] = updated
                        break
                save_profiles(current_profiles)
                self._refresh_list()

        self.app.push_screen(ProfileFormScreen(profile, self._groups()), callback=on_result)

    def action_copy_profile(self) -> None:
        """Duplicate the selected profile with a new name."""
        import copy

        name = self._get_selected_profile_name()
        if name is None:
            return

        profiles = load_profiles()
        profile = next((p for p in profiles if p.name == name), None)
        if profile is None:
            return

        # Create a copy with " (copy)" suffix
        new_profile = copy.deepcopy(profile)
        new_name = f"{profile.name} (copy)"
        # Ensure uniqueness
        existing_names = {p.name for p in profiles}
        counter = 1
        while new_name in existing_names:
            counter += 1
            new_name = f"{profile.name} (copy {counter})"
        new_profile.name = new_name

        # Open edit form so user can rename/modify
        def on_result(updated: Profile | None) -> None:
            if updated is not None:
                current_profiles = load_profiles()
                current_profiles.append(updated)
                save_profiles(current_profiles)
                self._refresh_list()

        self.app.push_screen(ProfileFormScreen(new_profile, self._groups()), callback=on_result)

    def action_delete_profile(self) -> None:
        """Delete the selected profile after confirmation."""
        name = self._get_selected_profile_name()
        if name is None:
            return

        def on_confirm(confirmed: bool | None) -> None:
            if confirmed:
                try:
                    remove_profile(name)
                except ValueError:
                    pass
                self._refresh_list()

        self.app.push_screen(
            ConfirmDialog(f"Delete profile '{name}'?"),
            callback=on_confirm,
        )

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        """Handle Enter on a list item — attempt connection."""
        self.action_select_profile()

    def action_select_profile(self) -> None:
        """Select a profile and attempt connection."""
        name = self._get_selected_profile_name()
        if name is None:
            return

        profiles = load_profiles()
        profile = next((p for p in profiles if p.name == name), None)
        if profile is None:
            return

        # Resolve effective credentials from all sources
        username, password = self._resolve_credentials(profile)

        if username and password:
            # All credentials available — connect directly
            self._attempt_connection(profile, username, password)
        else:
            # Missing info — prompt only for what's needed
            self.app.push_screen(
                CredentialsPromptScreen(
                    profile_name=profile.name,
                    host=profile.host,
                    username=username,
                    password=password,
                ),
                callback=lambda creds: self._on_credentials(profile, creds),
            )

    @staticmethod
    def _resolve_credentials(profile: Profile) -> tuple[str, str]:
        """Determine effective username and password from all sources.

        Priority:
        1. Explicit profile fields.
        2. login_path (we can't read .mylogin.cnf, so assume it provides both).
        3. option_file or ~/.my.cnf parsed for [client] credentials.

        Returns:
            Tuple of (username, password) with empty string for missing values.
        """
        from mydba_tui.connection.mycnf import read_mycnf_credentials

        # Start with profile values
        username = profile.username
        password = profile.password

        # login_path — assume it provides everything (encrypted, can't read)
        if profile.login_path:
            return username or "login_path", password or "login_path"

        # Read from config files to fill gaps
        if not username or not password:
            creds = read_mycnf_credentials(
                option_file=profile.option_file,
                option_group=profile.option_group,
            )
            if not username and creds.user:
                username = creds.user
            if not password and creds.password:
                password = creds.password

        return username, password

    def _on_credentials(self, profile: Profile, creds: Credentials | None) -> None:
        """Handle credentials prompt result."""
        if creds is None:
            return
        self._attempt_connection(profile, creds.username, creds.password)

    def _attempt_connection(self, profile: Profile, username: str, password: str) -> None:
        """Try to connect using the profile and handle success/failure.

        Runs the connection in a background worker so the UI stays
        responsive and can show the "Connecting..." notification.
        """
        # Switching connections would close the current one; not while it is busy.
        refuse = getattr(self.app, "refuse_if_connection_busy", None)
        if callable(refuse) and refuse("switching connections"):
            return

        # Override profile credentials with runtime values only if provided
        if username:
            profile.username = username

        # Show connecting status
        try:
            status = self.query_one("#profiles-status", Static)
            status.update(f"[yellow]Connecting to '{profile.name}' ...[/yellow]")
        except Exception:
            pass

        try:
            from mydba_tui.ui.widgets import StatusBar

            status_bar = self.app.query_one("#status-bar", StatusBar)
            status_bar.status_text = f"[dim]Connecting to '{profile.name}' ...[/dim]"
        except Exception:
            pass
        self._connect_worker(profile, password)

    @work(thread=True)
    def _connect_worker(self, profile: Profile, password: str) -> None:
        """Background worker that performs the actual connection."""
        from mysql.connector.errors import Error as MySQLError

        try:
            with worker_span("profiles.connect"):
                # Opens the connections and detects the server here, off the UI thread.
                result, info = self.app.open_and_detect(profile, password)  # type: ignore[attr-defined]
        except MySQLError as e:
            # Schedule UI update on the main thread
            self.app.call_from_thread(self._on_connect_failure, profile, e)
            return

        self.app.call_from_thread(self._on_connect_success, profile, result, info)

    def _on_connect_success(
        self, profile: Profile, cset: ConnectionSet, info: ServerInfo | None
    ) -> None:
        """Handle successful connection (called on main thread)."""
        # Centralized: closes the old connections, sets shared state, builds
        # status, starts the reconnect supervisor, and rotates the session log
        # if the profile changed.
        self.app.apply_connection(profile, cset, info)  # type: ignore[attr-defined]
        self.notify(f"Connected to {profile.name}", severity="information")

        # Pop profiles screen — workspace underneath will refresh
        self.app.pop_screen()

    def _on_connect_failure(self, profile: Profile, error: MySQLError) -> None:
        """Handle connection failure (called on main thread)."""
        # Reset status bar
        status = getattr(self.app, "connection_status", "")
        try:
            from mydba_tui.ui.widgets import StatusBar

            status_bar = self.app.query_one("#status-bar", StatusBar)
            status_bar.status_text = status if status else "[dim]Not connected[/dim]"
        except Exception:
            pass
        try:
            self.query_one("#profiles-status", Static).update("")
        except Exception:
            pass

        # Error codes 1044, 1045, 1698 are auth-related
        if error.errno in (1044, 1045, 1698):
            self.app.push_screen(
                CredentialsPromptScreen(
                    profile_name=profile.name,
                    host=profile.host,
                    username=profile.username,
                    password="",
                ),
                callback=lambda creds: self._on_credentials(profile, creds),
            )
            notify_failure(self, "Login failed", error, "profiles.connect", mark_lost=False)
        else:
            notify_failure(self, "Connection failed", error, "profiles.connect", mark_lost=False)

    def action_go_back(self) -> None:
        """Return to the home screen."""
        self.app.pop_screen()

    def action_quit(self) -> None:
        """Exit the application."""
        self.app.exit()


def _format_vendor(server_info: ServerInfo) -> str:
    """Format the vendor name and version for display.

    Args:
        server_info: Detected server information.

    Returns:
        Formatted string like "Aurora 3.04.3 (InnoDB 8.0.44)" or "MySQL 8.4.0".
    """
    vendor_names = {
        "oracle": "MySQL",
        "percona": "Percona",
        "pxc": "PXC",
        "aurora": "Aurora",
        "mariadb": "MariaDB",
    }
    name = vendor_names.get(server_info.vendor, "MySQL")

    if server_info.vendor == "aurora" and server_info.aurora_version:
        version_str = f"{name} {server_info.aurora_version}"
        # Show InnoDB version for Aurora v3 (version starts with "3.")
        if server_info.aurora_version.startswith("3.") and server_info.innodb_version:
            version_str += f" (InnoDB {server_info.innodb_version})"
        return version_str

    return f"{name} {server_info.version}"


def build_connection_status(
    profile: Profile, server_info: ServerInfo, groups: Sequence[ProfileGroup]
) -> str:
    """Build the Rich-markup status string shown in the status bar.

    Centralizes the status formatting used after a successful connection
    (interactive, CLI, and reconnect paths).

    Args:
        profile: The connected profile.
        server_info: Detected server information.
        groups: Defined profile groups; an unknown or empty group shows as Ungrouped, in white.

    Returns:
        Rich-markup string with group, profile name, vendor/version,
        role, instance, current database, and current user.
    """
    group = next((g for g in groups if g.name == profile.group), None)
    if group is None:
        group = ProfileGroup(UNGROUPED_NAME)
    group_label = escape(group.name)
    group_color = group_style(group)
    vendor_display = _format_vendor(server_info)
    role_display = f" | {server_info.role.capitalize()}" if server_info.role else ""
    instance_display = ""
    if server_info.aurora_server_id:
        instance_display = f" | {server_info.aurora_server_id}"
    elif server_info.wsrep_node_name:
        instance_display = f" | {server_info.wsrep_node_name}"
    db_display = f" | {server_info.current_database}" if server_info.current_database else ""
    user_display = f" | {server_info.current_user}" if server_info.current_user else ""

    return (
        f"[bold {group_color}]{group_label}[/bold {group_color}] {escape(profile.name)}"
        f" | {vendor_display}{role_display}{instance_display}{db_display}{user_display}"
    )
