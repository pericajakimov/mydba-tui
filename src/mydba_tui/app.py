"""
Main Textual application for mydba-tui.

This module defines the root TUI application and global application
configuration. Business logic and database operations should remain in
dedicated service modules.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from functools import partial
from operator import attrgetter
from typing import TYPE_CHECKING, Any

from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.command import DiscoveryHit, Hit, Hits, Provider
from textual.widgets import Header

from mydba_tui import __version__
from mydba_tui.config import Settings, load_settings, save_settings
from mydba_tui.config.paths import get_settings_path
from mydba_tui.config.profiles import load_profile_groups
from mydba_tui.connection import ConnectionMode, ConnectionRole, ConnectionSet
from mydba_tui.connection.roles import ROLE_LABEL
from mydba_tui.connection.supervisor import ReconnectSupervisor
from mydba_tui.logging import (
    install_crash_hooks,
    log_event,
    log_run_start,
    log_run_stop,
    register_exit_fallback,
    setup_app_logging,
)
from mydba_tui.logging.actions import log_theme
from mydba_tui.logging.nav import current_screen_name, last_nav_label, record_nav
from mydba_tui.logging.timing import worker_span
from mydba_tui.logging.watchdog import StallWatchdog
from mydba_tui.services.monitoring_sampler import MonitoringSampler
from mydba_tui.services.sessions import SessionRegistry
from mydba_tui.ui import keymap
from mydba_tui.ui.errors import notify_failure
from mydba_tui.ui.screens import (
    AdministrationScreen,
    BrowserScreen,
    MonitoringScreen,
    ProfilesScreen,
    SettingsScreen,
    WorkspaceScreen,
)
from mydba_tui.ui.screens.main_workspace import MainWorkspaceScreen
from mydba_tui.ui.widgets.key_footer import KeyFooter

if TYPE_CHECKING:
    from mydba_tui.cli import CliOptions
    from mydba_tui.connection import ConnectionResult
    from mydba_tui.models.profile import Profile
    from mydba_tui.server import ServerInfo
    from mydba_tui.services.errors import DbError
    from mydba_tui.ui.screens.password_prompt import Credentials


@dataclass(frozen=True, slots=True)
class LostState:
    """Loss state of one connection role.

    Attributes:
        kind: ``ok``, ``reconnecting`` (the supervisor is retrying), or ``lost``.
        attempt: Current reconnect attempt (0 before the first one).
        maximum: Number of attempts the supervisor makes.
    """

    kind: str = "ok"
    attempt: int = 0
    maximum: int = 0


_OK = LostState()


def build_status_text(
    base: str,
    *,
    session_id: int,
    mode: ConnectionMode,
    lost: dict[ConnectionRole, LostState],
) -> str:
    """Compose the status-bar text.

    The base text (profile and server) is followed by the user's session ID and,
    in single-connection mode, a warning. Each lost or reconnecting connection
    gets its own marker in front, naming the connection.
    """
    parts: list[str] = []
    for role in ConnectionRole:
        state = lost.get(role, _OK)
        label = ROLE_LABEL[role]
        if state.kind == "reconnecting":
            tries = f" ({state.attempt}/{state.maximum})" if state.attempt else ""
            parts.append(f"[yellow]● {label} connection lost, reconnecting{tries}[/yellow]  ")
        elif state.kind == "lost":
            parts.append(f"[red]● {label} connection lost[/red]  ")
    text = "".join(parts) + base
    if base and session_id:
        text += f" | SQL session #{session_id}"
    if base and mode is ConnectionMode.SINGLE:
        text += " | [yellow]single-connection mode[/yellow]"
    return text


class MyDBAThemeProvider(Provider):
    """Theme provider that marks the currently active theme."""

    @property
    def commands(self) -> list[tuple[Text, str, partial[None]]]:
        """Build theme command list with active indicator."""
        themes = self.app.available_themes
        current = self.app.theme

        def set_app_theme(name: str) -> None:
            self.app.theme = name

        result: list[tuple[Text, str, partial[None]]] = []
        for theme in sorted(themes.values(), key=attrgetter("name")):
            if theme.name == current:
                display = Text.assemble(("● ", "bold green"), theme.name)
            else:
                display = Text.assemble(("  ", ""), theme.name)
            result.append((display, theme.name, partial(set_app_theme, theme.name)))
        return result

    async def discover(self) -> Hits:
        """Yield all themes for discovery."""
        for display, _name, callback in self.commands:
            yield DiscoveryHit(display, callback)

    async def search(self, query: str) -> Hits:
        """Search themes by name."""
        matcher = self.matcher(query)
        for display, name, callback in self.commands:
            if (match := matcher.match(name)) > 0:
                yield Hit(match, display, callback)


class MyDBAApp(App[None]):
    """
    Main mydba terminal application.

    The application shell is intentionally lightweight. Future features
    should be implemented as screens, views, services, and plugins.
    """

    TITLE = "mydba"
    SUB_TITLE = "MySQL Database Administration Tool"

    CSS = """
    Screen {
        layout: vertical;
    }

    #home-menu {
        height: 1fr;
        padding: 1 2;
    }
    """

    # Works on every screen (priority, so also inside the SQL editor): messages such as
    # "statement finished" stay until dismissed, and dismissing must not need the mouse.
    BINDINGS = keymap.bindings("app")

    SCREENS = {
        "browser": BrowserScreen,
        "workspace": WorkspaceScreen,
        "administration": AdministrationScreen,
        "monitoring": MonitoringScreen,
        "settings": SettingsScreen,
        "profiles": ProfilesScreen,
    }

    def __init__(self, cli_options: CliOptions | None = None) -> None:
        """Initialize the application and load configuration."""
        from mydba_tui.cli import CliOptions

        self.settings: Settings = load_settings()
        self.cli_options: CliOptions = cli_options or CliOptions()
        # Connection state (set on connect / reconnect), ADR-0008: three
        # connections to one server. ``db_connection`` is the one the UI thread
        # uses (the UI role; the Workspace connection in single-connection mode).
        self.connections: ConnectionSet | None = None
        self.db_connection: ConnectionResult | None = None
        self.workspace_connection: ConnectionResult | None = None
        self.monitoring_connection: ConnectionResult | None = None
        self.connection_mode: ConnectionMode = ConnectionMode.THREE
        self.sessions: SessionRegistry = SessionRegistry()
        # Database of the user's SQL session (autocomplete follows it).
        self.workspace_database: str = ""
        self.active_profile: Profile | None = None
        self.server_info: ServerInfo | None = None
        # Per-role loss state; live views stop and the status bar names the role.
        self.lost: dict[ConnectionRole, LostState] = {role: _OK for role in ConnectionRole}
        self._status_base: str = ""
        self.supervisor: ReconnectSupervisor | None = None
        # Background Monitoring sampler: created the first time the Monitoring
        # screen opens, then runs until disconnect or reconnect.
        self.sampler: MonitoringSampler | None = None
        self._log_level: str = ""
        self._watchdog: StallWatchdog | None = None
        super().__init__()
        self.theme = self.settings.theme
        self._setup_logging()

    def on_mount(self) -> None:
        """Push the main workspace and open profiles if not connected."""
        size = self.size
        log_event("Terminal: columns=%s rows=%s", size.width, size.height)
        self._start_watchdog()
        self.push_screen(MainWorkspaceScreen())

        # If CLI provided connection params, connect directly
        if self.cli_options.connect_directly:
            self._cli_connect()
        else:
            # No connection yet — open profiles modal
            self.push_screen("profiles")

    def on_unmount(self) -> None:
        """Write the stop line when the app shuts down.

        The app exits on ``F10`` (``action_quit`` calls ``exit()``); ``on_unmount``
        fires for it (Textual 8.2.8, checked with the test pilot and in real runs:
        every clean exit in ``app.log`` has a ``Run stop`` line). After an exception or a kill the
        ``atexit`` fallback registered in ``_setup_logging`` writes the line (a
        hard kill writes none, which is the signal for "not a clean exit").
        ``log_run_stop`` writes only once.
        """
        if self._watchdog is not None:
            self._watchdog.stop()
        log_run_stop()

    def exit(self, *args: Any, **kwargs: Any) -> None:
        """Stop the stall watchdog first, then exit as Textual does.

        Textual stops its timers (the heartbeat among them) while it shuts down, before
        ``on_unmount`` runs. The watchdog would then see a missing heartbeat and log a
        stall that is only the shutdown (seen in ``app.log`` on every exit with ``F10``).
        """
        if self._watchdog is not None:
            self._watchdog.stop()
        super().exit(*args, **kwargs)

    def _start_watchdog(self) -> None:
        """Start the UI-thread stall detector (not at ``ERROR``: a warning would be dropped)."""
        if self._log_level == "ERROR":
            return
        self._watchdog = StallWatchdog(
            label=lambda: f"last_screen={current_screen_name()} last_nav={last_nav_label()}"
        )
        self._watchdog.start(self.set_interval)

    # --- Navigation timing (logging only; behavior and return values are unchanged) ---

    def push_screen(self, screen: Any, *args: Any, **kwargs: Any) -> Any:
        """Record the request for the log, then push the screen as Textual does."""
        record_nav("push", screen)
        return super().push_screen(screen, *args, **kwargs)

    def pop_screen(self) -> Any:
        """Record the request for the log, then pop the screen as Textual does."""
        record_nav("pop")
        return super().pop_screen()

    def switch_screen(self, screen: Any) -> Any:
        """Record the request for the log, then switch the screen as Textual does."""
        record_nav("switch", screen)
        return super().switch_screen(screen)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        """Show the dismiss key in the footer only while there is a message to dismiss."""
        if action == "clear_messages":
            return bool(self._notifications)
        return super().check_action(action, parameters)

    def action_show_help(self) -> None:
        """Open the help browser for the screen on view (``F1``); a second press closes it."""
        from mydba_tui.ui.help_topics import resolve_topic
        from mydba_tui.ui.screens.help_browser import HelpBrowser

        screen = self.screen
        if isinstance(screen, HelpBrowser):
            self.pop_screen()
            return
        self.push_screen(HelpBrowser(resolve_topic(screen)))

    def action_clear_messages(self) -> None:
        """Dismiss every message (toast) on screen."""
        self.clear_notifications()
        self.refresh_bindings()

    def notify(self, *args: Any, **kwargs: Any) -> Any:
        """Show a message, and update the footer so the dismiss key appears."""
        result = super().notify(*args, **kwargs)
        self.refresh_bindings()
        return result

    def watch_theme(self, theme: str) -> None:
        """Persist theme selection when the user changes it."""
        if theme != self.settings.theme:
            log_theme(self.settings.theme, theme)
            self.settings.theme = theme
            save_settings(self.settings)

    def search_themes(self) -> None:
        """Show theme picker with active theme indicator."""
        from textual.command import CommandPalette

        self.push_screen(
            CommandPalette(
                providers=[MyDBAThemeProvider],
                placeholder="Search for themes…",
            ),
        )

    def compose(self) -> ComposeResult:
        """Build the default screen layout (used before home screen mounts)."""
        yield Header()
        yield KeyFooter()

    def _setup_logging(self) -> None:
        """Initialize application logging based on settings."""
        override = self.cli_options.log_level
        level = override or self.settings.log_level
        setup_app_logging(level=level)
        self._log_level = level.upper()
        register_exit_fallback()
        log_run_start(
            version=__version__,
            settings_path=get_settings_path(),
            theme=self.settings.theme,
            log_level=level.upper(),
            level_source="cli" if override else "settings",
            sql_log=self.settings.sql_log_enabled,
            refresh_interval=self.settings.refresh_interval,
            export_format=self.settings.export_format,
        )
        log_event("Application started (version %s)", __version__)

    def _cli_connect(self) -> None:
        """Handle direct connection from CLI arguments."""

        from mydba_tui.config.profiles import load_profiles

        options = self.cli_options
        profile: Profile | None = None

        if options.profile_name:
            # Look up named profile
            profiles = load_profiles()
            profile = next((p for p in profiles if p.name == options.profile_name), None)
            if profile is None:
                self.notify(
                    f"Profile '{options.profile_name}' not found.",
                    severity="error",
                    timeout=10,
                )
                return
        elif options.cli_profile:
            profile = options.cli_profile

        if profile is None:
            return

        # Handle password prompt if -p was given without value
        password = profile.password
        if options.password_prompt and not password:
            # Can't prompt in TUI context — push to profiles screen with creds prompt
            from mydba_tui.ui.screens.password_prompt import (
                CredentialsPromptScreen,
            )

            self.push_screen(
                CredentialsPromptScreen(
                    profile_name=profile.name,
                    host=profile.host,
                    username=profile.username,
                    password="",
                ),
                callback=lambda creds: self._cli_connect_with_creds(profile, creds),
            )
            return

        # Connect directly via the profiles screen logic
        self._cli_do_connect(profile, password)

    def _cli_connect_with_creds(self, profile: Profile, creds: Credentials | None) -> None:
        """Handle credentials from CLI password prompt."""
        if creds is None:
            return
        profile.username = creds.username
        self._cli_do_connect(profile, creds.password)

    def _cli_do_connect(self, profile: Profile, password: str) -> None:
        """Perform the actual connection from CLI mode."""
        self.notify(f"Connecting to {profile.name} ...", severity="information")
        self._cli_connect_worker(profile, password)

    @work(thread=True)
    def _cli_connect_worker(self, profile: Profile, password: str) -> None:
        """Open the three connections off the UI thread."""
        try:
            with worker_span("app.connect"):
                cset, info = self.open_and_detect(profile, password)
        except Exception as e:
            self.call_from_thread(
                notify_failure, self, "Connection failed", e, "app.connect", mark_lost=False
            )
            return
        self.call_from_thread(self._on_cli_connected, profile, cset, info)

    def _on_cli_connected(
        self, profile: Profile, cset: ConnectionSet, info: ServerInfo | None
    ) -> None:
        """Adopt the connections opened from the command line."""
        self.apply_connection(profile, cset, info)
        # Switch to main workspace
        self.pop_screen()  # Pop profiles if it's on top
        self._reload_visible_screen()

    # --- Connection state management ---

    @staticmethod
    def _same_endpoint(a: Profile | None, b: Profile | None) -> bool:
        """Return True if two profiles target the same connection endpoint.

        Endpoint identity is (host, port, username). Reconnecting to the same
        endpoint is treated as a fresh MySQL session for the same logical work
        session, so the session log and editor contents are preserved.
        Switching endpoints rotates the session log and clears the workspace.
        """
        if a is None or b is None:
            return False
        return (a.host, a.port, a.username) == (b.host, b.port, b.username)

    # --- Roles, accessors, and per-role state (ADR-0008) ---

    @property
    def tool_role(self) -> ConnectionRole:
        """The role the UI thread's connection plays (Workspace in single mode)."""
        if self.connection_mode is ConnectionMode.SINGLE:
            return ConnectionRole.WORKSPACE
        return ConnectionRole.UI

    @property
    def connection_lost(self) -> bool:
        """True when the connection the UI thread uses is lost or reconnecting."""
        return self.is_lost(self.tool_role)

    def is_lost(self, role: ConnectionRole) -> bool:
        """True when a role's connection is lost or being reconnected."""
        return self.lost[role].kind != "ok"

    def _sync_connections(self) -> None:
        """Point the accessors at the current set (call after any change to it)."""
        cset = self.connections
        if cset is None:
            self.db_connection = None
            self.workspace_connection = None
            self.monitoring_connection = None
            self.connection_mode = ConnectionMode.THREE
            self.sessions.clear()
            return
        self.connection_mode = cset.mode
        self.workspace_connection = cset.workspace
        self.db_connection = cset.tool_connection()
        self.monitoring_connection = cset.monitoring
        self.sessions.set(cset.session_ids())

    @staticmethod
    def open_and_detect(profile: Profile, password: str) -> tuple[ConnectionSet, ServerInfo | None]:
        """Open the connections and detect the server. Call from a worker thread only.

        Detection sends several statements (7, one round trip each), so it must not
        run on the UI thread. The result goes to ``apply_connection(server_info=...)``.

        Raises:
            Exception: The Workspace connection's error, as ``ConnectionSet.open``.
        """
        from mydba_tui.logging.timing import timed
        from mydba_tui.server import detect

        cset = ConnectionSet.open(profile, password)
        tool = cset.tool_connection()
        if tool is None:
            return cset, None
        with timed("server.detection", "ui"):
            return cset, detect(tool.connection)

    def apply_connection(
        self,
        profile: Profile,
        cset: ConnectionSet,
        server_info: ServerInfo | None = None,
    ) -> None:
        """Apply freshly opened connections as the active ones.

        Closes any previous set (and its SSH tunnel) to avoid leaks, stops the
        background threads of the old set, updates all shared app state, builds
        the status, and starts the reconnect supervisor. If the new profile
        targets a different endpoint than the previous one, the SQL workspace
        session log is rotated and its editor/results cleared.

        Args:
            profile: The connected profile.
            cset: The opened connections to adopt.
            server_info: Detection result from ``open_and_detect`` (run on a worker).
                When None, detection runs here, on the calling thread.
        """
        from mydba_tui.server import detect
        from mydba_tui.ui.screens.profiles import build_connection_status

        previous_profile: Profile | None = getattr(self, "active_profile", None)
        # First connect (no previous profile) is not a "change" — there is
        # nothing to rotate or clear. Only an actual switch between two
        # different endpoints should reset the workspace.
        is_first_connect = previous_profile is None
        endpoint_changed = not is_first_connect and not self._same_endpoint(
            previous_profile, profile
        )

        # Stop background work and close the previous set before replacing it. A
        # sampler that was running restarts on the new connection (fresh history).
        previous = self.connections
        sampler_was_running = self.sampler is not None
        stopping = self._stop_background()
        self.sampler = None
        self._retire(previous if previous is not cset else None, stopping)

        self.connections = cset
        self.active_profile = profile
        self.lost = {role: _OK for role in ConnectionRole}
        self._sync_connections()

        tool = self.db_connection
        if server_info is None and tool is not None:
            server_info = detect(tool.connection)
        self.server_info = server_info
        if server_info is not None:
            self._status_base = build_connection_status(profile, server_info, load_profile_groups())
            self.workspace_database = server_info.current_database or ""
            log_event(
                "Connected: profile=%s host=%s port=%s vendor=%s version=%s mode=%s",
                profile.name,
                profile.host,
                profile.port,
                server_info.vendor or "unknown",
                server_info.version or "unknown",
                cset.mode.value,
            )

        # Any new connection invalidates cached metadata used by autocomplete,
        # since the server catalog may differ (fresh session or new endpoint).
        self._invalidate_metadata_caches()

        self._start_supervisor(cset)
        if sampler_was_running:
            self.ensure_monitoring_sampler()
        for notice in cset.notices:
            self.notify(notice, severity="warning", timeout=12)
        cset.notices = []
        self._push_status_text()

        # Rotate the SQL workspace session log only when the endpoint changed.
        if endpoint_changed:
            self._reset_workspace_for_new_connection()

    @property
    def connection_status(self) -> str:
        """The status-bar text: profile and server, session ID, mode, and any loss."""
        return build_status_text(
            self._status_base,
            session_id=self.workspace_connection.session_id if self.workspace_connection else 0,
            mode=self.connection_mode,
            lost=self.lost,
        )

    def refuse_if_connection_busy(self, action: str) -> bool:
        """Refuse an action that would replace the connections while they are in use.

        Closing the Workspace connection while the SQL Workspace runs a statement
        on it would pull it out from under the worker thread. Returns True (and
        tells the user) when the action must wait.

        Args:
            action: What was attempted, for the message (for example "reconnecting").
        """
        cset = self.connections
        if cset is not None and cset.is_busy():
            self.notify(
                f"A statement is still running in the SQL Workspace. "
                f"Wait for it to finish before {action}.",
                title="Connection busy",
                severity="warning",
                timeout=8,
            )
            return True
        return False

    def mark_connection_lost(self, err: DbError, role: ConnectionRole | None = None) -> None:
        """Record that a connection is gone and reflect it in the status bar.

        Logged once per loss (a state change), not once per failed query. For the
        UI and Monitoring connections the supervisor starts retrying at once; the
        SQL Workspace connection waits for the user's manual reconnect.

        Args:
            err: The classified error that revealed the loss.
            role: Which connection failed. Defaults to the UI thread's connection.
        """
        role = role or self.tool_role
        if self.connection_mode is ConnectionMode.SINGLE and role is ConnectionRole.UI:
            role = ConnectionRole.WORKSPACE
        if self.is_lost(role):
            return
        log_event(
            "Connection lost: role=%s source=%s errno=%s",
            role.value,
            err.source or "-",
            err.errno if err.errno is not None else "-",
        )
        supervisor = self.supervisor
        if supervisor is not None and supervisor.notify_lost(role):
            self.lost[role] = LostState("reconnecting")
        else:
            self.lost[role] = LostState("lost")
        self._push_status_text()

    def on_reconnect_state(self, role: ConnectionRole, attempt: int, maximum: int) -> None:
        """A background reconnect attempt is starting (UI thread)."""
        if self.is_lost(role):
            self.lost[role] = LostState("reconnecting", attempt, maximum)
            self._push_status_text()

    def on_role_restored(self, role: ConnectionRole, result: ConnectionResult) -> None:
        """A lost UI or Monitoring connection was reopened (UI thread).

        The new connection replaces the role's slot here, on the UI thread, so no
        widget ever sees a half-swapped connection.
        """
        cset = self.connections
        if cset is None or self.supervisor is None:
            result.close()
            return
        old = cset.replace(role, result)
        self._close_quietly(old)
        self.lost[role] = _OK
        self._sync_connections()
        if role is ConnectionRole.MONITORING:
            self._monitoring_connection_changed()
        else:
            self._invalidate_metadata_caches()
        self.notify(f"{ROLE_LABEL[role]} connection restored.", severity="information")
        self._push_status_text()
        self._reload_visible_screen()

    def on_role_gave_up(self, role: ConnectionRole, err: DbError | None) -> None:
        """Automatic reconnect gave up on a role (UI thread)."""
        cset = self.connections
        if cset is None:
            return
        reason = f" ({err.short_reason()})" if err is not None else ""
        if role is ConnectionRole.MONITORING:
            self._close_quietly(cset.replace(ConnectionRole.MONITORING, None))
            self.lost[role] = _OK
            self._sync_connections()
            self._monitoring_connection_changed()
            self.notify(
                f"Monitoring connection could not be restored{reason}. "
                "Monitoring samples on the UI connection while its screen is open.",
                severity="warning",
                timeout=12,
            )
        elif self.is_lost(ConnectionRole.WORKSPACE):
            self.lost[role] = LostState("lost")
            self.notify(
                f"The server is unreachable{reason}. Press X to reconnect.",
                severity="error",
                timeout=12,
            )
        else:
            self._close_quietly(cset.fall_back_to_single())
            self.lost[role] = _OK
            self._sync_connections()
            self._invalidate_metadata_caches()
            self.notify(
                f"UI connection could not be restored{reason}. "
                "Running in single-connection mode; X starts fresh connections.",
                severity="warning",
                timeout=12,
            )
        log_event("Mode after give-up: role=%s mode=%s", role.value, self.connection_mode.value)
        self._push_status_text()
        self._reload_visible_screen()

    @staticmethod
    def _close_quietly(conn: ConnectionResult | None) -> None:
        if conn is None:
            return
        try:
            conn.close()
        except Exception:
            pass

    def _monitoring_connection_changed(self) -> None:
        """The Monitoring slot changed (restored or given up): point the sampler at it."""
        if self.sampler is not None:
            self.sampler.set_connection(self.monitoring_connection)

    def ensure_monitoring_sampler(self, interval: float | None = None) -> MonitoringSampler:
        """Start the background sampler if it is not running yet.

        Called when the Monitoring screen opens. From then on sampling continues
        whichever screen is shown, until disconnect, reconnect (it restarts on the
        new connection), or exit. Without a Monitoring connection the thread idles
        and the screen samples on the UI connection while it is shown (fallback).
        """
        from mydba_tui.ui.screens.administration import _current_interval

        if self.sampler is None:
            self.sampler = MonitoringSampler(
                on_update=lambda: self._post_ui(self.on_monitoring_updated),
                on_lost=lambda err, role: self._post_ui(self.mark_connection_lost, err, role),
                is_blocked=lambda: self.is_lost(ConnectionRole.MONITORING),
                server_info=lambda: self.server_info,
            )
        if not self.sampler.running:
            self.sampler.start(
                self.monitoring_connection,
                interval if interval is not None else _current_interval(self),
            )
        return self.sampler

    def on_monitoring_updated(self) -> None:
        """The sampler recorded a tick (UI thread): redraw Monitoring if it is shown."""
        try:
            screen = self.get_screen("monitoring", MonitoringScreen)
        except Exception:
            return
        screen.on_sampled()

    def _post_ui(self, fn: Any, *args: Any) -> None:
        """Run ``fn`` on the UI thread from a background thread (ignored on exit)."""
        try:
            self.call_from_thread(fn, *args)
        except Exception:
            pass

    def _start_supervisor(self, cset: ConnectionSet) -> None:
        self.supervisor = ReconnectSupervisor(
            cset,
            post=self._post_ui,
            on_state=self.on_reconnect_state,
            on_restored=self.on_role_restored,
            on_gave_up=self.on_role_gave_up,
        )

    def _stop_background(self) -> list[threading.Thread]:
        """Signal the supervisor and the Monitoring sampler to stop (never waits).

        Returns:
            Their threads, which may still be finishing a tick or a connect; pass
            them to ``_retire`` to be joined off the UI thread.
        """
        threads: list[threading.Thread] = []
        if self.supervisor is not None:
            thread = self.supervisor.stop(wait=False)
            if thread is not None:
                threads.append(thread)
            self.supervisor = None
        if self.sampler is not None:
            thread = self.sampler.stop(wait=False)
            if thread is not None:
                threads.append(thread)
        return threads

    @staticmethod
    def _retire(previous: ConnectionSet | None, threads: list[threading.Thread]) -> None:
        """Finish the old connections off the UI thread.

        Joining the sampler (a slow tick can take seconds on a slow link) and closing
        connections that a worker may still be using must not freeze the interface.
        A daemon thread waits for the sampler and supervisor threads, then closes the
        old set; on a worker ``close`` waits for each connection's guard, so nothing
        is closed under a running statement.
        """
        if previous is None and not threads:
            return

        def run() -> None:
            for thread in threads:
                thread.join(5.0)
            if previous is not None:
                previous.close(raise_if_busy=False)

        threading.Thread(target=run, name="mydba-retire", daemon=True).start()

    def _reload_visible_screen(self) -> None:
        """Ask the visible screen to reload (same hooks as after a manual reconnect)."""
        screen = self.screen
        for hook in ("reload_after_reconnect", "on_screen_resume"):
            method = getattr(screen, hook, None)
            if callable(method):
                try:
                    method()
                except Exception:
                    pass
                break

    def _push_status_text(self) -> None:
        """Copy the current status text into every mounted status bar."""
        from mydba_tui.ui.widgets import StatusBar

        text = self.connection_status
        for screen in list(self.screen_stack):
            try:
                for bar in screen.query(StatusBar):
                    bar.status_text = text
            except Exception:
                continue

    def _invalidate_metadata_caches(self) -> None:
        """Clear cached schema/object/column metadata used by autocomplete."""
        for attr in (
            "_autocomplete_cache",
            "_autocomplete_current_db",
            "_column_cache",
            "_schema_objects_map",
        ):
            if hasattr(self, attr):
                setattr(self, attr, None)

    def disconnect(self) -> None:
        """Close and clear the active connections, if any."""
        stopping = self._stop_background()
        self.sampler = None
        previous = self.connections
        self._retire(previous, stopping)
        if previous is not None:
            log_event("Disconnected")
        self.connections = None
        self._sync_connections()

    def _reset_workspace_for_new_connection(self) -> None:
        """Clear the SQL workspace state when switching connection endpoints."""
        try:
            workspace = self.get_screen("workspace", WorkspaceScreen)
        except Exception:
            return
        workspace.reset_for_new_connection()

    def reconnect(self, *, from_workspace: bool = False, confirmed: bool = False) -> None:
        """Start fresh: drop all three connections and open three new ones.

        Reconnect is about the user's main session. The UI and Monitoring
        connections heal themselves, so a manual reconnect always rebuilds all
        three (and leaves single-connection mode). The server-side session state
        of the SQL Workspace (transaction, variables, temporary tables) is reset.
        The editor contents and session log are kept (same endpoint).

        Outside the SQL Workspace the user gets no hint that their session is
        affected, so while the Workspace connection is alive that case asks first.
        If there is no active profile, opens the profiles screen instead.

        Args:
            from_workspace: Called from the SQL Workspace (no confirmation).
            confirmed: The confirmation dialog was already answered "yes".
        """
        profile: Profile | None = getattr(self, "active_profile", None)
        if profile is None:
            self.push_screen("profiles")
            return
        if self.refuse_if_connection_busy("reconnecting"):
            return
        if (
            not from_workspace
            and not confirmed
            and self.workspace_connection is not None
            and not self.is_lost(ConnectionRole.WORKSPACE)
        ):
            from mydba_tui.ui.widgets.confirm_dialog import ConfirmDialog

            def on_answer(answer: bool | None) -> None:
                if answer:
                    self.reconnect(confirmed=True)

            self.push_screen(
                ConfirmDialog(
                    "Reconnect ends your SQL session: an open transaction is rolled back, "
                    "and session settings and temporary tables are lost. Continue?"
                ),
                callback=on_answer,
            )
            return
        log_event("Reconnecting: profile=%s", profile.name)
        self.notify(f"Reconnecting to {profile.name} ...", severity="information")
        self._reconnect_worker(profile)

    @work(thread=True)
    def _reconnect_worker(self, profile: Profile) -> None:
        """Background worker that opens three new connections."""
        # The vault of the current set holds the password for reconnects (typed at
        # the prompt or stored in the profile); it is revealed only to connect.
        vault = self.connections.vault if self.connections is not None else None
        password = vault.reveal() if vault is not None else ""
        try:
            with worker_span("app.reconnect"):
                cset, info = self.open_and_detect(profile, password or profile.password)
        except Exception as e:
            self.call_from_thread(
                notify_failure, self, "Reconnect failed", e, "app.reconnect", mark_lost=False
            )
            return
        self.call_from_thread(self._on_reconnect_success, profile, cset, info)

    def _on_reconnect_success(
        self, profile: Profile, cset: ConnectionSet, info: ServerInfo | None
    ) -> None:
        """Adopt the new connections and refresh visible screens."""
        self.apply_connection(profile, cset, info)
        log_event("Reconnect finished: profile=%s", profile.name)
        self.notify(
            f"Reconnected to {profile.name}. Your SQL session is new: transaction, session "
            "variables, and temporary tables were reset.",
            severity="information",
            timeout=10,
        )
        self._reload_visible_screen()


def main() -> None:
    """Application entry point."""
    from mydba_tui.cli import parse_args

    options = parse_args()
    install_crash_hooks()
    app = MyDBAApp(cli_options=options)
    app.run()


if __name__ == "__main__":
    main()
