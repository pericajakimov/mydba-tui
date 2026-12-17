"""
Administration screen.

Provides operational visibility for day-to-day administration. The first
section is the Process List: a live, filterable view of active MySQL sessions
with the ability to terminate a session or its running query.

All SQL executed here is written to the SQL log for transparency.
"""

from __future__ import annotations

import functools
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from rich.markup import escape as rich_escape
from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.content import Content
from textual.css.query import NoMatches
from textual.screen import ModalScreen, Screen
from textual.timer import Timer
from textual.widgets import (
    DataTable,
    Header,
    Input,
    Static,
    TabbedContent,
    TabPane,
    Tabs,
)

from mydba_tui.config.defaults import DEFAULT_REFRESH_INTERVAL, REFRESH_INTERVAL_CHOICES
from mydba_tui.connection.connection_set import ConnectionMode
from mydba_tui.logging.actions import log_interval, log_live
from mydba_tui.logging.nav import LoggedScreen, log_graph_draw, log_tab_shown
from mydba_tui.logging.timing import timed
from mydba_tui.renderers.copy_text import CopyDoc, info_document, key_value_lines
from mydba_tui.services.connections import ConnectionStat, fetch_connection_stats
from mydba_tui.services.errors import DbError, ErrorCategory
from mydba_tui.services.innodb_status import (
    HLL_ERROR,
    HLL_WARN,
    TRX_AGE_ERROR_SECONDS,
    TRX_AGE_WARN_SECONDS,
    WORKSPACE_STATEMENT,
    DeadlockInfo,
    InnoDbStatus,
    fetch_innodb_status,
    split_deadlock_blocks,
    threshold_level,
)
from mydba_tui.services.innodb_status import compute_verdict as compute_innodb_verdict
from mydba_tui.services.locks import LOCK_COLUMNS, LockWait, fetch_lock_waits
from mydba_tui.services.metadata_locks import (
    MDL_COLUMNS,
    MetadataLockWait,
    fetch_metadata_lock_waits,
)
from mydba_tui.services.performance import (
    GridData,
    StatementDigestSample,
    fetch_breakdown,
    fetch_statement_digest_sample,
    fetch_view,
)
from mydba_tui.services.processlist import (
    PROCESS_COLUMNS,
    ProcessRow,
    fetch_processes,
    kill_session,
)
from mydba_tui.services.replication import (
    ReplicationFeatures,
    ReplicationInfo,
    fetch_replication,
)
from mydba_tui.services.replication_clients import apply_rates
from mydba_tui.services.replication_findings import compute_verdict
from mydba_tui.services.sessions import LEGEND, KillDecision, check_kill
from mydba_tui.services.status import fetch_status
from mydba_tui.services.transactions import (
    TRANSACTION_COLUMNS,
    StatementHistoryEntry,
    TransactionRow,
    fetch_statement_history,
    fetch_transactions,
)
from mydba_tui.services.users import USER_COLUMNS, UserAccount, fetch_users
from mydba_tui.services.variables import fetch_variables
from mydba_tui.ui import copy_docs, keymap, replication_graph, replication_page
from mydba_tui.ui.background import LOADING, BackgroundLoad, background_connection
from mydba_tui.ui.copy_docs import explain_mode as _explain_mode
from mydba_tui.ui.copy_docs import format_seconds as _format_seconds
from mydba_tui.ui.copy_docs import format_time_field as _format_time_field
from mydba_tui.ui.copy_docs import meta_value as _meta_value
from mydba_tui.ui.copying import CopyMixin, static_plain
from mydba_tui.ui.errors import (
    error_markup,
    notify_failure,
    reconnect_hint,
    report_view_error,
)
from mydba_tui.ui.help_topics import help_topic
from mydba_tui.ui.navigation import ModuleKeys
from mydba_tui.ui.replication_page import banner_markup, legend_markup, replication_copy_text
from mydba_tui.ui.screens.workspace import WorkspaceScreen
from mydba_tui.ui.widgets import ConfirmDialog, StatusBar
from mydba_tui.ui.widgets.copy_hint import copy_hint
from mydba_tui.ui.widgets.grid_table import fill_grid
from mydba_tui.ui.widgets.key_footer import KeyFooter


def _current_interval(app: object) -> int:
    """The active auto-refresh interval (seconds) from app settings."""
    value = getattr(getattr(app, "settings", None), "refresh_interval", DEFAULT_REFRESH_INTERVAL)
    try:
        return max(1, int(value))
    except (TypeError, ValueError):
        return DEFAULT_REFRESH_INTERVAL


def _cycle_interval(app: object) -> int:
    """Advance the app's auto-refresh interval to the next fixed choice.

    Cycles through REFRESH_INTERVAL_CHOICES (wrapping around), persists the new
    value to settings, and returns it. Shared by every auto-refreshing view so
    changing the interval on one tab applies everywhere.
    """
    from mydba_tui.config import save_settings

    settings = getattr(app, "settings", None)
    current = _current_interval(app)
    choices = REFRESH_INTERVAL_CHOICES
    try:
        nxt = choices[(choices.index(current) + 1) % len(choices)]
    except ValueError:
        # Current value isn't one of the choices — snap to the first.
        nxt = choices[0]
    if settings is not None:
        settings.refresh_interval = nxt
        try:
            save_settings(settings)
        except Exception:
            pass
    return nxt


# Maximum characters of the Info (query) column shown inline in the table.
_INFO_TRUNCATE = 80

# Maximum characters of the State column shown inline (some replication states
# are very long, e.g. "Source has sent all binlog to replica; ...").
_STATE_TRUNCATE = 30


def _kv_block(rows: list[tuple[str, str]]) -> list[str]:
    """Format (label, value) pairs as an aligned block (vertical/\\G style).

    Labels are right-aligned to a common width and separated from values by a
    colon, so every value starts in the same column regardless of label
    length. Rich markup in values does not affect the label alignment (only the
    label text is measured).
    """
    if not rows:
        return []
    width = max(len(label) for label, _ in rows)
    return [f"  {label:>{width}} : {value}" for label, value in rows]


def _compact_count(value: float) -> str:
    """Format a count compactly for chart axes (e.g. 1.5k, 2.0M)."""
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if value >= 1_000:
        return f"{value / 1_000:.1f}k"
    return f"{int(value)}"


def _render_hll_chart(
    samples: list[int], width: int, height: int, interval: int, window_seconds: int = 30 * 60
) -> Text:
    """Render the history-list-length trend over a fixed time window.

    Uses the shared framed renderer (same look as the replica-lag chart). The
    y ceiling has a floor so a healthy near-zero series reads as a baseline.
    """
    from mydba_tui.renderers.chart import render_timeseries

    if not samples:
        return Text()
    peak = max(samples)
    return render_timeseries(
        [float(v) for v in samples],
        width,
        height,
        interval,
        window_seconds,
        color="cyan",
        y_max=float(max(peak, 100)),
        value_fmt=_compact_count,
    )


def _start_history_load(modal: Any, conn_id: int) -> None:
    """Read a connection's statement history on a worker and show it in the modal.

    The modal opens at once with a "Loading..." line in ``#detail-history``; the
    read runs on the UI connection's worker, so nothing waits on the network.
    """
    load: BackgroundLoad[list[StatementHistoryEntry]] = BackgroundLoad(
        modal, "administration.statement_history"
    )
    modal._history_load = load

    def show(content: Any) -> None:
        modal.query_one("#detail-history", Static).update(content)

    def done(history: list[StatementHistoryEntry]) -> None:
        modal._history = history
        show(_history_content(history))

    def fail(exc: BaseException) -> None:
        err = report_view_error(modal, exc, "administration.statement_history", role=load.role)
        modal._history = err
        show(error_markup(err))

    started = load.start(
        lambda conn: fetch_statement_history(conn, conn_id),
        done,
        fail,
        use="ui",
    )
    if not started:
        modal._history = None
        show("[dim]Not connected to a database.[/dim]")


def _kill_in_background(view: Any, process_id: int, *, query_only: bool, message: str) -> None:
    """Send KILL from a worker (UI connection), then report and refresh.

    Args:
        view: The Administration view that asked (it shows the message and refreshes).
        process_id: The session to kill.
        query_only: ``KILL QUERY`` instead of ``KILL``.
        message: The text shown on success.
    """
    load: BackgroundLoad[None] = BackgroundLoad(view, "administration.kill")
    view._kill_load = load

    def done(_: None) -> None:
        view.notify(message)
        view.action_refresh()

    def fail(exc: BaseException) -> None:
        notify_failure(view, "Kill failed", exc, "administration.kill")

    started = load.start(
        lambda conn: kill_session(conn, process_id, query_only=query_only),
        done,
        fail,
        use="ui",
        key=process_id,
    )
    if not started:
        view._show_message("[yellow]Not connected to a database.[/yellow]")


def _history_content(history: list[StatementHistoryEntry] | DbError | None) -> Any:
    """Statement history as content for a Static: markup text or an aligned Rich table.

    Used by the detail modals (Transactions, InnoDB Locks, Metadata Locks) so a
    session's recent statements are shown consistently.

    Args:
        history: The statements (most recent first), an empty list, a DbError
            when the lookup failed, or None when not connected.
    """
    from rich.table import Table

    from mydba_tui.ui.mysql_highlight import highlight_mysql

    if isinstance(history, DbError):
        return error_markup(history)
    if history is None:
        return "[dim]Not connected to a database.[/dim]"
    if not history:
        return "[dim]No recent statements.[/dim]"
    table: Table = Table(expand=True, show_edge=False, pad_edge=False)
    table.add_column("#", justify="right", style="dim", no_wrap=True)
    table.add_column("Duration", justify="right", style="dim", no_wrap=True)
    table.add_column("Statement", ratio=1)
    for i, entry in enumerate(history, 1):
        duration = f"{entry.duration_ms:.1f} ms" if entry.duration_ms else "—"
        table.add_row(str(i), duration, highlight_mysql(entry.sql))
    return table


def _render_statement_history(
    history: list[StatementHistoryEntry] | DbError | None,
) -> Static:
    """Statement history inside a Static widget (see ``_history_content``)."""
    return Static(_history_content(history), classes="detail-sql")


def _screen_is_visible(widget: object) -> bool:
    """Return True if the widget's screen is the one the user is looking at.

    Textual keeps timers running on installed screens that are no longer shown
    (for example Monitoring after Esc, or Administration while the SQL Workspace
    is open), so live timers must check this themselves. A screen counts as
    visible when it is on the screen stack with only modal screens above it
    (a detail modal over a tab still shows the tab behind it).
    """
    from textual.screen import ModalScreen
    from textual.widget import Widget

    if not isinstance(widget, Widget):
        return True
    try:
        screen = widget if isinstance(widget, Screen) else widget.screen
        stack = list(widget.app.screen_stack)
    except Exception:
        return True
    if screen not in stack:
        return False
    above = stack[stack.index(screen) + 1 :]
    return all(isinstance(s, ModalScreen) for s in above)


_background_connection = background_connection


def _can_poll(widget: object) -> bool:
    """Return True if a live timer may query the server right now.

    False while the widget's screen is hidden. With a Monitoring connection the
    load runs on a worker thread, so nothing else blocks it (not a running SQL
    Workspace statement, not a lost UI connection). Without one (fallback) the
    load runs on a worker over the UI connection, so a live tick also needs that
    connection not lost and not busy (it would only queue behind the statement).
    Manual refresh (R) does not use this check.
    """
    from mydba_tui.connection import ConnectionResult

    if not _screen_is_visible(widget):
        return False
    app = getattr(widget, "app", None)
    if _background_connection(app) is not None:
        return True
    if getattr(app, "connection_lost", False):
        return False
    conn_result = getattr(app, "db_connection", None)
    return not (isinstance(conn_result, ConnectionResult) and conn_result.is_busy())


def _start_load(
    view: Any,
    fetch: Callable[[], Any],
    on_done: Callable[[Any], None],
    on_fail: Callable[[BaseException], None],
    source: str = "",
) -> bool | None:
    """Run a data load for a view: on a worker thread over the Monitoring connection.

    Every Administration data load (first load, ``R``, live tick) goes through
    here. The fetch runs on a worker thread holding the connection's guard (the
    Monitoring connection, or the UI connection when there is none), and the result
    is handed back to the UI thread; the interface never waits for the query.
    Detail dialogs and kills use ``BackgroundLoad`` on the UI connection.

    The view sets ``view._load_conn`` and ``view._load_role`` before ``fetch`` runs
    so its ``_fetch`` can read the right connection with ``view._conn()``.

    Args:
        view: The widget loading data.
        fetch: Reads the data (may run on a worker thread; must not touch widgets).
        on_done: Gets the result, on the UI thread.
        on_fail: Gets the exception, on the UI thread.
        source: Source name for the application log (default: from the view's
            ``id_prefix``), the same name the SQL log uses.

    Returns:
        None when not connected (the caller says so), False when a load for this
        view is already running (skipped), True when started or finished.
    """
    from mydba_tui.connection import ConnectionResult

    if getattr(view, "_loading", False):
        return False
    app = view.app
    background = _background_connection(app)
    conn = background or getattr(app, "db_connection", None)
    if not isinstance(conn, ConnectionResult):
        return None
    view._load_conn = conn
    view._load_role = conn.role
    source = source or f"administration.{getattr(view, 'id_prefix', 'view')}"
    role = str(getattr(conn.role, "value", conn.role))

    def timed_fetch() -> Any:
        """Run ``fetch`` and log its source, role, thread, duration, and row count."""
        with timed(source, role) as timer:
            result = fetch()
            try:
                timer.rows = len(result)
            except TypeError:
                pass
            return result

    view._loading = True

    def finish(callback: Callable[[Any], None], payload: Any) -> None:
        view._loading = False
        if view.is_attached:
            callback(payload)

    def skip(_: Any) -> None:
        """Nothing to hand over: the view was hidden while the load waited."""

    def work() -> None:
        try:
            with conn.guard.hold():
                # ``_wanted`` is a plain bool set on the UI thread when a tab is
                # shown or hidden. A load that waited for the guard and whose tab
                # was left meanwhile is not worth the round trips; the tab loads
                # again when it is shown (its data is still empty).
                if not getattr(view, "_wanted", True):
                    app.call_from_thread(finish, skip, None)
                    return
                result = timed_fetch()
        except Exception as exc:
            app.call_from_thread(finish, on_fail, exc)
        else:
            app.call_from_thread(finish, on_done, result)

    view.run_worker(work, name="admin-load", thread=True, exit_on_error=False)
    return True


# --- The tool's own sessions (ADR-0008): marking and kill rules ----------------


def _app_of(widget: Any) -> object | None:
    """The widget's app, or None when it is not attached to one (unit tests)."""
    try:
        return widget.app  # type: ignore[no-any-return]
    except Exception:
        return None


# Header of the icon column. Icons live in their own column so the ID columns keep
# their normal alignment.
ICON_HEADER = " "


def _icon_cell(app: object | None, session_id: int) -> Text:
    """The icon-column cell for a session.

    The tool's own sessions get an orange glyph (``▶`` the user's SQL Workspace
    session, ``◆`` the UI and Monitoring sessions); every other session gets a gray
    circle. The glyph differs by kind, so the mark does not depend on color alone.
    Display only: row keys, filtering, and sorting keep using the plain ID.
    """
    registry = getattr(app, "sessions", None)
    if registry is None:
        return Text("")
    glyph, style = registry.icon(session_id)
    return Text(glyph, style=style)


def _with_icon_columns(columns: list[str], *before: str) -> tuple[str, ...]:
    """Insert an icon column in front of each named ID column."""
    out: list[str] = []
    for col in columns:
        if col in before:
            out.append(ICON_HEADER)
        out.append(col)
    return tuple(out)


def _session_phrase(app: object | None, session_id: int) -> str:
    """ "your SQL Workspace session", "mydba UI session", ... or '' for others."""
    registry = getattr(app, "sessions", None)
    return (registry.label(session_id) or "") if registry is not None else ""


def _session_tag(app: object | None, session_id: int) -> str:
    """A dim markup suffix naming one of the tool's own sessions (or '')."""
    phrase = _session_phrase(app, session_id)
    return f" [dim]({rich_escape(phrase)})[/dim]" if phrase else ""


def _legend_flag(app: object | None) -> list[str]:
    """The info-line legend for the session marks (empty when none are known)."""
    registry = getattr(app, "sessions", None)
    return [LEGEND] if registry is not None and registry.any_marked else []


def _kill_decision(view: Any, session_id: int, *, query_only: bool) -> KillDecision | None:
    """Apply the kill rules; tells the user and returns None when refused."""
    app = view.app
    registry = getattr(app, "sessions", None)
    if registry is None:
        return KillDecision(True)
    decision = check_kill(
        registry,
        session_id,
        query_only=query_only,
        mode=getattr(app, "connection_mode", ConnectionMode.THREE),
    )
    if not decision.allowed:
        view.notify(decision.reason, severity="warning")
        return None
    return decision


def _with_warning(message: str, decision: KillDecision) -> str:
    """Add the own-Workspace-session warning to a confirmation message."""
    return f"{message}\n\n{decision.warning}" if decision.warning else message


def _view_is_active_tab(widget: object) -> bool:
    """Return True if the widget's enclosing TabPane is the active tab.

    Used by live views to skip background auto-refresh (and its DB query) when
    their tab is not visible. Defaults to True if the structure can't be
    resolved, so a view never silently stops refreshing.
    """
    from textual.widget import Widget
    from textual.widgets import TabbedContent, TabPane

    if not isinstance(widget, Widget):
        return True
    pane: TabPane | None = None
    node: Widget | None = widget
    while node is not None:
        if isinstance(node, TabPane):
            pane = node
            break
        parent = node.parent
        node = parent if isinstance(parent, Widget) else None
    if pane is None:
        return True
    tabbed = pane.parent
    while tabbed is not None and not isinstance(tabbed, TabbedContent):
        tabbed = tabbed.parent
    if not isinstance(tabbed, TabbedContent):
        return True
    return tabbed.active == pane.id


def _shown_in_tabs(widget: object) -> bool:
    """True when every tab pane around the widget is the active one (nested tabs too)."""
    from textual.widget import Widget
    from textual.widgets import TabbedContent, TabPane

    node = widget.parent if isinstance(widget, Widget) else None
    while node is not None:
        if isinstance(node, TabPane):
            tabbed = node.parent
            while tabbed is not None and not isinstance(tabbed, TabbedContent):
                tabbed = tabbed.parent
            if isinstance(tabbed, TabbedContent) and tabbed.active != node.id:
                return False
        node = node.parent
    return True


def _build_workspace_snippet(proc: ProcessRow) -> str:
    """Build the SQL snippet (metadata comment header + query) for the workspace."""
    query = (proc.info or "").strip()
    lines = [
        "-- SQL from PROCESSLIST",
        f"-- Connection Id: {proc.id}",
        f"-- User: {_meta_value(proc.user)}",
        f"-- Host: {_meta_value(proc.host)}",
        f"-- DB: {_meta_value(proc.db)}",
        f"-- Command: {_meta_value(proc.command)}",
        f"-- Time: {_format_time_field(proc.time)}",
        f"-- State: {_meta_value(proc.state)}",
        f"-- Program: {_meta_value(proc.program)}",
        "",
        query,
    ]
    return "\n".join(lines)


def _build_transaction_snippet(trx: TransactionRow) -> str:
    """Build the SQL snippet (metadata comment header + query) for a transaction."""
    query = (trx.query or "").strip()
    lines = [
        "-- SQL from transaction",
        f"-- Trx ID: {trx.trx_id}",
        f"-- Connection Id: {trx.conn_id}",
        f"-- User: {_meta_value(trx.user)}",
        f"-- Host: {_meta_value(trx.host)}",
        f"-- DB: {_meta_value(trx.db)}",
        f"-- State: {_meta_value(trx.state)}",
        f"-- Started: {_meta_value(trx.started)}",
        f"-- Age: {_format_time_field(trx.age_seconds)}",
        f"-- Rows locked: {trx.rows_locked}",
        "",
        query,
    ]
    return "\n".join(lines)


class _CopyRead:
    """A read that only a copy needs: a statement history, grants, a digest sample.

    Started when ``G`` or ``F`` is pressed on a grid row (the detail modal reads the
    same data when it opens). ``load`` is what the copy waits for; ``value`` is the
    result: the data, a ``DbError``, ``None`` (not connected) or ``NOT_READ``.
    """

    def __init__(self, view: Any, source: str) -> None:
        self.load: BackgroundLoad[Any] = BackgroundLoad(view, source)
        self.value: Any = copy_docs.NOT_READ
        self._view = view
        self._source = source

    def start(self, fetch: Callable[[Any], Any], key: object = None) -> None:
        self.value = copy_docs.NOT_READ

        def done(result: Any) -> None:
            self.value = result

        def fail(exc: BaseException) -> None:
            self.value = report_view_error(self._view, exc, self._source, role=self.load.role)

        if not self.load.start(fetch, done, fail, use="ui", key=key):
            self.value = None


class _FlagLoad:
    """Presents a view's plain ``_loading`` flag as a load the copy can wait for."""

    def __init__(self, view: Any) -> None:
        self._view = view

    @property
    def running(self) -> bool:
        return bool(getattr(self._view, "_loading", False))


def _pane_text(view: Any, *ids: str) -> str:
    """The text of the view's ``Static`` parts (by id) as shown, blank line between."""
    parts = [static_plain(view.query_one(f"#{i}", Static)).strip() for i in ids]
    return "\n\n".join(p for p in parts if p)


def _copy_read(view: Any, attribute: str, source: str) -> _CopyRead:
    """The view's ``_CopyRead`` stored under ``attribute`` (made on first use)."""
    read = getattr(view, attribute, None)
    if read is None:
        read = _CopyRead(view, source)
        setattr(view, attribute, read)
    return read


def _read_loads(view: Any, *attributes: str) -> list[Any]:
    """The loads of the view's ``_CopyRead`` attributes that exist (for ``copy_loads``)."""
    return [r.load for r in (getattr(view, a, None) for a in attributes) if r is not None]


class LiveTableView(CopyMixin, Vertical):
    """Base for a live, auto-refreshing, filterable multi-column table view.

    Provides the shared machinery for the Process List, Connections, and
    Transactions sections: an auto-refresh timer gated on the active tab, a
    pausable refresh (``p``) with manual refresh (``r``), a client-side text
    filter (``/`` with Esc to clear), cursor preservation across refreshes, and
    an info line with paused/filter flags.

    Subclasses configure the DOM id prefix, column headers, filter placeholder,
    and noun, and implement the data hooks: ``_fetch``, ``_row_key``,
    ``_row_cells``, and ``_matches``.
    """

    BINDINGS = keymap.bindings("admin.table", "copy")

    # Live-update bindings, added by subclasses that support live refresh (all
    # except Users). Kept out of the base BINDINGS so manual-only tabs don't
    # surface L/I in the footer (Textual merges bindings up the MRO).
    LIVE_BINDINGS = keymap.bindings("admin.live")

    DEFAULT_CSS = """
    LiveTableView {
        height: 1fr;
    }

    LiveTableView .live-info {
        height: auto;
        max-height: 4;
        color: $text-muted;
        padding: 0 1;
    }

    LiveTableView .live-table {
        height: 1fr;
    }

    LiveTableView .live-filter {
        display: none;
        height: auto;
        border: tall $border;
    }

    LiveTableView .live-filter.visible {
        display: block;
    }
    """

    # --- Subclass configuration (override) ---
    id_prefix: str = "live"
    columns: tuple[str, ...] = ()
    filter_placeholder: str = "Filter — Enter to keep, Esc to clear"
    noun: str = "rows"
    # When True, the view offers opt-in live updates (L toggles them; I cycles
    # the interval). Live updates are always OFF until the user turns them on —
    # the view loads its data once on open and otherwise refreshes only on R.
    # When False the view has no live option at all (e.g. Users).
    supports_live: bool = True

    # --- Data hooks (subclasses implement) ---
    def _fetch(self) -> list[object]:
        """Return the current list of row items. Subclasses override."""
        raise NotImplementedError

    def _row_key(self, item: object) -> str:
        """Return a stable string key for an item (for cursor preservation)."""
        raise NotImplementedError

    def _row_cells(self, item: object) -> list[Text]:
        """Return the styled cells for an item, in column order."""
        raise NotImplementedError

    def _matches(self, item: object, needle: str) -> bool:
        """Return True if the item matches the (lowercased) filter needle."""
        raise NotImplementedError

    def _extra_flags(self) -> list[str]:
        """Optional extra info-line flags (e.g. a hide-sleeping toggle)."""
        return []

    def _pre_filter(self, items: list[object]) -> list[object]:
        """Optional non-text filtering applied before the text filter."""
        return items

    def __init__(self) -> None:
        """Initialize live view state."""
        super().__init__()
        self._items: list[object] = []
        # Live updates are opt-in and start OFF; the view loads once on open.
        self._live: bool = False
        self._filter: str = ""
        self._refresh_timer: Timer | None = None
        # The last fetch failure, if the most recent load failed.
        self._error: DbError | None = None
        # A load runs on a worker thread over the Monitoring connection (see
        # ``_start_load``); ``_load_conn`` is the connection it uses.
        self._loading: bool = False
        self._load_conn: Any = None
        self._load_role: Any = None
        # Which columns are right-aligned (numeric); see ``_sync_alignment``.
        self._numeric_cols: list[bool] = [False] * len(self.columns)

    # --- DOM helpers ---

    @property
    def _info_id(self) -> str:
        return f"{self.id_prefix}-info"

    @property
    def _table_id(self) -> str:
        return f"{self.id_prefix}-table"

    @property
    def _filter_id(self) -> str:
        return f"{self.id_prefix}-filter"

    def compose(self) -> ComposeResult:
        """Build the live table layout."""
        yield Static("", id=self._info_id, classes="live-info")
        table: DataTable[Text] = DataTable(
            id=self._table_id, classes="live-table", zebra_stripes=True
        )
        table.cursor_type = "row"
        yield table
        yield Input(placeholder=self.filter_placeholder, id=self._filter_id, classes="live-filter")

    def on_mount(self) -> None:
        """Set up the table columns. The data loads when the tab is first shown.

        The first load is started by ``refresh_data()``, called by the screen's
        tab handler for the shown tab only. Loading here would start a load for
        every tab at once (all panes are mounted together), and Textual runs this
        handler for subclasses too, even when they define their own. Live updates
        are opt-in (L); the refresh timer is created only then.
        """
        table = self.query_one(f"#{self._table_id}", DataTable)
        for key, label in self._column_defs():
            table.add_column(label, key=key)

    def _column_defs(self) -> list[tuple[str, str]]:
        """The (key, label) of every column. Subclasses with dynamic columns override.

        Keys are positional: the icon columns share the same (blank) header.
        """
        return [(f"c{index}", col) for index, col in enumerate(self.columns)]

    def _sync_alignment(self, table: DataTable[Text], cells_all: list[list[Text]]) -> None:
        """Right-align numeric columns, rebuilding the columns only when that changes.

        The decision uses the cells of all items, not only the filtered ones, so
        typing in the filter never moves a column. A header cannot be re-aligned
        on an existing column, so the columns are rebuilt when the flags change.
        """
        from mydba_tui.renderers.table import align_header, numeric_columns

        defs = self._column_defs()
        flags = numeric_columns([[c.plain for c in row] for row in cells_all], parse_strings=True)
        flags = (flags + [False] * len(defs))[: len(defs)]
        if flags == self._numeric_cols:
            return
        table.clear(columns=True)
        for (key, label), right in zip(defs, flags, strict=True):
            table.add_column(align_header(label, right), key=key)
        self._numeric_cols = flags

    def _start_timer(self) -> None:
        """(Re)start the live-update timer at the current interval."""
        if self._refresh_timer is not None:
            self._refresh_timer.stop()
        self._refresh_timer = self.set_interval(_current_interval(self.app), self._on_refresh_tick)

    def refresh_data(self) -> None:
        """Public hook to reload data (called when the tab is shown).

        Re-entering a tab is instant: if data is already loaded we keep it (a
        fresh query would be wasteful and could stutter a busy server). Only
        the first activation loads.
        """
        if self._items:
            return
        self._load_deferred()

    def _load_deferred(self) -> None:
        """Paint a loading note, then start the load on the next tick.

        The load itself runs on a worker thread (``_start_load``); the short delay
        only lets the tab paint its "Loading…" note first.
        """
        if not self._items:
            self._show_message("[cyan]⟳ Loading…[/cyan]")
            # Short timer so the loading note paints before the query blocks.
            self.set_timer(0.05, self.action_refresh)
        else:
            self.call_after_refresh(self.action_refresh)

    # --- Data loading ---

    def _on_refresh_tick(self) -> None:
        """Timer callback — fetch only while live AND this tab is active.

        Background tabs must not query the shared connection; that both wastes
        the connection and slows the visible tab.
        """
        if not self._live or not _view_is_active_tab(self):
            return
        if not _can_poll(self):  # hidden screen, lost connection, or busy
            return
        self.action_refresh()

    def _conn(self) -> Any:
        """The connection the current load reads from (set by ``_start_load``)."""
        return self._load_conn or self.app.db_connection  # type: ignore[attr-defined]

    def action_refresh(self) -> None:
        """Reload data (first load, ``R``, or a live tick).

        The query runs on a worker thread over the Monitoring connection (the UI
        connection when there is none), so the interface never waits for it.
        """
        started = _start_load(self, self._fetch, self._on_loaded, self._on_fetch_failed)
        if started is None:
            self._show_message("[yellow]Not connected to a database.[/yellow]")

    def _on_loaded(self, items: list[object]) -> None:
        """A load finished (UI thread)."""
        self._error = None
        self._render_table(items)

    # Error categories where the data cannot be shown at all, so the table is
    # cleared and a placeholder row says why (instead of looking empty/healthy).
    _CLEARING_CATEGORIES = (ErrorCategory.ACCESS_DENIED, ErrorCategory.UNAVAILABLE)
    _PLACEHOLDER_KEY = "__unavailable__"

    def _on_fetch_failed(self, exc: BaseException) -> None:
        """Handle a failed load through the shared error path.

        A lost connection keeps the last rows visible (so they can still be read
        or copied). Access and unavailable errors clear the table and show a
        placeholder row. Other errors keep the rows and show the message.
        """
        err = report_view_error(self, exc, f"administration.{self.id_prefix}", role=self._load_role)
        self._error = err
        if err.category in self._CLEARING_CATEGORIES:
            self._items = []
        self._render_table(self._items)

    def _stop_live(self) -> None:
        """Turn live updates off (used on connection loss and by the toggle)."""
        self._live = False
        if self._refresh_timer is not None:
            self._refresh_timer.stop()
            self._refresh_timer = None

    def _error_info_markup(self) -> str:
        """Info-line markup for the current error, with the reconnect hint."""
        assert self._error is not None
        return error_markup(self._error, reconnect=reconnect_hint(self.screen))

    def _add_placeholder_row(self, table: DataTable[Text]) -> None:
        """Add the single 'unavailable' row shown instead of an empty table."""
        assert self._error is not None
        reason = self._error.short_reason()
        if not table.columns:  # dynamic-column grids have none before the first load
            table.add_column("Status", key="Status")
        cells = [Text("") for _ in table.columns]
        cells[0] = Text("unavailable", style="yellow")
        if len(cells) > 1:
            cells[1] = Text(reason, style="dim")
        table.add_row(*cells, key=self._PLACEHOLDER_KEY)

    def _show_message(self, markup: str) -> None:
        """Show a message in the info line."""
        self.query_one(f"#{self._info_id}", Static).update(markup)

    def _render_table(self, items: list[object]) -> None:
        """Populate the table, preserving cursor position by row key."""
        from mydba_tui.renderers.table import align_cell

        self._items = items
        table = self.query_one(f"#{self._table_id}", DataTable)
        selected_key = self._selected_key()

        cells_by_item = {id(it): self._row_cells(it) for it in items}
        self._sync_alignment(table, list(cells_by_item.values()))
        table.clear()
        visible = self._visible_items()
        restore_row = 0
        for row_idx, item in enumerate(visible):
            key = self._row_key(item)
            cells = [
                align_cell(c, r)
                for c, r in zip(cells_by_item[id(item)], self._numeric_cols, strict=False)
            ]
            table.add_row(*cells, key=key)
            if key == selected_key:
                restore_row = row_idx

        if visible:
            try:
                table.move_cursor(row=restore_row)
            except Exception:
                pass
        elif self._error is not None and self._error.category in self._CLEARING_CATEGORIES:
            self._add_placeholder_row(table)

        self._update_info(len(visible), len(items))

    def _visible_items(self) -> list[object]:
        """Apply subclass pre-filter and the text filter."""
        result = self._pre_filter(self._items)
        if self._filter:
            needle = self._filter.lower()
            result = [it for it in result if self._matches(it, needle)]
        return result

    def _update_info(self, shown: int, total: int) -> None:
        """Update the info line above the table."""
        if self._error is not None:
            self._show_message(self._error_info_markup())
            return
        flags = []
        if self.supports_live:
            if self._live:
                flags.append(f"[green]● live[/green] every {_current_interval(self.app)}s")
            else:
                flags.append("[dim]○ live off[/dim]")
        flags.extend(self._extra_flags())
        if self._filter:
            flags.append(f"filter: '{self._filter}'")
        suffix = f"  ({', '.join(flags)})" if flags else ""
        self._show_message(f"[bold]{shown}[/bold] of {total} {self.noun}{suffix}")

    # --- Selection ---

    def _selected_key(self) -> str | None:
        """Return the row key of the selected row, if any."""
        table = self.query_one(f"#{self._table_id}", DataTable)
        if table.row_count == 0:
            return None
        try:
            row_key = table.coordinate_to_cell_key(table.cursor_coordinate).row_key
        except Exception:
            return None
        return None if row_key.value is None else str(row_key.value)

    def _selected_item(self) -> object | None:
        """Return the item for the selected row, if any."""
        key = self._selected_key()
        if key is None:
            return None
        return next((it for it in self._items if self._row_key(it) == key), None)

    # --- Copy (G) and save (F) ---

    copy_name: str = ""
    """What the view is called in a copied text and its message ("Process List")."""

    def _copy_name(self) -> str:
        return self.copy_name or re.sub(
            r"(?<!^)(?=[A-Z])", " ", type(self).__name__.removesuffix("View")
        )

    def copy_missing(self) -> str:
        """The message when no row is selected."""
        return "No row selected."

    def copy_doc(self) -> CopyDoc | None:
        """The selected row as ``Column: value`` lines (views about SQL override this)."""
        item = self._selected_item()
        if item is None:
            return None
        labels = [label for _, label in self._column_defs()]
        values = [cell.plain for cell in self._row_cells(item)]
        name = self._copy_name()
        body = key_value_lines(zip(labels, values, strict=False), ": ")
        return CopyDoc(info_document(f"{name} row", body), "info", f"{name} row")

    # --- View controls ---

    def action_toggle_live(self) -> None:
        """Turn live auto-refresh on or off (no-op for non-live views)."""
        if not self.supports_live:
            return
        self._live = not self._live
        if self._live:
            self._start_timer()
            self.action_refresh()  # refresh at once so the data is current
            self.notify(f"Live updates on — every {_current_interval(self.app)}s.")
            log_live(self.id_prefix, "on")
        else:
            self._stop_live()
            self._render_table(self._items)
            self.notify("Live updates off.")
            log_live(self.id_prefix, "off")

    def action_cycle_interval(self) -> None:
        """Cycle the live-update interval through the fixed choices."""
        if not self.supports_live:
            return
        new_interval = _cycle_interval(self.app)
        if self._live:
            self._start_timer()
        self._render_table(self._items)  # refresh the info-line "every Ns"
        self.notify(f"Live interval: {new_interval}s.")
        log_interval(self.id_prefix, new_interval)

    def action_filter(self) -> None:
        """Reveal the filter input and focus it."""
        flt = self.query_one(f"#{self._filter_id}", Input)
        flt.add_class("visible")
        flt.value = self._filter
        flt.focus()

    def on_input_changed(self, event: Input.Changed) -> None:
        """Apply the filter live as the user types."""
        if event.input.id == self._filter_id:
            self._filter = event.value.strip()
            self._render_table(self._items)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Dismiss the filter input on Enter, keeping the filter applied."""
        if event.input.id == self._filter_id:
            self._close_filter(clear=False)

    def on_key(self, event: events.Key) -> None:
        """Escape while the filter is focused clears it and returns to the table."""
        if event.key != "escape":
            return
        flt = self.query_one(f"#{self._filter_id}", Input)
        if flt.has_focus:
            event.stop()
            self._close_filter(clear=True)

    def _close_filter(self, *, clear: bool) -> None:
        """Hide the filter input and return focus to the table."""
        flt = self.query_one(f"#{self._filter_id}", Input)
        if clear:
            flt.value = ""
            self._filter = ""
            self._render_table(self._items)
        flt.remove_class("visible")
        self.query_one(f"#{self._table_id}", DataTable).focus()

    # --- Detail (Enter) ---

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        """Open the detail view for the selected row (subclasses override _show_detail)."""
        if event.data_table.id == self._table_id:
            self.action_show_detail()

    def action_show_detail(self) -> None:
        """Show details for the selected row. Subclasses override."""


@help_topic("administration/process-list", fallback="administration/panel")
class ProcessListView(LiveTableView):
    """Process List section — a live, filterable view of active sessions."""

    BINDINGS = [
        *LiveTableView.LIVE_BINDINGS,
        *keymap.bindings("admin.processlist"),
    ]

    copy_name = "Process List"
    id_prefix = "process"
    columns = (ICON_HEADER, *PROCESS_COLUMNS)
    filter_placeholder = "Filter (user, host, db, state, query) — Enter to keep, Esc to clear"
    noun = "sessions"

    def __init__(self) -> None:
        """Initialize process list state."""
        super().__init__()
        self._hide_sleeping: bool = False

    # --- Data hooks ---

    def _fetch(self) -> list[object]:
        conn_result = self._conn()
        server_info = getattr(self.app, "server_info", None)
        return list(fetch_processes(conn_result.connection, server_info))

    def _row_key(self, item: object) -> str:
        return str(item.id)  # type: ignore[attr-defined]

    def _row_cells(self, item: object) -> list[Text]:
        """Build styled cells for a process row."""
        from mydba_tui.renderers.table import styled_cell

        proc: ProcessRow = item  # type: ignore[assignment]
        info = proc.info or ""
        if len(info) > _INFO_TRUNCATE:
            info = info[:_INFO_TRUNCATE] + "…"
        state = proc.state or ""
        if len(state) > _STATE_TRUNCATE:
            state = state[:_STATE_TRUNCATE] + "…"
        cmd_style = "dim" if proc.command == "Sleep" else ""
        return [
            _icon_cell(_app_of(self), proc.id),
            styled_cell(proc.id),
            styled_cell(proc.user),
            styled_cell(proc.host),
            styled_cell(proc.db),
            Text(proc.command, style=cmd_style),
            styled_cell(proc.time),
            styled_cell(state),
            styled_cell(proc.program),
            Text(info),
        ]

    def _matches(self, item: object, needle: str) -> bool:
        proc: ProcessRow = item  # type: ignore[assignment]
        haystack = " ".join(
            str(v)
            for v in (
                proc.id,
                proc.user,
                proc.host,
                proc.db,
                proc.command,
                proc.state,
                proc.program,
                proc.info,
            )
        ).lower()
        return needle.lower() in haystack

    def _pre_filter(self, items: list[object]) -> list[object]:
        if self._hide_sleeping:
            return [it for it in items if it.command != "Sleep"]  # type: ignore[attr-defined]
        return items

    def _extra_flags(self) -> list[str]:
        flags = ["hiding sleeping"] if self._hide_sleeping else []
        return flags + _legend_flag(_app_of(self))

    def copy_doc(self) -> CopyDoc | None:
        """The selected session: its details as comments, then its full query."""
        proc = self._selected_process()
        if proc is None:
            return None
        return copy_docs.session_doc(proc, _session_phrase(self.app, proc.id))

    def _selected_process(self) -> ProcessRow | None:
        item = self._selected_item()
        return item  # type: ignore[return-value]

    # --- Actions ---

    def action_toggle_sleeping(self) -> None:
        """Toggle hiding of sleeping connections."""
        self._hide_sleeping = not self._hide_sleeping
        self._render_table(self._items)

    def action_kill_query(self) -> None:
        """Kill the running query of the selected session (keeps connection)."""
        self._confirm_kill(query_only=True)

    def action_kill_connection(self) -> None:
        """Kill the selected session entirely (drops the connection)."""
        self._confirm_kill(query_only=False)

    def _confirm_kill(self, *, query_only: bool) -> None:
        """Confirm and then terminate the selected session or its query."""
        proc = self._selected_process()
        if proc is None:
            self.notify("No session selected.", severity="warning")
            return

        decision = _kill_decision(self, proc.id, query_only=query_only)
        if decision is None:
            return

        verb = "Kill query on" if query_only else "Kill connection"
        snippet = (proc.info or "").strip()
        if len(snippet) > 60:
            snippet = snippet[:60] + "…"
        detail = f" running: {snippet}" if snippet else ""
        message = _with_warning(f"{verb} session {proc.id} (user {proc.user}){detail}?", decision)

        def on_confirm(confirmed: bool | None) -> None:
            if confirmed:
                self._run_kill(proc.id, query_only=query_only)

        self.app.push_screen(ConfirmDialog(message), callback=on_confirm)

    def _run_kill(self, process_id: int, *, query_only: bool) -> None:
        """Send the KILL from a worker, then refresh."""
        what = "query" if query_only else "connection"
        _kill_in_background(
            self,
            process_id,
            query_only=query_only,
            message=f"Killed {what} for session {process_id}.",
        )

    def action_show_detail(self) -> None:
        """Show the full details (all fields + query) of the selected session."""
        proc = self._selected_process()
        if proc is None:
            self.notify("No session selected.", severity="warning")
            return
        self.app.push_screen(_SessionDetailScreen(proc))

    def action_open_in_workspace(self) -> None:
        """Open the selected session's query in the SQL Workspace."""
        proc = self._selected_process()
        if proc is None:
            self.notify("No session selected.", severity="warning")
            return
        if not (proc.info or "").strip():
            self.notify("No query for this session.", severity="information")
            return

        text = _build_workspace_snippet(proc)
        try:
            workspace = self.app.get_screen("workspace", WorkspaceScreen)
        except Exception:
            self.notify("SQL Workspace unavailable.", severity="error")
            return
        workspace.load_query(text)
        self.app.push_screen("workspace")


@help_topic("administration/connections", fallback="administration/panel")
class ConnectionsView(LiveTableView):
    """Connections section — live connection counts grouped by (user, host)."""

    BINDINGS = [*LiveTableView.LIVE_BINDINGS]

    id_prefix = "conn"
    copy_name = "Connections"
    columns = ("User", "Host", "Connections")
    filter_placeholder = "Filter (user or host) — Enter to keep, Esc to clear"
    noun = "groups"

    def _fetch(self) -> list[object]:
        conn_result = self._conn()
        server_info = getattr(self.app, "server_info", None)
        return list(fetch_connection_stats(conn_result.connection, server_info))

    def _row_key(self, item: object) -> str:
        stat: ConnectionStat = item  # type: ignore[assignment]
        return f"{stat.user}\x00{stat.host}"

    def _row_cells(self, item: object) -> list[Text]:
        from mydba_tui.renderers.table import styled_cell

        stat: ConnectionStat = item  # type: ignore[assignment]
        return [
            styled_cell(stat.user),
            styled_cell(stat.host),
            styled_cell(stat.count),
        ]

    def _matches(self, item: object, needle: str) -> bool:
        stat: ConnectionStat = item  # type: ignore[assignment]
        return needle in stat.user.lower() or needle in stat.host.lower()

    def _update_info(self, shown: int, total: int) -> None:
        """Info line shows group counts plus total connections."""
        if self._error is not None:
            self._show_message(self._error_info_markup())
            return
        visible: list[ConnectionStat] = self._visible_items()  # type: ignore[assignment]
        all_stats: list[ConnectionStat] = self._items  # type: ignore[assignment]
        total_conns = sum(s.count for s in all_stats)
        shown_conns = sum(s.count for s in visible)
        flags = []
        if self.supports_live:
            if self._live:
                flags.append(f"[green]● live[/green] every {_current_interval(self.app)}s")
            else:
                flags.append("[dim]○ live off[/dim]")
        if self._filter:
            flags.append(f"filter: '{self._filter}'")
        suffix = f"  ({', '.join(flags)})" if flags else ""
        self._show_message(
            f"[bold]{shown}[/bold] of {total} groups, "
            f"{shown_conns} of {total_conns} connections{suffix}"
        )


@help_topic("administration/transactions", fallback="administration/panel")
class TransactionsView(LiveTableView):
    """Transactions section — active InnoDB transactions, longest-running first."""

    BINDINGS = [
        *LiveTableView.LIVE_BINDINGS,
        *keymap.bindings("admin.transactions"),
    ]

    id_prefix = "trx"
    columns = (ICON_HEADER, *TRANSACTION_COLUMNS)
    filter_placeholder = "Filter (user, host, db, state, query) — Enter to keep, Esc to clear"
    noun = "transactions"

    _QUERY_TRUNCATE = 80

    def _extra_flags(self) -> list[str]:
        return _legend_flag(_app_of(self))

    def _fetch(self) -> list[object]:
        conn_result = self._conn()
        return list(fetch_transactions(conn_result.connection))

    def _row_key(self, item: object) -> str:
        return str(item.trx_id)  # type: ignore[attr-defined]

    def _row_cells(self, item: object) -> list[Text]:
        from mydba_tui.renderers.table import styled_cell

        trx: TransactionRow = item  # type: ignore[assignment]
        query = trx.query or ""
        if len(query) > self._QUERY_TRUNCATE:
            query = query[: self._QUERY_TRUNCATE] + "…"
        return [
            _icon_cell(_app_of(self), trx.conn_id),
            styled_cell(trx.trx_id),
            styled_cell(trx.conn_id),
            styled_cell(trx.user),
            styled_cell(trx.host),
            styled_cell(trx.db),
            styled_cell(trx.state),
            styled_cell(_format_seconds(trx.age_seconds)),
            styled_cell(trx.rows_locked),
            Text(query),
        ]

    def _matches(self, item: object, needle: str) -> bool:
        trx: TransactionRow = item  # type: ignore[assignment]
        haystack = " ".join(
            str(v)
            for v in (
                trx.trx_id,
                trx.conn_id,
                trx.user,
                trx.host,
                trx.db,
                trx.state,
                trx.query,
            )
        ).lower()
        return needle in haystack

    def _selected_transaction(self) -> TransactionRow | None:
        item = self._selected_item()
        return item  # type: ignore[return-value]

    def copy_prepare(self) -> None:
        """Read the statement history of the transaction's connection (as the modal does)."""
        trx = self._selected_transaction()
        if trx is None:
            return
        read = _copy_read(self, "_cp_history", "administration.statement_history")
        conn_id = trx.conn_id
        if conn_id == 0:
            read.value = []
            return
        read.start(lambda conn: fetch_statement_history(conn, conn_id), key=conn_id)

    def copy_loads(self) -> list[Any]:
        return _read_loads(self, "_cp_history")

    def copy_doc(self) -> CopyDoc | None:
        """The selected transaction: details, its statement, its statement history."""
        trx = self._selected_transaction()
        if trx is None:
            return None
        read = getattr(self, "_cp_history", None)
        history = read.value if read is not None else copy_docs.NOT_READ
        phrase = _session_phrase(self.app, trx.conn_id)
        return copy_docs.transaction_doc(trx, phrase, history)

    # --- Actions ---

    def action_show_detail(self) -> None:
        """Show the full details of the selected transaction."""
        trx = self._selected_transaction()
        if trx is None:
            self.notify("No transaction selected.", severity="warning")
            return
        self.app.push_screen(_TransactionDetailScreen(trx))

    def action_open_in_workspace(self) -> None:
        """Open the selected transaction's query in the SQL Workspace."""
        trx = self._selected_transaction()
        if trx is None:
            self.notify("No transaction selected.", severity="warning")
            return
        if not (trx.query or "").strip():
            self.notify("No query for this transaction.", severity="information")
            return

        text = _build_transaction_snippet(trx)
        try:
            workspace = self.app.get_screen("workspace", WorkspaceScreen)
        except Exception:
            self.notify("SQL Workspace unavailable.", severity="error")
            return
        workspace.load_query(text)
        self.app.push_screen("workspace")

    def action_kill_connection(self) -> None:
        """Kill the connection running the selected transaction (with confirm)."""
        trx = self._selected_transaction()
        if trx is None:
            self.notify("No transaction selected.", severity="warning")
            return
        if trx.conn_id == 0:
            self.notify("No connection id for this transaction.", severity="warning")
            return

        decision = _kill_decision(self, trx.conn_id, query_only=False)
        if decision is None:
            return

        message = _with_warning(
            f"Kill connection {trx.conn_id} (user {trx.user}) holding transaction {trx.trx_id}?",
            decision,
        )

        def on_confirm(confirmed: bool | None) -> None:
            if confirmed:
                self._run_kill(trx.conn_id)

        self.app.push_screen(ConfirmDialog(message), callback=on_confirm)

    def _run_kill(self, conn_id: int) -> None:
        """Send the KILL from a worker, then refresh."""
        _kill_in_background(
            self, conn_id, query_only=False, message=f"Killed connection {conn_id}."
        )


@help_topic("administration/innodb-locks", fallback="administration/panel")
class LocksView(LiveTableView):
    """Locks section — InnoDB row-lock waits (who is blocked by whom)."""

    BINDINGS = [
        *LiveTableView.LIVE_BINDINGS,
        *keymap.bindings("admin.locks"),
    ]

    id_prefix = "locks"
    columns = _with_icon_columns(LOCK_COLUMNS, "Waiting PID", "Blocking PID")
    filter_placeholder = "Filter (user, table, query) — Enter to keep, Esc to clear"
    noun = "lock waits"

    _QUERY_TRUNCATE = 60

    def _extra_flags(self) -> list[str]:
        return _legend_flag(_app_of(self))

    def _fetch(self) -> list[object]:
        conn_result = self._conn()
        return list(fetch_lock_waits(conn_result.connection))

    def _row_key(self, item: object) -> str:
        lw: LockWait = item  # type: ignore[assignment]
        return f"{lw.waiting_pid}\x00{lw.blocking_pid}"

    def _row_cells(self, item: object) -> list[Text]:
        from mydba_tui.renderers.table import styled_cell

        lw: LockWait = item  # type: ignore[assignment]
        table = (
            f"{lw.locked_schema}.{lw.locked_table}" if lw.locked_schema or lw.locked_table else ""
        )
        waiting = self._truncate(lw.waiting_query)
        blocking = self._truncate(lw.blocking_query) or "(idle)"
        return [
            styled_cell(_format_seconds(lw.wait_age_secs)),
            styled_cell(table),
            _icon_cell(_app_of(self), lw.waiting_pid),
            styled_cell(lw.waiting_pid),
            styled_cell(lw.waiting_user),
            styled_cell(lw.waiting_lock_mode),
            Text(waiting),
            _icon_cell(_app_of(self), lw.blocking_pid),
            styled_cell(lw.blocking_pid),
            styled_cell(lw.blocking_user),
            styled_cell(lw.blocking_lock_mode),
            Text(blocking),
        ]

    def _truncate(self, text: str) -> str:
        text = text or ""
        return text if len(text) <= self._QUERY_TRUNCATE else text[: self._QUERY_TRUNCATE] + "…"

    def _matches(self, item: object, needle: str) -> bool:
        lw: LockWait = item  # type: ignore[assignment]
        haystack = " ".join(
            str(v)
            for v in (
                lw.waiting_pid,
                lw.waiting_user,
                lw.waiting_lock_mode,
                lw.waiting_query,
                lw.blocking_pid,
                lw.blocking_user,
                lw.blocking_lock_mode,
                lw.blocking_query,
                lw.locked_schema,
                lw.locked_table,
            )
        ).lower()
        return needle in haystack

    def _selected_lock(self) -> LockWait | None:
        item = self._selected_item()
        return item  # type: ignore[return-value]

    def copy_prepare(self) -> None:
        """Read the blocking session's statement history (as the modal does)."""
        lw = self._selected_lock()
        if lw is None:
            return
        read = _copy_read(self, "_cp_history", "administration.statement_history")
        pid = lw.blocking_pid
        if pid == 0:
            read.value = []
            return
        read.start(lambda conn: fetch_statement_history(conn, pid), key=pid)

    def copy_loads(self) -> list[Any]:
        return _read_loads(self, "_cp_history")

    def copy_doc(self) -> CopyDoc | None:
        """The selected lock wait: both statements, then the blocker's history."""
        lw = self._selected_lock()
        if lw is None:
            return None
        read = getattr(self, "_cp_history", None)
        history = read.value if read is not None else copy_docs.NOT_READ
        return copy_docs.lock_wait_doc(
            lw,
            _session_phrase(self.app, lw.waiting_pid),
            _session_phrase(self.app, lw.blocking_pid),
            history,
        )

    # --- Actions ---

    def action_show_detail(self) -> None:
        """Show the full waiting/blocking detail of the selected lock wait."""
        lw = self._selected_lock()
        if lw is None:
            self.notify("No lock wait selected.", severity="warning")
            return
        self.app.push_screen(_LockDetailScreen(lw))

    def action_kill_blocker(self) -> None:
        """Kill the blocking connection to release the selected lock wait."""
        lw = self._selected_lock()
        if lw is None:
            self.notify("No lock wait selected.", severity="warning")
            return
        if lw.blocking_pid == 0:
            self.notify("No blocking connection id.", severity="warning")
            return

        decision = _kill_decision(self, lw.blocking_pid, query_only=False)
        if decision is None:
            return

        message = _with_warning(
            f"Kill blocking connection {lw.blocking_pid} "
            f"(user {lw.blocking_user}) to release waiting session {lw.waiting_pid}?",
            decision,
        )

        def on_confirm(confirmed: bool | None) -> None:
            if confirmed:
                self._run_kill(lw.blocking_pid)

        self.app.push_screen(ConfirmDialog(message), callback=on_confirm)

    def _run_kill(self, conn_id: int) -> None:
        """Send the KILL from a worker, then refresh."""
        _kill_in_background(
            self, conn_id, query_only=False, message=f"Killed blocking connection {conn_id}."
        )


@help_topic("administration/metadata-locks", fallback="administration/panel")
class MetadataLocksView(LiveTableView):
    """Metadata Locks section — table MDL waits (who is blocked by whom)."""

    BINDINGS = [
        *LiveTableView.LIVE_BINDINGS,
        *keymap.bindings("admin.locks"),
    ]

    id_prefix = "mdl"
    columns = _with_icon_columns(MDL_COLUMNS, "Waiting PID", "Blocking PID")
    filter_placeholder = "Filter (account, object, query) — Enter to keep, Esc to clear"
    noun = "metadata lock waits"

    _QUERY_TRUNCATE = 60

    def _extra_flags(self) -> list[str]:
        return _legend_flag(_app_of(self))

    def _fetch(self) -> list[object]:
        conn_result = self._conn()
        return list(fetch_metadata_lock_waits(conn_result.connection))

    def _row_key(self, item: object) -> str:
        m: MetadataLockWait = item  # type: ignore[assignment]
        return f"{m.waiting_pid}\x00{m.blocking_pid}\x00{m.object_schema}.{m.object_name}"

    def _row_cells(self, item: object) -> list[Text]:
        from mydba_tui.renderers.table import styled_cell

        m: MetadataLockWait = item  # type: ignore[assignment]
        obj = f"{m.object_schema}.{m.object_name}".strip(".")
        query = m.waiting_query or ""
        if len(query) > self._QUERY_TRUNCATE:
            query = query[: self._QUERY_TRUNCATE] + "…"
        return [
            styled_cell(_format_seconds(m.wait_age_secs)),
            styled_cell(obj),
            _icon_cell(_app_of(self), m.waiting_pid),
            styled_cell(m.waiting_pid),
            styled_cell(m.waiting_account),
            styled_cell(m.waiting_lock_type),
            Text(query),
            _icon_cell(_app_of(self), m.blocking_pid),
            styled_cell(m.blocking_pid),
            styled_cell(m.blocking_account),
            styled_cell(m.blocking_lock_type),
        ]

    def _matches(self, item: object, needle: str) -> bool:
        m: MetadataLockWait = item  # type: ignore[assignment]
        haystack = " ".join(
            str(v)
            for v in (
                m.waiting_pid,
                m.waiting_account,
                m.waiting_lock_type,
                m.waiting_query,
                m.blocking_pid,
                m.blocking_account,
                m.blocking_lock_type,
                m.object_schema,
                m.object_name,
            )
        ).lower()
        return needle in haystack

    def _selected_mdl(self) -> MetadataLockWait | None:
        item = self._selected_item()
        return item  # type: ignore[return-value]

    def copy_prepare(self) -> None:
        """Read the blocking session's statement history (as the modal does)."""
        m = self._selected_mdl()
        if m is None:
            return
        read = _copy_read(self, "_cp_history", "administration.statement_history")
        pid = m.blocking_pid
        if pid == 0:
            read.value = []
            return
        read.start(lambda conn: fetch_statement_history(conn, pid), key=pid)

    def copy_loads(self) -> list[Any]:
        return _read_loads(self, "_cp_history")

    def copy_doc(self) -> CopyDoc | None:
        """The selected metadata-lock wait: details, waiting statement, blocker's history."""
        m = self._selected_mdl()
        if m is None:
            return None
        read = getattr(self, "_cp_history", None)
        history = read.value if read is not None else copy_docs.NOT_READ
        return copy_docs.metadata_lock_doc(
            m,
            _session_phrase(self.app, m.waiting_pid),
            _session_phrase(self.app, m.blocking_pid),
            history,
        )

    # --- Actions ---

    def action_show_detail(self) -> None:
        """Show the full detail of the selected metadata-lock wait."""
        m = self._selected_mdl()
        if m is None:
            self.notify("No metadata lock wait selected.", severity="warning")
            return
        self.app.push_screen(_MetadataLockDetailScreen(m))

    def action_kill_blocker(self) -> None:
        """Kill the blocking connection to release the selected MDL wait."""
        m = self._selected_mdl()
        if m is None:
            self.notify("No metadata lock wait selected.", severity="warning")
            return
        if m.blocking_pid == 0:
            self.notify("No blocking connection id.", severity="warning")
            return

        decision = _kill_decision(self, m.blocking_pid, query_only=False)
        if decision is None:
            return

        message = _with_warning(
            f"Kill blocking connection {m.blocking_pid} "
            f"({m.blocking_account}) to release waiting session {m.waiting_pid}?",
            decision,
        )

        def on_confirm(confirmed: bool | None) -> None:
            if confirmed:
                self._run_kill(m.blocking_pid)

        self.app.push_screen(ConfirmDialog(message), callback=on_confirm)

    def _run_kill(self, conn_id: int) -> None:
        """Send the KILL from a worker, then refresh."""
        _kill_in_background(
            self, conn_id, query_only=False, message=f"Killed blocking connection {conn_id}."
        )


@help_topic("administration/users", fallback="administration/panel")
class UsersView(LiveTableView):
    """Users section — accounts grouped by role, with grants on demand."""

    # No live updates for Users — only manual refresh and filter. Overriding
    # BINDINGS drops the inherited L (live) and I (interval) keys so they don't
    # appear in the footer for a tab that never auto-refreshes.
    BINDINGS = keymap.bindings("admin.table")

    id_prefix = "users"
    columns = tuple(USER_COLUMNS)
    filter_placeholder = "Filter (group, user, host) — Enter to keep, Esc to clear"
    noun = "accounts"
    supports_live = False  # accounts change rarely; load once, manual R only

    # Palette for auto-assigning group colours when the SQL leaves group_color
    # empty. Chosen to be readable and to avoid the red/green used elsewhere
    # for errors/success. Cycled per distinct group in first-seen order.
    _GROUP_PALETTE = (
        "cyan",
        "magenta",
        "yellow",
        "dodger_blue1",
        "orange1",
        "spring_green2",
        "hot_pink",
        "gold1",
        "turquoise2",
        "purple",
    )

    def _fetch(self) -> list[object]:
        conn_result = self._conn()
        return list(fetch_users(conn_result.connection))

    def _row_key(self, item: object) -> str:
        acc: UserAccount = item  # type: ignore[assignment]
        return f"{acc.user}\x00{acc.host}"

    def _group_colors(self) -> dict[str, str]:
        """Map each distinct group to a colour.

        Uses the SQL-provided colour when present; otherwise auto-assigns from
        the palette in first-seen (i.e. display) order so colours are stable
        within a refresh and distinct across groups.
        """
        colors: dict[str, str] = {}
        palette_idx = 0
        for it in self._items:
            acc: UserAccount = it  # type: ignore[assignment]
            if acc.group in colors:
                continue
            if acc.group_color.strip():
                colors[acc.group] = acc.group_color.strip()
            else:
                colors[acc.group] = self._GROUP_PALETTE[palette_idx % len(self._GROUP_PALETTE)]
                palette_idx += 1
        return colors

    def _row_cells(self, item: object) -> list[Text]:
        from mydba_tui.renderers.table import styled_cell

        acc: UserAccount = item  # type: ignore[assignment]
        group_color = self._group_colors().get(acc.group, "")
        group_cell = Text(acc.group, style=group_color) if group_color else Text(acc.group)
        locked = "yes" if acc.locked else ""
        expired = "yes" if acc.password_expired else ""
        return [
            group_cell,
            styled_cell(acc.user),
            styled_cell(acc.host),
            Text(locked, style="red" if acc.locked else "dim"),
            Text(expired, style="yellow" if acc.password_expired else "dim"),
            styled_cell(acc.password_last_changed),
            styled_cell(acc.plugin),
        ]

    def _matches(self, item: object, needle: str) -> bool:
        acc: UserAccount = item  # type: ignore[assignment]
        haystack = " ".join(str(v) for v in (acc.group, acc.user, acc.host, acc.plugin)).lower()
        return needle in haystack

    def _selected_account(self) -> UserAccount | None:
        item = self._selected_item()
        return item  # type: ignore[return-value]

    def copy_prepare(self) -> None:
        """Read the account's grants (as the modal does)."""
        from mydba_tui.services.users import fetch_user_grants

        acc = self._selected_account()
        if acc is None:
            return
        read = _copy_read(self, "_cp_grants", "administration.user_grants")
        user, host = acc.user, acc.host
        read.start(lambda conn: fetch_user_grants(conn, user, host), key=(user, host))

    def copy_loads(self) -> list[Any]:
        return _read_loads(self, "_cp_grants")

    def copy_doc(self) -> CopyDoc | None:
        """The selected account: summary as comments, then its grants."""
        acc = self._selected_account()
        if acc is None:
            return None
        read = getattr(self, "_cp_grants", None)
        return copy_docs.user_doc(acc, read.value if read is not None else copy_docs.NOT_READ)

    def action_show_detail(self) -> None:
        """Show account summary plus its grants (fetched on demand)."""
        acc = self._selected_account()
        if acc is None:
            self.notify("No account selected.", severity="warning")
            return
        self.app.push_screen(_UserDetailScreen(acc))


class _ChartStatic(Static):
    """A ``Static`` that tells its view when it gets a size.

    The chart is drawn from stored arguments at the width of this widget. The widget has
    no width while its tab is not shown, and gets its real one when the tab is shown, a
    terminal resize happens or the layout settles; each of those sends a ``Resize`` here.
    """

    def __init__(self, on_size: Callable[[], None], **kwargs: Any) -> None:
        super().__init__("", **kwargs)
        self._rp_on_size = on_size

    def on_resize(self, event: events.Resize) -> None:
        """Ask the view to draw the chart again at the new size."""
        self._rp_on_size()


_GENERAL_TAB = "repl-tab-general"
"""Id of the General pane of the Replication sub-tabs."""

_CHANNEL_TAB_PREFIX = "repl-ch-"
"""Channel panes are ``repl-ch-<palette index>``: the index is unique and stable while the
view is open, and a valid id (the channel name is not)."""

_TAB_LABEL_MAX = 24
"""Characters of a channel name in its tab label (the pane shows it whole)."""


def _channel_tab_label(name: str, style: str) -> Content:
    """The tab label ``channel: <name>`` (``channel: default`` for the unnamed channel).

    A name over ``_TAB_LABEL_MAX`` characters is cut with an ellipsis. The label is drawn in
    the colour of the channel (a theme variable, which resolves in a tab title); the name
    is not read as markup.
    """
    shown = name or "default"
    if len(shown) > _TAB_LABEL_MAX:
        shown = shown[: _TAB_LABEL_MAX - 1] + "…"
    return Content.styled(f"channel: {shown}", style)


class _ReplicationScroll(VerticalScroll):
    """A scrolling pane of the Replication sub-tabs, with the focus frame of the other tabs.

    Focusable, so the arrow, Page Up, Page Down, Home and End keys scroll it (a plain
    container with ``overflow-y: auto`` scrolls with the mouse only).
    """

    DEFAULT_CSS = """
    _ReplicationScroll {
        height: 1fr;
        border: round $panel;
    }

    _ReplicationScroll:focus {
        /* Highlight the pane while it holds focus so it's obvious the tab's
           keys (R/L) are active and arrows scroll the body rather than the
           tab bar. */
        border: round $border;
        background: $boost;
    }
    """

    def on_mount(self) -> None:
        """Set the frame title."""
        self.border_title = "Replication"

    def on_focus(self) -> None:
        """Reflect focus in the pane title."""
        self.border_title = "Replication  (focused)"

    def on_blur(self) -> None:
        """Reflect loss of focus in the pane title."""
        self.border_title = "Replication"


@help_topic("administration/replication", fallback="administration/panel")
class _GeneralScroll(_ReplicationScroll):
    """The General pane: graph, legend, findings, summary, clients, binary logs, GTID."""


@help_topic("administration/replication-channel", fallback="administration/replication")
class _ChannelScroll(_ReplicationScroll):
    """The pane of one channel: its graph and the blocks of the channel."""


@help_topic("administration/replication", fallback="administration/panel")
class ReplicationView(CopyMixin, Vertical):
    """Replication section: a read-only cockpit for every replication channel.

    Role- and vendor-aware: a health banner and the live status line stay on top; under
    them sub-tabs: General (a lag graph with one line per channel, findings, a summary,
    the clients that read the binary log, GTID state and Galera/PXC cluster state) and one
    tab per channel (its graph and its blocks). The pages are built by
    ``ui/replication_page.py``. Loads once on opening and then on ``R`` or while live
    updates are on (``L``).
    """

    BINDINGS = keymap.bindings("admin.pane", "copy")

    # The panes scroll, not the view; the keys above are the view's, so they work from
    # any pane (the bindings bubble up from the focused pane).

    DEFAULT_CSS = """
    ReplicationView {
        height: 1fr;
    }

    ReplicationView #repl-banner {
        height: auto;
        padding: 1 2 0 2;
        text-style: bold;
    }

    ReplicationView #repl-status {
        height: auto;
        padding: 0 2 1 2;
        color: $text-muted;
        text-align: right;
    }

    ReplicationView #repl-tabs {
        height: 1fr;
    }

    ReplicationView ContentSwitcher {
        height: 1fr;
    }

    ReplicationView TabPane {
        height: 1fr;
        padding: 0;
    }

    ReplicationView .repl-chart {
        height: auto;
        margin: 0 2 0 2;
    }

    ReplicationView #repl-legend {
        height: auto;
        margin: 0 2 0 2;
    }


    ReplicationView .repl-text {
        height: auto;
        padding: 1 2 1 2;
    }

    ReplicationView .repl-gap {
        height: auto;
        margin: 0 2 0 2;
    }
    """

    def __init__(self) -> None:
        """Initialize replication view state."""
        super().__init__()
        # Live updates start OFF. Each full fetch runs several queries on the
        # single (UI-thread-only) connection, so the tab loads once on open;
        # the user turns on live updates with L (or refreshes on demand with R).
        self._live: bool = False
        self._refresh_timer: Timer | None = None
        self._loaded_once: bool = False
        self._last_info: ReplicationInfo | None = None
        self._interval: int = 5
        self._fetching: bool = False
        # Loads run on a worker thread over the Monitoring connection.
        self._loading: bool = False
        self._load_conn: Any = None
        self._load_role: Any = None
        # What the server lacks, kept for one connection set (reset when it changes).
        self._rp_features = ReplicationFeatures()
        self._rp_server_info: object = None
        # One sample per load (time and the lag of every channel), at most HISTORY_CAP.
        self._rp_lag_history: list[replication_graph.Sample] = []
        # Channel name to palette index, by first appearance (a colour stays with its channel).
        self._rp_palette: dict[str, int] = {}
        # Connection id to (monotonic time, bytes sent) of the last load, for the rate.
        self._rp_client_bytes: dict[int, tuple[float, int]] = {}
        # The charts are drawn from the stored history, at the width of each chart widget,
        # so they are full size from the first draw (never drawn while a widget has none).
        self._rp_chart_args: list[replication_graph.Sample] | None = None
        self._rp_chart_version: int = 0
        self._rp_chart_drawn: tuple[int, int, int] | None = None
        self._rp_channel_drawn: dict[int, tuple[int, int, int]] = {}
        # The channels that have a tab (names, in the order of the last load) and the
        # (name, colour) each channel pane shows in its label, by pane id.
        self._rp_wanted_tabs: list[str] = []
        self._rp_tab_labels: dict[str, tuple[str, str]] = {}

    def compose(self) -> ComposeResult:
        """Build the cockpit layout: banner, status line and the sub-tabs."""
        yield Static("", id="repl-banner")
        yield Static("", id="repl-status")
        with TabbedContent(id="repl-tabs", initial=_GENERAL_TAB):
            with TabPane("General", id=_GENERAL_TAB):
                with _GeneralScroll(id="repl-general"):
                    yield _ChartStatic(self._draw_chart, id="repl-lag", classes="repl-chart")
                    yield Static("", id="repl-legend")
                    yield Static("", id="repl-body", classes="repl-text")

    def copy_loads(self) -> list[Any]:
        return [_FlagLoad(self)]

    def copy_doc(self) -> CopyDoc | None:
        """The whole report as plain text: the verdict, General, then every channel.

        The graphs are drawings and are not in the text.
        """
        if self._last_info is not None:
            text = replication_copy_text(
                self._last_info,
                trends=replication_graph.trends(self._rp_lag_history),
                fmt=_result_format(self),
            )
            return CopyDoc(text, "info", "Replication")
        text = _pane_text(self, "repl-banner", "repl-body")
        if not text:
            return None
        return CopyDoc(info_document("Replication", text), "info", "Replication")

    def on_mount(self) -> None:
        """Set up the (initially stopped) refresh timer.

        The first fetch happens on tab activation, not on mount — the tab is
        not the default one, so querying on mount would run ~13 queries for a
        tab the user may never open. Auto-refresh is off until the user enables
        it with L; the timer only fetches while live AND this tab is active.
        """
        self._loaded_once = False
        self._interval = _current_interval(self.app)
        self.query_one("#repl-lag", Static).display = False
        self.query_one("#repl-legend", Static).display = False
        self._render_status_line()
        self._start_timer()

    def on_resize(self, event: events.Resize) -> None:
        """Draw the graphs again for the new size (no load)."""
        self._draw_all_charts()

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        """A sub-tab was shown: keep the scroll keys working for the user who is in a pane.

        The event stops here (the Administration tabs only care about their own). Focus on
        the sub-tab bar stays there, so the arrow keys go on switching tabs, as in the other
        tabs of this screen. When the focus was in the pane that is now hidden, it moves to
        the new pane, so the scroll keys work at once.
        """
        event.stop()
        focused = self.screen.focused
        if isinstance(focused, _ReplicationScroll) and self in focused.ancestors:
            self.call_after_refresh(self._focus_pane, event.pane)

    def _focus_pane(self, pane: TabPane) -> None:
        """Move focus to the scrolling pane inside ``pane``."""
        for scroll in pane.query(_ReplicationScroll):
            scroll.focus()
            return

    def _start_timer(self) -> None:
        """(Re)start the auto-refresh timer at the current interval."""
        self._interval = _current_interval(self.app)
        if self._refresh_timer is not None:
            self._refresh_timer.stop()
        self._refresh_timer = self.set_interval(self._interval, self._on_refresh_tick)

    def refresh_data(self) -> None:
        """Public hook called when the tab is shown.

        Re-entering the tab is instant: if data is already loaded, re-render it
        from cache. Only the first activation triggers a (deferred) fetch.
        """
        if self._loaded_once and self._last_info is not None:
            self._render_view(self._last_info)
            return
        self.action_refresh()

    def _on_refresh_tick(self) -> None:
        """Timer callback — fetch only when live and this tab is active."""
        if not self._live or not _view_is_active_tab(self):
            return
        if not _can_poll(self):  # hidden screen, lost connection, or busy
            return
        self.action_refresh()

    def _stop_live(self) -> None:
        """Turn live updates off (used on connection loss)."""
        self._live = False
        self._render_status_line()

    def action_toggle_live(self) -> None:
        """Turn live auto-refresh on or off."""
        self._live = not self._live
        if self._live:
            self.notify(f"Live updates on — refreshing every {self._interval}s.")
            log_live("replication", "on")
            # Fetch immediately so the graph starts moving without waiting a tick.
            self.action_refresh()
        else:
            self.notify("Live updates off.")
            log_live("replication", "off")
        self._render_status_line()

    def action_cycle_interval(self) -> None:
        """Cycle the auto-refresh interval through the fixed choices."""
        new_interval = _cycle_interval(self.app)
        self._start_timer()
        self._render_status_line()
        self._draw_all_charts()  # the window is width x interval: draw again for the new one
        self.notify(f"Auto-refresh interval: {new_interval}s.")
        log_interval("replication", new_interval)

    def action_refresh(self) -> None:
        """Reload replication state.

        The fetch runs on a worker thread over the Monitoring connection (the UI
        connection when there is none). The very first load
        shows a loading banner. A re-entrancy guard prevents timer ticks from
        stacking fetches on top of one another.
        """
        from mydba_tui.connection import ConnectionResult

        conn_result = getattr(self.app, "db_connection", None)
        if conn_result is None or not isinstance(conn_result, ConnectionResult):
            self.query_one("#repl-banner", Static).update(
                "[yellow]Not connected to a database.[/yellow]"
            )
            return

        # Don't stack fetches: if one is already scheduled/running, skip.
        if self._fetching:
            return
        self._fetching = True

        if not self._loaded_once:
            self.query_one("#repl-banner", Static).update(
                "[cyan]⟳ Loading replication status…[/cyan]"
            )
            # Defer one tick so the loading banner paints before the fetch runs.
            self.set_timer(0.05, self._do_fetch)
        else:
            self.call_after_refresh(self._do_fetch)

    def _forget_connection_state(self) -> None:
        """Drop what belongs to one connection: history, rates, colours and what it lacks.

        A stale line is worse than a short one, so a reconnect or a new server starts the
        graph again.
        """
        self._rp_features = ReplicationFeatures()
        self._rp_lag_history = []
        self._rp_palette = {}
        self._rp_client_bytes = {}
        self._rp_chart_args = None
        self._rp_chart_drawn = None
        self._rp_channel_drawn = {}

    def _do_fetch(self) -> None:
        """Start the load (worker thread, Monitoring connection) and render when done."""
        server_info = getattr(self.app, "server_info", None)
        if server_info is not self._rp_server_info:
            self._rp_server_info = server_info
            self._forget_connection_state()
        features = self._rp_features
        started = _start_load(
            self,
            lambda: fetch_replication(self._load_conn.connection, server_info, features=features),
            self._on_fetched,
            self._on_fetch_failed,
            source="administration.replication",
        )
        if not started:
            self._fetching = False

    def _on_fetch_failed(self, exc: BaseException) -> None:
        """A load failed (UI thread)."""
        err = report_view_error(self, exc, "administration.replication", role=self._load_role)
        self.query_one("#repl-banner", Static).update(
            error_markup(err, reconnect=reconnect_hint(self.screen))
        )
        if err.category is ErrorCategory.CONNECTION_LOST:
            self._forget_connection_state()
        if err.category in (ErrorCategory.ACCESS_DENIED, ErrorCategory.UNAVAILABLE):
            self.query_one("#repl-body", Static).update("")
            self.query_one("#repl-lag", Static).display = False
            self.query_one("#repl-legend", Static).display = False
            self._rp_wanted_tabs = []  # no data: the channel tabs go
            self.call_later(self._sync_tabs)
        self._fetching = False

    def _on_fetched(self, info: ReplicationInfo) -> None:
        """A load finished (UI thread)."""
        self._loaded_once = True
        self._last_info = info
        now = time.monotonic()
        self._rp_client_bytes = apply_rates(info.clients, self._rp_client_bytes, now)
        self._update_lag_history(info, now)
        self._render_view(info)
        self._fetching = False

    def _update_lag_history(self, info: ReplicationInfo, now: float | None = None) -> None:
        """Append a sample (the lag of every channel, ``None`` for NULL), capped."""
        if not info.channels:
            return
        lags = {c.channel: c.seconds_behind for c in info.channels}
        stamp = time.monotonic() if now is None else now
        self._rp_lag_history.append(replication_graph.Sample(stamp, lags))
        cap = replication_graph.HISTORY_CAP
        if len(self._rp_lag_history) > cap:
            self._rp_lag_history = self._rp_lag_history[-cap:]

    def _styles(self, info: ReplicationInfo) -> dict[str, str]:
        """One colour per channel: its line, its legend entry, its tab label, its name in the
        summary and the titles of its section, so a channel is easy to find again."""
        return replication_graph.channel_styles(
            [c.channel for c in info.channels], self._rp_lag_history, self._rp_palette
        )

    def _render_view(self, info: ReplicationInfo) -> None:
        """Render banner, status line, the General tab and (in the background) the channel tabs."""
        verdict = compute_verdict(info)
        self.query_one("#repl-banner", Static).update(banner_markup(verdict))

        # Refresh status line: tells the reader how often the graph updates, or
        # that auto-refresh is paused. Its own dim, right-aligned line so it is
        # always visible above the sub-tabs regardless of banner width.
        self._render_status_line()

        # One colour per channel, assigned before the legend and the pages use it.
        styles = self._styles(info)

        # Lag graph: one line per channel, shown while a channel has a value in the
        # history (a flat 0 reads as "healthy and working"); hidden on other servers.
        history = self._rp_lag_history
        items = replication_graph.legend_items(history, self._rp_palette)
        chart = self.query_one("#repl-lag", Static)
        legend = self.query_one("#repl-legend", Static)
        self._rp_chart_args = list(history) if history else None
        self._rp_chart_version += 1
        if items:
            chart.display = True
            legend.display = True
            legend.update(legend_markup(items))
            self._draw_chart()
        else:
            chart.display = False
            legend.display = False

        body = replication_page.render_general(
            info,
            trends=replication_graph.trends(history),
            styles=styles,
            fmt=_result_format(self),
            width=self.size.width,
        )
        self.query_one("#repl-body", Static).update(body)
        self._rp_wanted_tabs = [c.channel for c in info.channels]
        self.call_later(self._sync_tabs)

    async def _sync_tabs(self) -> None:
        """Make the channel tabs follow the channels of the last load, in place.

        A new channel gets a tab (added after the previous channel's), a gone channel loses
        its tab, and the others are updated where they are. The active tab and the scroll
        position of every pane are not touched; when the active tab is removed, General is
        shown. ``add_pane`` and ``remove_pane`` complete asynchronously, so they are awaited
        here; the view's message queue runs these calls one after the other, so two loads in
        a row never overlap.
        """
        try:
            tabs = self.query_one("#repl-tabs", TabbedContent)
        except NoMatches:
            return
        info = self._last_info
        palette = self._rp_palette
        order = [n for n in self._rp_wanted_tabs if n in palette] if info is not None else []
        wanted = {f"{_CHANNEL_TAB_PREFIX}{palette[n]}": n for n in order}
        existing = [
            p.id for p in tabs.query(TabPane) if p.id and p.id.startswith(_CHANNEL_TAB_PREFIX)
        ]

        gone = [pid for pid in existing if pid not in wanted]
        try:
            if gone and tabs.active in gone:
                tabs.active = _GENERAL_TAB
            for pid in gone:
                await tabs.remove_pane(pid)
                self._rp_tab_labels.pop(pid, None)
                self._rp_channel_drawn.pop(int(pid[len(_CHANNEL_TAB_PREFIX) :]), None)
            if info is None:
                return

            styles = self._styles(info)
            previous = _GENERAL_TAB
            for name in order:
                index = palette[name]
                pid = f"{_CHANNEL_TAB_PREFIX}{index}"
                label_key = (name, styles[name])
                if pid not in existing:
                    pane = self._channel_pane(pid, index, name, styles[name])
                    await tabs.add_pane(pane, after=previous)
                    self._rp_tab_labels[pid] = label_key
                elif self._rp_tab_labels.get(pid) != label_key:
                    tabs.get_tab(pid).label = _channel_tab_label(name, styles[name])
                    self._rp_tab_labels[pid] = label_key
                self._update_channel_pane(tabs, index, name, info, styles)
                previous = pid
        except (NoMatches, Tabs.TabError):
            # The view or its tabs went away while this ran (the screen was closed).
            return

    def _channel_pane(self, pid: str, index: int, name: str, style: str) -> TabPane:
        """A new channel pane: its graph, a note for a channel with no lag value, its blocks."""
        scroll = _ChannelScroll(
            _ChartStatic(
                functools.partial(self._draw_channel_chart, index),
                id=f"repl-chart-{index}",
                classes="repl-chart",
            ),
            Static("", id=f"repl-cnote-{index}", classes="repl-gap"),
            Static("", id=f"repl-cbody-{index}", classes="repl-text"),
            id=f"repl-sc-{index}",
        )
        return TabPane(_channel_tab_label(name, style), scroll, id=pid)

    def _update_channel_pane(
        self,
        tabs: TabbedContent,
        index: int,
        name: str,
        info: ReplicationInfo,
        styles: dict[str, str],
    ) -> None:
        """Fill a channel pane in place: the graph (drawn at full width), the blocks."""
        history = self._rp_lag_history
        has_value = replication_graph.has_lag_value(history, name)
        chart = tabs.query_one(f"#repl-chart-{index}", Static)
        note = tabs.query_one(f"#repl-cnote-{index}", Static)
        chart.display = has_value
        note.display = not has_value
        note.update("[dim]No lag value in the window.[/dim]")
        body = replication_page.render_channel(
            info,
            name,
            trends=replication_graph.trends(history),
            styles=styles,
            fmt=_result_format(self),
        )
        tabs.query_one(f"#repl-cbody-{index}", Static).update(body)
        if has_value:
            self._draw_channel_chart(index)

    def _draw_all_charts(self) -> None:
        """Draw the General graph and every channel graph again at their widths."""
        self._draw_chart()
        for index in list(self._rp_tab_indexes()):
            self._draw_channel_chart(index)

    def _rp_tab_indexes(self) -> list[int]:
        """The palette indexes of the channel panes that exist."""
        try:
            tabs = self.query_one("#repl-tabs", TabbedContent)
        except NoMatches:
            return []
        return [
            int(p.id[len(_CHANNEL_TAB_PREFIX) :])
            for p in tabs.query(TabPane)
            if p.id and p.id.startswith(_CHANNEL_TAB_PREFIX)
        ]

    def _draw_chart(self) -> None:
        """Draw the stored General graph at the width of the chart widget.

        Nothing is drawn while the widget has no width (its tab is not shown, or it is not
        laid out yet): the arguments stay and the next ``Resize`` draws them. Only the
        width decides: the height is the chart's own, so it is 0 only before the first draw.
        """
        history = self._rp_chart_args
        if history is None:
            return
        chart = self.query_one("#repl-lag", Static)
        width = chart.size.width
        if width == 0:
            log_graph_draw(chart.id, 0, chart.size.height, len(history))
            return
        key = (width, self._rp_chart_version, self._interval)
        if key == self._rp_chart_drawn:
            return
        started = time.perf_counter()
        result = replication_graph.lag_chart(history, self._rp_palette, width, self._interval)
        chart.update(result.markup)
        self._rp_chart_drawn = key
        log_graph_draw(chart.id, width, chart.size.height, len(history), started)

    def _draw_channel_chart(self, index: int) -> None:
        """Draw the stored graph of one channel at the width of its chart widget (as above)."""
        history = self._rp_chart_args
        if history is None:
            return
        name = next((n for n, i in self._rp_palette.items() if i == index), None)
        if name is None:
            return
        try:
            chart = self.query_one(f"#repl-chart-{index}", Static)
        except NoMatches:
            return
        width = chart.size.width
        if width == 0:
            log_graph_draw(chart.id, 0, chart.size.height, len(history))
            return
        key = (width, self._rp_chart_version, self._interval)
        if key == self._rp_channel_drawn.get(index):
            return
        started = time.perf_counter()
        result = replication_graph.channel_chart(
            history, name, self._rp_palette, width, self._interval
        )
        chart.update(result.markup)
        self._rp_channel_drawn[index] = key
        log_graph_draw(chart.id, width, chart.size.height, len(history), started)

    def _status_markup(self) -> str:
        """Refresh-status text: live cadence, or a hint to enable it."""
        if self._live:
            return f"[green]● live[/green] · every {self._interval}s  ·  L to stop · R to refresh"
        return "[dim]○ live off[/dim]  ·  L to start live updates · R to refresh once"

    def _render_status_line(self) -> None:
        """Update the refresh-status line (interval or paused)."""
        self.query_one("#repl-status", Static).update(self._status_markup())


@help_topic("administration/innodb-status", fallback="administration/panel")
class InnoDbStatusView(CopyMixin, VerticalScroll):
    """InnoDB Status section — a concise, read-only operational summary.

    Shows history list length (with a trend graph), an active-transaction
    summary, and the latest detected deadlock, without the full
    ``SHOW ENGINE INNODB STATUS`` output. Loads once, re-renders from cache when
    the tab is re-entered, and offers opt-in live updates like Replication.
    """

    BINDINGS = keymap.bindings("admin.pane", "admin.innodb", "copy")

    # Focusable so its bindings surface in the Footer (the body is Static-only).
    can_focus = True

    DEFAULT_CSS = """
    InnoDbStatusView {
        height: 1fr;
        overflow-y: auto;
        border: round $panel;
    }

    InnoDbStatusView:focus {
        border: round $border;
        background: $boost;
    }

    InnoDbStatusView #ist-banner {
        height: auto;
        padding: 1 2 0 2;
        text-style: bold;
    }

    InnoDbStatusView #ist-status {
        height: auto;
        padding: 0 2 1 2;
        color: $text-muted;
        text-align: right;
    }

    InnoDbStatusView #ist-chart {
        height: auto;
        margin: 0 2 1 2;
    }

    InnoDbStatusView #ist-body {
        height: auto;
        padding: 0 2 1 2;
    }
    """

    _HLL_WINDOW_SECONDS = 30 * 60

    _LEVEL_COLOR = {
        "healthy": "green",
        "warn": "yellow",
        "error": "red",
        "info": "cyan",
        "ok": "green",
    }

    def __init__(self) -> None:
        """Initialize InnoDB status view state."""
        super().__init__()
        # Live updates start OFF; the tab loads once on first activation.
        self._live: bool = False
        self._refresh_timer: Timer | None = None
        self._hll_samples: list[int] = []
        self._loaded_once: bool = False
        self._last_status: InnoDbStatus | None = None
        self._interval: int = 5
        self._fetching: bool = False
        # Loads run on a worker thread over the Monitoring connection.
        self._loading: bool = False
        self._load_conn: Any = None
        self._load_role: Any = None
        # The chart is drawn from stored arguments at the width of the chart widget (never
        # while it has none), so it is full size when the tab is shown again.
        self._ist_chart_args: tuple[list[int], int] | None = None
        self._ist_chart_version: int = 0
        self._ist_chart_drawn: tuple[int, int] | None = None

    def compose(self) -> ComposeResult:
        """Build the view layout."""
        yield Static("", id="ist-banner")
        yield Static("", id="ist-status")
        yield _ChartStatic(self._draw_hll_chart, id="ist-chart")
        yield Static("", id="ist-body")

    def copy_loads(self) -> list[Any]:
        return [_FlagLoad(self)]

    def copy_doc(self) -> CopyDoc | None:
        """The verdict and the summary as plain text (the chart is a drawing)."""
        text = _pane_text(self, "ist-banner", "ist-body")
        if not text:
            return None
        return CopyDoc(info_document("InnoDB Status", text), "info", "InnoDB Status")

    def on_mount(self) -> None:
        """Set up the (stopped) timer and title; the first fetch is on activation."""
        self._loaded_once = False
        self._interval = _current_interval(self.app)
        self.border_title = "InnoDB Status"
        self.query_one("#ist-chart", Static).display = False
        self._render_status_line()
        self._start_timer()

    def _start_timer(self) -> None:
        """(Re)start the live-update timer at the current interval."""
        self._interval = _current_interval(self.app)
        if self._refresh_timer is not None:
            self._refresh_timer.stop()
        self._refresh_timer = self.set_interval(self._interval, self._on_refresh_tick)

    def refresh_data(self) -> None:
        """Called when the tab is shown.

        Re-entering is instant: cached data is re-rendered without querying.
        Only the first activation triggers a (deferred) fetch.
        """
        if self._loaded_once and self._last_status is not None:
            self._render_view(self._last_status)
            return
        self.action_refresh()

    def on_focus(self) -> None:
        """Reflect focus in the pane title."""
        self.border_title = "InnoDB Status  (focused)"

    def on_blur(self) -> None:
        """Reflect loss of focus in the pane title."""
        self.border_title = "InnoDB Status"

    def _on_refresh_tick(self) -> None:
        """Timer callback — fetch only while live AND this tab is active."""
        if not self._live or not _view_is_active_tab(self):
            return
        if not _can_poll(self):  # hidden screen, lost connection, or busy
            return
        self.action_refresh()

    def _stop_live(self) -> None:
        """Turn live updates off (used on connection loss)."""
        self._live = False
        self._render_status_line()

    def action_toggle_live(self) -> None:
        """Turn live updates on or off."""
        self._live = not self._live
        if self._live:
            self.notify(f"Live updates on — refreshing every {self._interval}s.")
            log_live("innodb_status", "on")
            self.action_refresh()
        else:
            self.notify("Live updates off.")
            log_live("innodb_status", "off")
        self._render_status_line()

    def action_cycle_interval(self) -> None:
        """Cycle the shared refresh interval through the fixed choices."""
        new_interval = _cycle_interval(self.app)
        self._start_timer()
        self._render_status_line()
        self.notify(f"Auto-refresh interval: {new_interval}s.")
        log_interval("innodb_status", new_interval)

    def action_refresh(self) -> None:
        """Reload the status (worker thread over the Monitoring connection).

        The first load paints a loading banner. A re-entrancy guard stops timer
        ticks from stacking fetches.
        """
        from mydba_tui.connection import ConnectionResult

        conn_result = getattr(self.app, "db_connection", None)
        if conn_result is None or not isinstance(conn_result, ConnectionResult):
            self.query_one("#ist-banner", Static).update(
                "[yellow]Not connected to a database.[/yellow]"
            )
            return
        if self._fetching:
            return
        self._fetching = True

        if not self._loaded_once:
            self.query_one("#ist-banner", Static).update("[cyan]⟳ Loading InnoDB status…[/cyan]")
            self.set_timer(0.05, self._do_fetch)
        else:
            self.call_after_refresh(self._do_fetch)

    def _do_fetch(self) -> None:
        """Start the load (worker thread, Monitoring connection) and render when done."""
        started = _start_load(
            self,
            lambda: fetch_innodb_status(self._load_conn.connection),
            self._on_fetched,
            self._on_fetch_failed,
            source="administration.innodb_status",
        )
        if not started:
            self._fetching = False

    def _on_fetch_failed(self, exc: BaseException) -> None:
        """A load failed (UI thread; only a lost connection reaches here)."""
        err = report_view_error(self, exc, "administration.innodb_status", role=self._load_role)
        self.query_one("#ist-banner", Static).update(
            error_markup(err, reconnect=reconnect_hint(self.screen))
        )
        self._fetching = False

    def _on_fetched(self, status: InnoDbStatus) -> None:
        """A load finished (UI thread)."""
        self._loaded_once = True
        self._last_status = status
        self._add_hll_sample(status)
        self._render_view(status)
        self._fetching = False

    @property
    def _hll_window(self) -> int:
        """Max samples to keep = window duration / refresh interval."""
        return max(self._HLL_WINDOW_SECONDS // max(self._interval, 1), 2)

    def _add_hll_sample(self, status: InnoDbStatus) -> None:
        """Append the current history list length to the rolling window."""
        length = status.history_list.length
        if length is None:
            return
        self._hll_samples.append(length)
        cap = self._hll_window
        if len(self._hll_samples) > cap:
            self._hll_samples = self._hll_samples[-cap:]

    # --- Rendering ---

    def _status_markup(self) -> str:
        """Refresh-status text: live cadence or a hint, plus the last refresh time."""
        if self._live:
            text = f"[green]● live[/green] · every {self._interval}s  ·  L to stop · R to refresh"
        else:
            text = "[dim]○ live off[/dim]  ·  L to start live updates · R to refresh once"
        if self._last_status is not None and self._last_status.fetched_at:
            import time as _time

            stamp = _time.strftime("%H:%M:%S", _time.localtime(self._last_status.fetched_at))
            text += f"  ·  [dim]updated {stamp}[/dim]"
        return text

    def _render_status_line(self) -> None:
        """Update the refresh-status line."""
        self.query_one("#ist-status", Static).update(self._status_markup())

    def _render_view(self, status: InnoDbStatus) -> None:
        """Render banner, status line, trend graph, and body."""
        verdict = compute_innodb_verdict(status)
        color = self._LEVEL_COLOR.get(verdict.level, "white")
        self.query_one("#ist-banner", Static).update(
            f"[{color}]● {rich_escape(verdict.text)}[/{color}]"
        )
        self._render_status_line()

        chart = self.query_one("#ist-chart", Static)
        if self._hll_samples:
            chart.display = True
            self._ist_chart_args = (list(self._hll_samples), self._interval)
            self._ist_chart_version += 1
            self._draw_hll_chart()
        else:
            chart.display = False
            self._ist_chart_args = None
        self.query_one("#ist-body", Static).update(self._build_body(status))

    def on_resize(self, event: events.Resize) -> None:
        """Draw the chart again for the new size (no load)."""
        self._draw_hll_chart()

    def _draw_hll_chart(self) -> None:
        """Draw the stored chart at the width of the chart widget.

        Nothing is drawn while the widget has no width (its tab is not shown, or it is not
        laid out yet): the arguments stay and the next ``Resize`` draws them. Drawing at a
        guessed minimum width is what made the chart show small and grow later.
        """
        if self._ist_chart_args is None:
            return
        samples, interval = self._ist_chart_args
        chart = self.query_one("#ist-chart", Static)
        width = chart.size.width
        if width == 0:
            log_graph_draw(chart.id, 0, chart.size.height, len(samples))
            return
        key = (width, self._ist_chart_version)
        if key == self._ist_chart_drawn:
            return
        started = time.perf_counter()
        chart.update(_render_hll_chart(samples, width, 6, interval, self._HLL_WINDOW_SECONDS))
        self._ist_chart_drawn = key
        log_graph_draw(chart.id, width, chart.size.height, len(samples), started)

    def _colored(self, text: str, level: str) -> str:
        """Wrap already-escaped text in the color for a level."""
        c = self._LEVEL_COLOR.get(level, "white")
        return f"[{c}]{text}[/{c}]"

    @staticmethod
    def _unavailable(reason: str) -> str:
        """Markup for an unavailable value with its reason."""
        suffix = f": {rich_escape(reason)}" if reason else ""
        return f"[dim]unavailable{suffix}[/dim]"

    def _build_body(self, status: InnoDbStatus) -> str:
        """Build the three sections as Rich markup."""
        parts: list[str] = []

        # History list length
        parts.append("[bold cyan]History List Length[/bold cyan]")
        hll = status.history_list
        if hll.length is None:
            rows = [("Value", self._unavailable(hll.error))]
        else:
            level = threshold_level(hll.length, HLL_WARN, HLL_ERROR)
            rows = [
                ("Value", f"{self._colored(f'{hll.length:,}', level)} [dim]({hll.source})[/dim]"),
                ("Thresholds", f"[dim]warn {HLL_WARN:,} · error {HLL_ERROR:,}[/dim]"),
            ]
        parts.extend(_kv_block(rows))
        parts.append("")

        # Active transactions
        parts.append("[bold cyan]Active Transactions[/bold cyan]")
        trx = status.transactions
        if not trx.available:
            rows = [("Active", self._unavailable(trx.error))]
        elif trx.total == 0:
            rows = [("Active", "0 [dim](none open)[/dim]")]
        else:
            age_level = threshold_level(
                trx.oldest_age_seconds, TRX_AGE_WARN_SECONDS, TRX_AGE_ERROR_SECONDS
            )
            lock_level = "warn" if trx.lock_wait > 0 else "ok"
            rows = [
                ("Active", str(trx.total)),
                ("Lock wait", self._colored(str(trx.lock_wait), lock_level)),
                (
                    "Oldest",
                    f"{self._colored(_format_seconds(trx.oldest_age_seconds), age_level)} "
                    f"[dim](connection {trx.oldest_conn_id})[/dim]",
                ),
                ("Details", "[dim]see the Transactions tab for the full list[/dim]"),
            ]
        parts.extend(_kv_block(rows))
        parts.append("")

        # Latest deadlock
        parts.append("[bold cyan]Latest Deadlock[/bold cyan]")
        parts.extend(_kv_block(self._deadlock_rows(status.deadlock)))
        return "\n".join(parts)

    def _deadlock_rows(self, dl: DeadlockInfo) -> list[tuple[str, str]]:
        """Rows for the Latest Deadlock section."""
        if not dl.available:
            return [("Detected", self._unavailable(dl.error))]
        rows: list[tuple[str, str]] = []
        if not dl.found:
            rows.append(("Detected", "No deadlock recorded"))
        else:
            rows.append(("Detected", rich_escape(dl.timestamp) if dl.timestamp else "[dim]—[/dim]"))
            if dl.transactions:
                involved = f"{dl.transactions} transactions"
                if dl.rolled_back is not None:
                    involved += f", transaction ({dl.rolled_back}) rolled back"
                rows.append(("Involved", involved))
            rows.append(("Details", "[dim]press D or Enter for the full text[/dim]"))
        if dl.total_since_startup is not None:
            rows.append(("Total", f"{dl.total_since_startup:,} since startup"))
        return rows

    # --- Actions ---

    def action_show_deadlock(self) -> None:
        """Open the full latest-deadlock text."""
        status = self._last_status
        if status is None:
            self.notify("Nothing loaded yet. Press R to refresh.", severity="warning")
            return
        dl = status.deadlock
        if not dl.available:
            reason = f": {dl.error}" if dl.error else ""
            self.notify(f"Deadlock information unavailable{reason}.", severity="warning")
            return
        if not dl.found:
            self.notify("No deadlock recorded.", severity="information")
            return
        self.app.push_screen(_DeadlockDetailScreen(dl))

    def action_open_in_workspace(self) -> None:
        """Send SHOW ENGINE INNODB STATUS to the SQL Workspace."""
        try:
            workspace = self.app.get_screen("workspace", WorkspaceScreen)
        except Exception:
            self.notify("SQL Workspace unavailable.", severity="error")
            return
        workspace.load_query(WORKSPACE_STATEMENT)
        self.app.push_screen("workspace")


@help_topic("administration/deadlock-detail", fallback="administration/innodb-status")
class _DeadlockDetailScreen(CopyMixin, ModalScreen[None]):
    """Modal showing the latest detected deadlock in full."""

    BINDINGS = keymap.bindings("dialog.close", "copy")

    CSS = """
    _DeadlockDetailScreen {
        align: center middle;
        background: $background 80%;
    }

    #detail-container {
        width: 90%;
        max-width: 140;
        height: auto;
        max-height: 85%;
        padding: 1 2;
        border: thick $primary;
        background: $surface;
    }

    #detail-title {
        text-style: bold;
        padding-bottom: 1;
    }

    #detail-meta {
        height: auto;
        padding-bottom: 1;
    }

    .detail-text {
        height: auto;
        color: $text-muted;
    }

    .detail-sql {
        height: auto;
        padding: 0 0 0 2;
    }
    """

    def __init__(self, deadlock: DeadlockInfo) -> None:
        """Initialize with the deadlock to show."""
        super().__init__()
        self._deadlock = deadlock

    def compose(self) -> ComposeResult:
        """Build the detail modal."""
        from mydba_tui.ui.mysql_highlight import highlight_mysql

        dl = self._deadlock
        with VerticalScroll(id="detail-container"):
            yield Static("Latest Detected Deadlock", id="detail-title")
            yield Static(copy_docs.details_markup(copy_docs.deadlock_details(dl)), id="detail-meta")
            for kind, chunk in split_deadlock_blocks(dl.text):
                if kind == "sql":
                    yield Static(highlight_mysql(chunk.strip()), classes="detail-sql")
                else:
                    yield Static(Text(chunk), classes="detail-text")
            yield copy_hint()

    def copy_doc(self) -> CopyDoc | None:
        """The deadlock's text as comments and its statements as SQL."""
        return copy_docs.deadlock_doc(self._deadlock)

    def action_close(self) -> None:
        """Dismiss the modal."""
        self.dismiss(None)


class KeyValueView(CopyMixin, Vertical):
    """Base for a filterable, refreshable key/value table section.

    Subclasses supply the section specifics: a DOM id prefix, column headers,
    a plural noun for the info line, and a fetch function that returns sorted
    ``(name, value)`` pairs. The base provides the table, client-side filter
    (matching name and value), manual refresh, and a full-value detail modal.
    """

    BINDINGS = keymap.bindings("admin.table", "copy")

    DEFAULT_CSS = """
    KeyValueView {
        height: 1fr;
    }

    KeyValueView .kv-info {
        height: auto;
        max-height: 4;
        color: $text-muted;
        padding: 0 1;
    }

    KeyValueView .kv-table {
        height: 1fr;
    }

    KeyValueView .kv-filter {
        display: none;
        height: auto;
        border: tall $border;
    }

    KeyValueView .kv-filter.visible {
        display: block;
    }
    """

    # Value truncation in the table; full value shown in the detail modal.
    _VALUE_TRUNCATE = 100

    # --- Subclass configuration (override these) ---
    id_prefix: str = "kv"
    name_column: str = "Name"
    value_column: str = "Value"
    noun: str = "entries"
    load_once: bool = False  # if True, only auto-loads on first tab show

    def _fetch(self, connection: object) -> list[tuple[str, str]]:
        """Return sorted (name, value) pairs. Subclasses must override."""
        raise NotImplementedError

    def __init__(self) -> None:
        """Initialize key/value state."""
        super().__init__()
        self._rows: list[tuple[str, str]] = []
        # Which of the (name, value) columns are right-aligned (numeric).
        self._numeric_cols: list[bool] = [False, False]
        self._filter: str = ""
        # Loads run on a worker thread over the Monitoring connection.
        self._loading: bool = False
        self._load_conn: Any = None
        self._load_role: Any = None

    # --- DOM helpers ---

    @property
    def _info_id(self) -> str:
        return f"{self.id_prefix}-info"

    @property
    def _table_id(self) -> str:
        return f"{self.id_prefix}-table"

    @property
    def _filter_id(self) -> str:
        return f"{self.id_prefix}-filter"

    def compose(self) -> ComposeResult:
        """Build the key/value layout."""
        yield Static("", id=self._info_id, classes="kv-info")
        table: DataTable[Text] = DataTable(
            id=self._table_id, classes="kv-table", zebra_stripes=True
        )
        table.cursor_type = "row"
        yield table
        yield Input(
            placeholder="Filter (name or value) — Enter to keep, Esc to clear",
            id=self._filter_id,
            classes="kv-filter",
        )

    def on_mount(self) -> None:
        """Set up the table columns; the data loads when the tab is first shown."""
        table = self.query_one(f"#{self._table_id}", DataTable)
        self._add_columns(table)

    def _add_columns(self, table: DataTable[Text]) -> None:
        """Add the name and value columns, right-aligned where the values are numbers."""
        from mydba_tui.renderers.table import align_header

        table.add_column(align_header(self.name_column, self._numeric_cols[0]), key="name")
        table.add_column(align_header(self.value_column, self._numeric_cols[1]), key="value")

    def _sync_alignment(self, table: DataTable[Text]) -> None:
        """Right-align a numeric column; rebuild the columns only when that changes."""
        from mydba_tui.renderers.table import numeric_columns

        flags = numeric_columns(self._rows, parse_strings=True)
        flags = (flags + [False, False])[:2]
        if flags == self._numeric_cols:
            return
        self._numeric_cols = flags
        table.clear(columns=True)
        self._add_columns(table)

    def refresh_data(self) -> None:
        """Public hook to (re)load data when the tab is shown."""
        if self.load_once and self._rows:
            return
        self._load_deferred()

    def _load_deferred(self) -> None:
        """Paint a loading note, then run the query on the next tick.

        Lets the tab paint before the (sometimes heavy) query runs, so a busy
        server never makes tab switching look frozen. The query stays on the UI
        thread — the shared connection is not thread-safe.
        """
        if not self._rows:
            self.query_one(f"#{self._info_id}", Static).update("[cyan]⟳ Loading…[/cyan]")
            # Short timer so the loading note paints before the query blocks.
            self.set_timer(0.05, self.action_refresh)
        else:
            self.call_after_refresh(self.action_refresh)

    # --- Data loading ---

    def _conn(self) -> Any:
        """The connection the current load reads from (set by ``_start_load``)."""
        return self._load_conn or self.app.db_connection  # type: ignore[attr-defined]

    def action_refresh(self) -> None:
        """Reload data (worker thread over the Monitoring connection)."""
        info = self.query_one(f"#{self._info_id}", Static)
        started = _start_load(
            self,
            lambda: self._fetch(self._load_conn.connection),
            self._on_loaded,
            self._on_load_failed,
        )
        if started is None:
            info.update("[yellow]Not connected to a database.[/yellow]")

    def _on_load_failed(self, exc: BaseException) -> None:
        """A load failed (UI thread)."""
        info = self.query_one(f"#{self._info_id}", Static)
        err = report_view_error(self, exc, f"administration.{self.id_prefix}", role=self._load_role)
        info.update(error_markup(err, reconnect=reconnect_hint(self.screen)))
        if err.category in (ErrorCategory.ACCESS_DENIED, ErrorCategory.UNAVAILABLE):
            self._rows = []
            self._render_table()
            info.update(error_markup(err, reconnect=reconnect_hint(self.screen)))

    def _on_loaded(self, rows: list[tuple[str, str]]) -> None:
        """A load finished (UI thread)."""
        self._rows = rows
        self._render_table()

    def _render_table(self) -> None:
        """Populate the table with the (filtered) rows."""
        from mydba_tui.renderers.table import align_cell, styled_cell

        table = self.query_one(f"#{self._table_id}", DataTable)
        self._sync_alignment(table)
        table.clear()
        visible = self._visible_rows()
        name_right, value_right = self._numeric_cols
        for name, value in visible:
            display = (
                value if len(value) <= self._VALUE_TRUNCATE else value[: self._VALUE_TRUNCATE] + "…"
            )
            table.add_row(
                align_cell(styled_cell(name), name_right),
                align_cell(styled_cell(display), value_right),
                key=name,
            )

        flags = f"  (filter: '{self._filter}')" if self._filter else ""
        self.query_one(f"#{self._info_id}", Static).update(
            f"[bold]{len(visible)}[/bold] of {len(self._rows)} {self.noun}{flags}"
        )

    def _visible_rows(self) -> list[tuple[str, str]]:
        """Apply the text filter across name and value."""
        if not self._filter:
            return self._rows
        needle = self._filter.lower()
        return [(n, v) for n, v in self._rows if needle in n.lower() or needle in v.lower()]

    # --- Filter ---

    def action_filter(self) -> None:
        """Reveal the filter input and focus it."""
        flt = self.query_one(f"#{self._filter_id}", Input)
        flt.add_class("visible")
        flt.value = self._filter
        flt.focus()

    def on_input_changed(self, event: Input.Changed) -> None:
        """Apply the filter live as the user types."""
        if event.input.id == self._filter_id:
            self._filter = event.value.strip()
            self._render_table()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Dismiss the filter input on Enter, keeping the filter applied."""
        if event.input.id == self._filter_id:
            self._close_filter(clear=False)

    def on_key(self, event: events.Key) -> None:
        """Escape while the filter is focused clears it and returns to table."""
        if event.key != "escape":
            return
        flt = self.query_one(f"#{self._filter_id}", Input)
        if flt.has_focus:
            event.stop()
            self._close_filter(clear=True)

    def _close_filter(self, *, clear: bool) -> None:
        """Hide the filter input and return focus to the table."""
        flt = self.query_one(f"#{self._filter_id}", Input)
        if clear:
            flt.value = ""
            self._filter = ""
            self._render_table()
        flt.remove_class("visible")
        self.query_one(f"#{self._table_id}", DataTable).focus()

    # --- Detail ---

    def _selected_pair(self) -> tuple[str, str] | None:
        """Return the (name, value) of the selected row, if any."""
        table = self.query_one(f"#{self._table_id}", DataTable)
        if table.row_count == 0:
            return None
        try:
            row_key = table.coordinate_to_cell_key(table.cursor_coordinate).row_key
        except Exception:
            return None
        if row_key.value is None:
            return None
        name = str(row_key.value)
        return next(((n, v) for n, v in self._rows if n == name), None)

    def copy_missing(self) -> str:
        """The message when no row is selected."""
        return "No row selected."

    def copy_doc(self) -> CopyDoc | None:
        """The selected row as ``name = value``."""
        selected = self._selected_pair()
        return None if selected is None else copy_docs.key_value_doc(*selected)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        """Show the full value of the selected row on Enter."""
        if event.data_table.id != self._table_id:
            return
        selected = self._selected_pair()
        if selected is None:
            return
        name, value = selected
        self.app.push_screen(_KeyValueDetailScreen(name, value))


@help_topic("administration/variables", fallback="administration/panel")
class VariablesView(KeyValueView):
    """Variables section — all global variables with client-side filtering."""

    id_prefix = "vars"
    name_column = "Variable"
    value_column = "Value"
    noun = "variables"
    load_once = True  # variables rarely change

    def _fetch(self, connection: object) -> list[tuple[str, str]]:
        """Fetch global variables."""
        return fetch_variables(connection)  # type: ignore[arg-type]


@help_topic("administration/status", fallback="administration/panel")
class StatusView(KeyValueView):
    """Status section — all global status counters with client-side filtering."""

    id_prefix = "status"
    name_column = "Status Variable"
    value_column = "Value"
    noun = "status values"
    load_once = False  # counters change; reload each time the tab is shown

    def _fetch(self, connection: object) -> list[tuple[str, str]]:
        """Fetch global status counters."""
        return fetch_status(connection)  # type: ignore[arg-type]


@help_topic("administration/process-list-detail", fallback="administration/process-list")
class _SessionDetailScreen(CopyMixin, ModalScreen[None]):
    """Modal showing the full details of a session.

    Displays every session field in full (State and the query are truncated in
    the table but shown here untruncated) plus the syntax-highlighted query
    when the session has one.
    """

    BINDINGS = keymap.bindings("dialog.close", "copy")

    CSS = """
    _SessionDetailScreen {
        align: center middle;
        background: $background 80%;
    }

    #detail-container {
        width: 80%;
        max-width: 120;
        height: auto;
        max-height: 80%;
        padding: 1 2;
        border: thick $primary;
        background: $surface;
    }

    #detail-title {
        text-style: bold;
        padding-bottom: 1;
    }

    #detail-meta {
        height: auto;
        padding-bottom: 1;
    }

    #detail-body {
        height: auto;
        max-height: 24;
        overflow-y: auto;
    }
    """

    def __init__(self, proc: ProcessRow) -> None:
        """Initialize with the process whose details are shown."""
        super().__init__()
        self._proc = proc

    def compose(self) -> ComposeResult:
        """Build the detail modal."""
        from mydba_tui.ui.mysql_highlight import highlight_mysql

        proc = self._proc
        pairs = copy_docs.session_details(proc, _session_phrase(self.app, proc.id))
        with Vertical(id="detail-container"):
            yield Static(f"Session {proc.id}", id="detail-title")
            yield Static(copy_docs.details_markup(pairs), id="detail-meta")
            query = (proc.info or "").strip()
            if query:
                yield Static(highlight_mysql(query), id="detail-body")
            else:
                yield Static("[dim]No active query.[/dim]", id="detail-body")
            yield copy_hint()

    def copy_doc(self) -> CopyDoc | None:
        """The session's details as comments, then its full query."""
        proc = self._proc
        return copy_docs.session_doc(proc, _session_phrase(self.app, proc.id))

    def action_close(self) -> None:
        """Dismiss the modal."""
        self.dismiss(None)


@help_topic("administration/transaction-detail", fallback="administration/transactions")
class _TransactionDetailScreen(CopyMixin, ModalScreen[None]):
    """Modal showing the full details of a transaction plus its query."""

    BINDINGS = keymap.bindings("dialog.close", "copy")

    CSS = """
    _TransactionDetailScreen {
        align: center middle;
        background: $background 80%;
    }

    #detail-container {
        width: 80%;
        max-width: 120;
        height: auto;
        max-height: 80%;
        padding: 1 2;
        border: thick $primary;
        background: $surface;
    }

    #detail-title {
        text-style: bold;
        padding-bottom: 1;
    }

    #detail-meta {
        height: auto;
        padding-bottom: 1;
    }

    .detail-section {
        text-style: bold;
        color: $accent;
        padding-top: 1;
    }

    .detail-sql {
        height: auto;
        padding: 0 0 1 1;
    }

    .detail-hist-label {
        color: $text-muted;
        padding-top: 1;
    }
    """

    def __init__(self, trx: TransactionRow) -> None:
        """Initialize with the transaction whose details are shown."""
        super().__init__()
        self._trx = trx

    def compose(self) -> ComposeResult:
        """Build the detail modal."""
        from mydba_tui.ui.mysql_highlight import highlight_mysql

        trx = self._trx
        pairs = copy_docs.transaction_details(trx, _session_phrase(self.app, trx.conn_id))
        with VerticalScroll(id="detail-container"):
            yield Static(f"Transaction {trx.trx_id}", id="detail-title")
            yield Static(copy_docs.details_markup(pairs), id="detail-meta")

            query = (trx.query or "").strip()
            yield Static("[bold]Current statement[/bold]", classes="detail-section")
            if query:
                yield Static(highlight_mysql(query), classes="detail-sql")
            else:
                yield Static("[dim]None (idle in transaction).[/dim]", classes="detail-sql")

            yield Static("[bold]Statement history[/bold]", classes="detail-section")
            yield Static(LOADING, id="detail-history", classes="detail-sql")
            yield copy_hint()

    def on_mount(self) -> None:
        """Read the statement history of the transaction's connection in the background."""
        _start_history_load(self, self._trx.conn_id)

    def copy_loads(self) -> list[Any]:
        load = getattr(self, "_history_load", None)
        return [load] if load is not None else []

    def copy_doc(self) -> CopyDoc | None:
        """Details, the current statement, and the statement history."""
        trx = self._trx
        history = getattr(self, "_history", copy_docs.NOT_READ)
        return copy_docs.transaction_doc(trx, _session_phrase(self.app, trx.conn_id), history)

    def action_close(self) -> None:
        """Dismiss the modal."""
        self.dismiss(None)


@help_topic("administration/lock-detail", fallback="administration/innodb-locks")
class _LockDetailScreen(CopyMixin, ModalScreen[None]):
    """Modal showing a lock wait: the blocked and blocking sessions in full."""

    BINDINGS = keymap.bindings("dialog.close", "copy")

    CSS = """
    _LockDetailScreen {
        align: center middle;
        background: $background 80%;
    }

    #detail-container {
        width: 80%;
        max-width: 120;
        height: auto;
        max-height: 80%;
        padding: 1 2;
        border: thick $primary;
        background: $surface;
    }

    #detail-title {
        text-style: bold;
        padding-bottom: 1;
    }

    .detail-section {
        text-style: bold;
        color: $accent;
        padding-top: 1;
    }

    .detail-sql {
        height: auto;
        padding: 0 0 1 1;
    }

    .detail-hist-label {
        color: $text-muted;
        padding-top: 1;
    }

    #detail-meta {
        height: auto;
        padding-bottom: 1;
    }
    """

    def __init__(self, lock: LockWait) -> None:
        """Initialize with the lock wait whose detail is shown."""
        super().__init__()
        self._lock = lock

    def compose(self) -> ComposeResult:
        """Build the lock-wait detail modal."""
        from mydba_tui.ui.mysql_highlight import highlight_mysql

        lw = self._lock
        with VerticalScroll(id="detail-container"):
            yield Static("Lock wait", id="detail-title")
            yield Static(
                copy_docs.details_markup(copy_docs.lock_wait_details(lw)), id="detail-meta"
            )

            yield Static(
                f"[bold]Waiting[/bold] — session {lw.waiting_pid}"
                f"{_session_tag(self.app, lw.waiting_pid)} "
                f"(user {_meta_value(lw.waiting_user)}, "
                f"mode {_explain_mode(lw.waiting_lock_mode)})",
                classes="detail-section",
            )
            waiting = (lw.waiting_query or "").strip()
            yield Static(
                highlight_mysql(waiting) if waiting else "[dim]None.[/dim]",
                classes="detail-sql",
            )

            yield Static(
                f"[bold]Blocking[/bold] — session {lw.blocking_pid}"
                f"{_session_tag(self.app, lw.blocking_pid)} "
                f"(user {_meta_value(lw.blocking_user)}, "
                f"mode {_explain_mode(lw.blocking_lock_mode)})",
                classes="detail-section",
            )
            blocking = (lw.blocking_query or "").strip()
            yield Static(
                highlight_mysql(blocking)
                if blocking
                else "[dim]None (blocking session is idle).[/dim]",
                classes="detail-sql",
            )

            # Statement history for the blocking session — helps when the
            # blocker is idle in transaction (no current query).
            yield Static(
                "[bold]Blocking session statement history[/bold]",
                classes="detail-section",
            )
            yield Static(LOADING, id="detail-history", classes="detail-sql")
            yield copy_hint()

    def on_mount(self) -> None:
        """Read the blocking session's statement history in the background."""
        _start_history_load(self, self._lock.blocking_pid)

    def copy_loads(self) -> list[Any]:
        load = getattr(self, "_history_load", None)
        return [load] if load is not None else []

    def copy_doc(self) -> CopyDoc | None:
        """Both statements and the blocking session's statement history."""
        lw = self._lock
        return copy_docs.lock_wait_doc(
            lw,
            _session_phrase(self.app, lw.waiting_pid),
            _session_phrase(self.app, lw.blocking_pid),
            getattr(self, "_history", copy_docs.NOT_READ),
        )

    def action_close(self) -> None:
        """Dismiss the modal."""
        self.dismiss(None)


@help_topic("administration/metadata-lock-detail", fallback="administration/metadata-locks")
class _MetadataLockDetailScreen(CopyMixin, ModalScreen[None]):
    """Modal showing a metadata-lock wait: waiting/blocking sessions in full."""

    BINDINGS = keymap.bindings("dialog.close", "copy")

    CSS = """
    _MetadataLockDetailScreen {
        align: center middle;
        background: $background 80%;
    }

    #detail-container {
        width: 80%;
        max-width: 120;
        height: auto;
        max-height: 80%;
        padding: 1 2;
        border: thick $primary;
        background: $surface;
    }

    #detail-title {
        text-style: bold;
        padding-bottom: 1;
    }

    .detail-section {
        text-style: bold;
        color: $accent;
        padding-top: 1;
    }

    .detail-sql {
        height: auto;
        padding: 0 0 1 1;
    }

    #detail-meta {
        height: auto;
        padding-bottom: 1;
    }
    """

    def __init__(self, mdl: MetadataLockWait) -> None:
        """Initialize with the metadata-lock wait whose detail is shown."""
        super().__init__()
        self._mdl = mdl

    def compose(self) -> ComposeResult:
        """Build the metadata-lock detail modal."""
        from mydba_tui.ui.mysql_highlight import highlight_mysql

        m = self._mdl
        with VerticalScroll(id="detail-container"):
            yield Static("Metadata lock wait", id="detail-title")
            yield Static(
                copy_docs.details_markup(copy_docs.metadata_lock_details(m)), id="detail-meta"
            )

            yield Static(
                f"[bold]Waiting[/bold] — session {m.waiting_pid}"
                f"{_session_tag(self.app, m.waiting_pid)} "
                f"({_meta_value(m.waiting_account)}, "
                f"lock {_explain_mode(m.waiting_lock_type)})",
                classes="detail-section",
            )
            waiting = (m.waiting_query or "").strip()
            yield Static(
                highlight_mysql(waiting) if waiting else "[dim]None.[/dim]",
                classes="detail-sql",
            )

            yield Static(
                f"[bold]Blocking[/bold] — session {m.blocking_pid}"
                f"{_session_tag(self.app, m.blocking_pid)} "
                f"({_meta_value(m.blocking_account)}, "
                f"lock {_explain_mode(m.blocking_lock_type)})",
                classes="detail-section",
            )

            # The MDL view has no blocking query; statement history is the way
            # to see what the (usually idle) blocker did to hold the lock.
            yield Static(
                "[bold]Blocking session statement history[/bold]",
                classes="detail-section",
            )
            yield Static(LOADING, id="detail-history", classes="detail-sql")
            yield copy_hint()

    def on_mount(self) -> None:
        """Read the blocking session's statement history in the background."""
        _start_history_load(self, self._mdl.blocking_pid)

    def copy_loads(self) -> list[Any]:
        load = getattr(self, "_history_load", None)
        return [load] if load is not None else []

    def copy_doc(self) -> CopyDoc | None:
        """Details, the waiting statement and the blocking session's statement history."""
        m = self._mdl
        return copy_docs.metadata_lock_doc(
            m,
            _session_phrase(self.app, m.waiting_pid),
            _session_phrase(self.app, m.blocking_pid),
            getattr(self, "_history", copy_docs.NOT_READ),
        )

    def action_close(self) -> None:
        """Dismiss the modal."""
        self.dismiss(None)


@help_topic("administration/user-detail", fallback="administration/users")
class _UserDetailScreen(CopyMixin, ModalScreen[None]):
    """Modal showing an account's summary plus its grants (fetched on demand)."""

    BINDINGS = keymap.bindings("dialog.close", "copy")

    CSS = """
    _UserDetailScreen {
        align: center middle;
        background: $background 80%;
    }

    #detail-container {
        width: 80%;
        max-width: 120;
        height: auto;
        max-height: 80%;
        padding: 1 2;
        border: thick $primary;
        background: $surface;
    }

    #detail-title {
        text-style: bold;
        padding-bottom: 1;
    }

    #detail-meta {
        height: auto;
        padding-bottom: 1;
    }

    .detail-section {
        text-style: bold;
        color: $accent;
        padding-top: 1;
    }

    .detail-sql {
        height: auto;
        padding: 0 0 1 1;
    }
    """

    def __init__(self, account: UserAccount) -> None:
        """Initialize with the account whose detail is shown."""
        super().__init__()
        self._account = account

    def compose(self) -> ComposeResult:
        """Build the account detail modal."""

        acc = self._account
        with VerticalScroll(id="detail-container"):
            yield Static(f"{acc.user}@{acc.host}", id="detail-title")
            yield Static(copy_docs.details_markup(copy_docs.user_details(acc)), id="detail-meta")
            yield Static("[bold]Grants[/bold]", classes="detail-section")
            yield Vertical(Static(LOADING, classes="detail-sql"), id="detail-grants")
            yield copy_hint()

    def copy_loads(self) -> list[Any]:
        load = getattr(self, "_grants_load", None)
        return [load] if load is not None else []

    def copy_doc(self) -> CopyDoc | None:
        """The account's summary as comments, then its grants."""
        return copy_docs.user_doc(self._account, getattr(self, "_grants", copy_docs.NOT_READ))

    def on_mount(self) -> None:
        """Read the account's grants in the background."""
        from mydba_tui.services.users import fetch_user_grants

        account = self._account
        self._grants_load: BackgroundLoad[list[str]] = BackgroundLoad(
            self, "administration.user_grants"
        )
        started = self._grants_load.start(
            lambda conn: fetch_user_grants(conn, account.user, account.host),
            self._show_grants,
            self._grants_failed,
            use="ui",
        )
        if not started:
            self._show_grants(None)

    def _grants_failed(self, exc: BaseException) -> None:
        err = report_view_error(
            self, exc, "administration.user_grants", role=self._grants_load.role
        )
        self._show_grants(err)

    def _show_grants(self, grants: list[str] | DbError | None) -> None:
        """Replace the loading line with the grants, or the reason there are none."""
        from mydba_tui.ui.mysql_highlight import highlight_mysql

        self._grants = grants
        box = self.query_one("#detail-grants", Vertical)
        box.remove_children()
        if isinstance(grants, DbError):
            box.mount(
                Static(
                    error_markup(grants, reconnect=reconnect_hint(self.app.screen)),
                    classes="detail-sql",
                )
            )
        elif grants is None:
            box.mount(
                Static("[dim]Unable to read grants for this account.[/dim]", classes="detail-sql")
            )
        elif not grants:
            box.mount(Static("[dim]No grants.[/dim]", classes="detail-sql"))
        else:
            box.mount(*[Static(highlight_mysql(g), classes="detail-sql") for g in grants])

    def action_close(self) -> None:
        """Dismiss the modal."""
        self.dismiss(None)


@help_topic("administration/key-value-detail", fallback="administration/variables")
class _KeyValueDetailScreen(CopyMixin, ModalScreen[None]):
    """Modal showing a single key/value entry's full name and value."""

    BINDINGS = keymap.bindings("dialog.close", "copy")

    CSS = """
    _KeyValueDetailScreen {
        align: center middle;
        background: $background 80%;
    }

    #var-detail-container {
        width: 80%;
        max-width: 120;
        height: auto;
        max-height: 80%;
        padding: 1 2;
        border: thick $primary;
        background: $surface;
    }

    #var-detail-title {
        text-style: bold;
        padding-bottom: 1;
    }

    #var-detail-body {
        height: auto;
        max-height: 28;
        overflow-y: auto;
    }
    """

    def __init__(self, name: str, value: str) -> None:
        """Initialize with the variable name and value."""
        super().__init__()
        self._var_name: str = name
        self._var_value: str = value

    def compose(self) -> ComposeResult:
        """Build the variable detail modal."""
        with Vertical(id="var-detail-container"):
            yield Static(self._var_name, id="var-detail-title")
            body: str = self._var_value or "(empty)"
            yield Static(body, id="var-detail-body")
            yield copy_hint()

    def copy_doc(self) -> CopyDoc | None:
        """``name = value``."""
        return copy_docs.key_value_doc(self._var_name, self._var_value)

    def action_close(self) -> None:
        """Dismiss the modal."""
        self.dismiss(None)


# --- Performance (sys schema diagnostics) ---

# Max characters shown for a cell inline in a performance grid; the full value
# is available in the row detail.
_PERF_CELL_TRUNCATE = 60


class PerfGridView(LiveTableView):
    """Base for a sys-schema summary grid (Performance sub-tabs).

    Renders any sys view as a generic, dynamically-columned grid on top of the
    LiveTableView machinery (load-once, opt-in live with ``L``, interval ``I``,
    manual ``R``, filter ``/``). Each row is a list of display strings aligned
    to ``self._grid.columns``; ``Enter`` opens a per-family drill-down detail.

    Subclasses set ``id_prefix``/``noun`` and implement ``_fetch_grid`` (the
    summary view) and, optionally, ``_open_detail`` (the drill-down).
    """

    # Columns are discovered from the view result at runtime, so the fixed
    # LiveTableView column list is empty.
    columns: tuple[str, ...] = ()
    # Names of the grid columns that hold SQL text; shown highlighted on one line.
    sql_columns: tuple[str, ...] = ()
    filter_placeholder = "Filter — Enter to keep, Esc to clear"

    def __init__(self) -> None:
        """Initialize perf grid state."""
        super().__init__()
        self._grid: GridData = GridData(columns=[], rows=[])
        self._table_columns: list[str] = []

    # --- Subclass hooks ---

    def _fetch_grid(self, connection: object) -> GridData:
        """Return the summary GridData. Subclasses implement."""
        raise NotImplementedError

    def _open_detail(self, row: dict[str, str]) -> None:
        """Open the drill-down detail for a row. Subclasses may override."""

    # --- LiveTableView plumbing ---

    def on_mount(self) -> None:
        """No auto-load on mount — the parent Performance tab drives loading.

        Loading a hidden sub-tab's (potentially heavy) sys view when the screen
        first mounts would be wasteful, so ``PerformanceView`` calls
        ``refresh_data`` on the active sub-tab only when the Performance tab is
        shown. Columns are added after the first fetch (they are dynamic).
        """

    def _fetch(self) -> list[object]:
        conn_result = self._conn()
        grid = self._fetch_grid(conn_result.connection)
        self._grid = grid
        # Each "item" is a row; index carries the row so _row_dict can rebuild.
        return list(grid.rows)

    def _row_key(self, item: object) -> str:
        # A row's identity is its full contents — stable enough for cursor
        # preservation across refreshes without a natural primary key.
        row: list[str] = item  # type: ignore[assignment]
        return "\x00".join(row)

    def _row_cells(self, item: object) -> list[Text]:
        from mydba_tui.renderers.table import styled_display_cell
        from mydba_tui.ui.mysql_highlight import sql_display_cell

        row: list[str] = item  # type: ignore[assignment]
        sql_idx = {i for i, name in enumerate(self._grid.columns) if name in self.sql_columns}
        cells: list[Text] = []
        for i, value in enumerate(row):
            if i in sql_idx:
                cells.append(sql_display_cell(value, _PERF_CELL_TRUNCATE))
                continue
            text = value if len(value) <= _PERF_CELL_TRUNCATE else value[:_PERF_CELL_TRUNCATE] + "…"
            cells.append(styled_display_cell(text))
        return cells

    def _matches(self, item: object, needle: str) -> bool:
        row: list[str] = item  # type: ignore[assignment]
        return needle in " ".join(row).lower()

    def _render_table(self, items: list[object]) -> None:
        """Rebuild dynamic columns when they change, then render rows."""
        if self._grid.columns != self._table_columns:
            # Force the base class to rebuild the columns (with alignment).
            self._numeric_cols = []
            self._table_columns = list(self._grid.columns)
        super()._render_table(items)

    def _column_defs(self) -> list[tuple[str, str]]:
        """The grid's own columns, keyed by name."""
        return [(col, col) for col in self._grid.columns]

    def _row_dict(self, item: object) -> dict[str, str]:
        """Map a row to a {column: value} dict using the grid's headers."""
        row: list[str] = item  # type: ignore[assignment]
        return dict(zip(self._grid.columns, row, strict=False))

    def copy_doc(self) -> CopyDoc | None:
        """The selected row as ``Column: value`` lines, with the full values (no cut)."""
        item = self._selected_item()
        if item is None:
            return None
        row: list[str] = item  # type: ignore[assignment]
        name = self._copy_name()
        body = key_value_lines(zip(self._grid.columns, row, strict=False), ": ")
        return CopyDoc(info_document(f"{name} row", body), "info", f"{name} row")

    def action_show_detail(self) -> None:
        """Open the drill-down detail for the selected row."""
        item = self._selected_item()
        if item is None:
            self.notify("No row selected.", severity="warning")
            return
        self._open_detail(self._row_dict(item))


@help_topic("administration/performance-top-queries", fallback="administration/performance")
class TopQueriesView(PerfGridView):
    """Top Queries — normalized statement digests by total latency."""

    BINDINGS = [
        *LiveTableView.LIVE_BINDINGS,
        *keymap.bindings("admin.topqueries"),
    ]

    id_prefix = "perf-stmts"
    copy_name = "Top Queries"
    noun = "statements"
    sql_columns = ("query",)
    filter_placeholder = "Filter (query, db) — Enter to keep, Esc to clear"

    def _fetch_grid(self, connection: object) -> GridData:
        return fetch_view(
            connection,  # type: ignore[arg-type]
            "admin/perf/statement_analysis.sql",
            "administration.performance.statements",
        )

    def _open_detail(self, row: dict[str, str]) -> None:
        digest = row.get("digest", "")
        self.app.push_screen(_StatementDetailScreen(digest, row.get("query", "")))

    def copy_prepare(self) -> None:
        """Read the digest's sample statement (as the detail view and ``T`` do)."""
        item = self._selected_item()
        if item is None:
            return
        digest = self._row_dict(item).get("digest", "")
        read = _copy_read(self, "_cp_sample", "administration.performance.statement_sample")
        if not digest:
            read.value = None
            return
        read.start(lambda conn: fetch_statement_digest_sample(conn, digest), key=digest)

    def copy_loads(self) -> list[Any]:
        return _read_loads(self, "_cp_sample")

    def copy_doc(self) -> CopyDoc | None:
        """The digest's details as comments, the normalized and the sample statement."""
        item = self._selected_item()
        if item is None:
            return None
        row = self._row_dict(item)
        read = getattr(self, "_cp_sample", None)
        value = read.value if read is not None else copy_docs.NOT_READ
        sample = value if isinstance(value, StatementDigestSample) else None
        doc = copy_docs.digest_doc(row.get("digest", ""), row.get("query", ""), sample)
        if isinstance(value, DbError) or (isinstance(value, str) and value == copy_docs.NOT_READ):
            return CopyDoc(doc.text, doc.kind, doc.label, complete=False)
        return doc

    def action_open_in_workspace(self) -> None:
        """Open the selected statement's sample/normalized text in the Workspace.

        The full text is read on a worker (UI connection); the Workspace opens when
        it arrives (or with the grid's text when the read fails).
        """
        item = self._selected_item()
        if item is None:
            self.notify("No row selected.", severity="warning")
            return
        row = self._row_dict(item)
        digest = row.get("digest", "")
        text = row.get("query", "")
        if not digest:
            self._open_statement_in_workspace(text)
            return
        self._sample_load: BackgroundLoad[StatementDigestSample | None] = BackgroundLoad(
            self, "administration.performance.statement_sample"
        )

        def done(sample: StatementDigestSample | None) -> None:
            if sample is not None:
                self._open_statement_in_workspace(sample.sample_text or sample.digest_text or text)
            else:
                self._open_statement_in_workspace(text)

        def fail(exc: BaseException) -> None:
            notify_failure(
                self,
                "Could not read the statement sample",
                exc,
                "administration.performance.statement_sample",
            )
            self._open_statement_in_workspace(text)

        started = self._sample_load.start(
            lambda conn: fetch_statement_digest_sample(conn, digest), done, fail, use="ui"
        )
        if not started:
            self._open_statement_in_workspace(text)

    def _open_statement_in_workspace(self, text: str) -> None:
        """Put the statement text into the SQL Workspace and show it (UI thread)."""
        if not text.strip():
            self.notify("No statement text available.", severity="information")
            return
        snippet = "-- Statement from Performance → Top Queries\n" + text
        try:
            workspace = self.app.get_screen("workspace", WorkspaceScreen)
        except Exception:
            self.notify("SQL Workspace unavailable.", severity="error")
            return
        workspace.load_query(snippet)
        self.app.push_screen("workspace")


@help_topic("administration/statement-detail", fallback="administration/performance-top-queries")
class _StatementDetailScreen(CopyMixin, ModalScreen[None]):
    """Modal showing a statement digest's full normalized text and a sample."""

    BINDINGS = keymap.bindings("dialog.close", "copy")

    CSS = """
    _StatementDetailScreen {
        align: center middle;
        background: $background 80%;
    }

    #detail-container {
        width: 85%;
        max-width: 130;
        height: auto;
        max-height: 85%;
        padding: 1 2;
        border: thick $primary;
        background: $surface;
    }

    #detail-title {
        text-style: bold;
        padding-bottom: 1;
    }

    .detail-section {
        text-style: bold;
        color: $accent;
        padding-top: 1;
    }

    .detail-sql {
        height: auto;
        padding: 0 0 1 1;
    }
    """

    def __init__(self, digest: str, fallback_query: str) -> None:
        """Initialize with the digest and the grid's (truncated) query text."""
        super().__init__()
        self._digest = digest
        self._fallback_query = fallback_query

    def compose(self) -> ComposeResult:
        """Build the statement detail modal: the grid's text first, the sample on arrival."""
        with VerticalScroll(id="detail-container"):
            yield Static("Statement digest", id="detail-title")
            yield Vertical(*self._fallback_widgets(LOADING), id="detail-body")
            yield copy_hint()

    def copy_loads(self) -> list[Any]:
        load = getattr(self, "_sample_load", None)
        return [load] if load is not None else []

    def copy_doc(self) -> CopyDoc | None:
        """The digest's details as comments, the normalized and the sample statement."""
        sample = getattr(self, "_sample", None)
        doc = copy_docs.digest_doc(self._digest, self._fallback_query, sample)
        if getattr(self, "_sample_error", False):
            return CopyDoc(doc.text, doc.kind, doc.label, complete=False)
        return doc

    def on_mount(self) -> None:
        """Read the digest's full text and sample in the background."""
        self._sample_load: BackgroundLoad[StatementDigestSample | None] = BackgroundLoad(
            self, "administration.performance.statement_sample"
        )
        digest = self._digest
        started = bool(digest) and self._sample_load.start(
            lambda conn: fetch_statement_digest_sample(conn, digest),
            self._show_sample,
            self._sample_failed,
            use="ui",
        )
        if not started:
            self._show_body(self._fallback_widgets(""))

    def _fallback_widgets(self, note: str) -> list[Static]:
        """What the grid already has: digest and normalized text, plus a note."""
        from mydba_tui.ui.mysql_highlight import highlight_mysql

        widgets: list[Static] = []
        if note:
            widgets.append(Static(note, classes="detail-sql"))
        widgets.append(
            Static(f"[bold]Digest:[/bold] {_meta_value(self._digest)}", classes="detail-sql")
        )
        widgets.append(Static("[bold]Normalized[/bold]", classes="detail-section"))
        widgets.append(Static(highlight_mysql(self._fallback_query or "—"), classes="detail-sql"))
        return widgets

    def _show_body(self, widgets: list[Static]) -> None:
        body = self.query_one("#detail-body", Vertical)
        body.remove_children()
        body.mount(*widgets)

    def _sample_failed(self, exc: BaseException) -> None:
        self._sample_error = True
        err = report_view_error(
            self, exc, "administration.performance.statement_sample", role=self._sample_load.role
        )
        note = error_markup(err, reconnect=reconnect_hint(self.app.screen))
        self._show_body(self._fallback_widgets(note))

    def _show_sample(self, sample: StatementDigestSample | None) -> None:
        """Replace the loading note with the digest's metadata and sample statement."""
        from mydba_tui.ui.mysql_highlight import highlight_mysql

        self._sample = sample
        if sample is None:
            self._show_body(self._fallback_widgets(""))
            return
        widgets: list[Static] = [
            Static(
                copy_docs.details_markup(copy_docs.digest_details(self._digest, sample)),
                classes="detail-sql",
            ),
            Static("[bold]Normalized statement[/bold]", classes="detail-section"),
            Static(
                highlight_mysql(sample.digest_text or self._fallback_query or "—"),
                classes="detail-sql",
            ),
            Static("[bold]Sample statement[/bold]", classes="detail-section"),
        ]
        if sample.sample_text.strip():
            widgets.append(Static(highlight_mysql(sample.sample_text), classes="detail-sql"))
        else:
            widgets.append(Static("[dim]No sample captured.[/dim]", classes="detail-sql"))
        self._show_body(widgets)

    def action_close(self) -> None:
        """Dismiss the modal."""
        self.dismiss(None)


@dataclass(frozen=True)
class _BreakdownSpec:
    """One drill-down breakdown view shown as a sub-tab in a detail modal.

    Attributes:
        label: Sub-tab title.
        sql_file: Breakdown query file (``sql/…``). When ``keyed`` is True it has
            a single ``%s`` marker bound to the selected row's key.
        source: SQL-log source label.
        keyed: When True (default) the query is parameterized by the row key;
            when False it is a global view shown as related context (e.g. the
            I/O family, whose breakdowns are server-global, not per-file).
    """

    label: str
    sql_file: str
    source: str
    keyed: bool = True


def _result_format(widget: Any) -> str:
    """The ``result_format`` setting (``mysql`` bordered, ``simple`` plain)."""
    return str(getattr(getattr(widget.app, "settings", None), "result_format", "mysql"))


@help_topic("administration/performance-breakdown", fallback="administration/performance")
class _BreakdownDetailScreen(CopyMixin, ModalScreen[None]):
    """Generic drill-down modal: breakdown views as sub-tabs, keyed to a row.

    Given a subject key (e.g. a user or host) and a list of breakdown specs,
    each breakdown is fetched on demand (best-effort, parameterized by the key)
    and shown in its own sub-tab. Reused by the Performance families that follow
    the sys-schema "summary + _by_* breakdowns" pattern.
    """

    BINDINGS = keymap.bindings("dialog.close", "copy")

    CSS = """
    _BreakdownDetailScreen {
        align: center middle;
        background: $background 80%;
    }

    #detail-container {
        width: 85%;
        max-width: 140;
        height: 80%;
        padding: 1 2;
        border: thick $primary;
        background: $surface;
    }

    #detail-title {
        text-style: bold;
        padding-bottom: 1;
    }

    #detail-tabs {
        height: 1fr;
    }

    .detail-sql {
        height: auto;
        padding: 0 0 1 0;
    }

    .detail-grid {
        display: none;
        height: 1fr;
    }

    .detail-grid.shown {
        display: block;
    }
    """

    def __init__(self, title: str, params: tuple[str, ...], specs: list[_BreakdownSpec]) -> None:
        """Initialize with the modal title, the drill-down params, and specs.

        ``params`` are bound (in order) to the ``%s`` markers of each keyed
        breakdown — one value for a single-key family (user/host/event), or
        several for a composite key (e.g. schema + table).
        """
        super().__init__()
        self._title = title
        self._params = params
        self._specs = specs
        self._grids: dict[int, GridData | DbError] = {}

    def compose(self) -> ComposeResult:
        """Build the detail modal with one sub-tab per breakdown."""
        with Vertical(id="detail-container"):
            yield Static(self._title, id="detail-title")
            with TabbedContent(id="detail-tabs"):
                for i, spec in enumerate(self._specs):
                    with TabPane(spec.label, id=f"detail-bd-{i}"):
                        yield Static(LOADING, id=f"detail-bd-note-{i}", classes="detail-sql")
                        yield DataTable(
                            id=f"detail-bd-body-{i}",
                            classes="detail-grid",
                            zebra_stripes=True,
                            cursor_type="row",
                        )
            yield copy_hint()

    def copy_loads(self) -> list[Any]:
        load = getattr(self, "_breakdown_load", None)
        return [load] if load is not None else []

    def copy_doc(self) -> CopyDoc | None:
        """The shown sub-tab: its table as text (``result_format``)."""
        active = self.query_one("#detail-tabs", TabbedContent).active or ""
        if not active.startswith("detail-bd-"):
            return None
        index = int(active.rsplit("-", 1)[1])
        grid = self._grids.get(index)
        return copy_docs.breakdown_doc(
            self._title, self._specs[index].label, grid, _result_format(self)
        )

    def on_mount(self) -> None:
        """Set up the loaders; the first sub-tab loads when its tab is activated."""
        self._breakdown_load: BackgroundLoad[GridData] = BackgroundLoad(
            self, "administration.performance.breakdown"
        )
        self._breakdown_started: set[int] = set()

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        """Read a breakdown the first time its sub-tab is shown (one statement each)."""
        pane_id = event.pane.id or ""
        if not pane_id.startswith("detail-bd-"):
            return
        index = int(pane_id.rsplit("-", 1)[1])
        if index in self._breakdown_started:
            return
        self._breakdown_started.add(index)
        self._load_breakdown(index)

    def _load_breakdown(self, index: int) -> None:
        spec = self._specs[index]
        note = self.query_one(f"#detail-bd-note-{index}", Static)
        table: DataTable[Text] = self.query_one(f"#detail-bd-body-{index}", DataTable)
        params = self._params

        def fetch(conn: Any) -> GridData:
            if spec.keyed:
                return fetch_breakdown(conn, spec.sql_file, params, spec.source)
            return fetch_view(conn, spec.sql_file, spec.source)

        def done(grid: GridData) -> None:
            self._grids[index] = grid
            if grid.empty:
                note.update("[dim]No data.[/dim]")
                return
            # The same look as every grid: aligned numbers, coloured values, a cursor.
            fill_grid(table, grid.columns, grid.rows)
            note.display = False
            table.add_class("shown")

        def fail(exc: BaseException) -> None:
            err = report_view_error(self, exc, spec.source, role=self._breakdown_load.role)
            self._grids[index] = err
            note.update(error_markup(err, reconnect=reconnect_hint(self.app.screen)))

        started = self._breakdown_load.start(
            fetch,
            done,
            fail,
            use="ui",
            key=index,
        )
        if not started:
            note.update("[dim]Not connected to a database.[/dim]")

    def action_close(self) -> None:
        """Dismiss the modal."""
        self.dismiss(None)


@help_topic("administration/performance-users", fallback="administration/performance")
class UsersPerfView(PerfGridView):
    """Performance > Users — per-user activity summary with drill-down."""

    BINDINGS = [*LiveTableView.LIVE_BINDINGS]

    id_prefix = "perf-users"
    copy_name = "Performance Users"
    noun = "users"
    filter_placeholder = "Filter (user) — Enter to keep, Esc to clear"

    _BREAKDOWNS = [
        _BreakdownSpec(
            "Statement Latency",
            "admin/perf/user_summary_by_statement_latency.sql",
            "administration.performance.user.statement_latency",
        ),
        _BreakdownSpec(
            "Statement Types",
            "admin/perf/user_summary_by_statement_type.sql",
            "administration.performance.user.statement_type",
        ),
        _BreakdownSpec(
            "Stages",
            "admin/perf/user_summary_by_stages.sql",
            "administration.performance.user.stages",
        ),
        _BreakdownSpec(
            "File I/O",
            "admin/perf/user_summary_by_file_io.sql",
            "administration.performance.user.file_io",
        ),
        _BreakdownSpec(
            "File I/O Types",
            "admin/perf/user_summary_by_file_io_type.sql",
            "administration.performance.user.file_io_type",
        ),
    ]

    def _fetch_grid(self, connection: object) -> GridData:
        return fetch_view(
            connection,  # type: ignore[arg-type]
            "admin/perf/user_summary.sql",
            "administration.performance.users",
        )

    def _open_detail(self, row: dict[str, str]) -> None:
        user = row.get("user", "")
        if not user:
            self.notify("No user for this row.", severity="warning")
            return
        self.app.push_screen(_BreakdownDetailScreen(f"User: {user}", (user,), self._BREAKDOWNS))


@help_topic("administration/performance-hosts", fallback="administration/performance")
class HostsPerfView(PerfGridView):
    """Performance > Hosts — per-host activity summary with drill-down."""

    BINDINGS = [*LiveTableView.LIVE_BINDINGS]

    id_prefix = "perf-hosts"
    copy_name = "Performance Hosts"
    noun = "hosts"
    filter_placeholder = "Filter (host) — Enter to keep, Esc to clear"

    _BREAKDOWNS = [
        _BreakdownSpec(
            "Statement Latency",
            "admin/perf/host_summary_by_statement_latency.sql",
            "administration.performance.host.statement_latency",
        ),
        _BreakdownSpec(
            "Statement Types",
            "admin/perf/host_summary_by_statement_type.sql",
            "administration.performance.host.statement_type",
        ),
        _BreakdownSpec(
            "Stages",
            "admin/perf/host_summary_by_stages.sql",
            "administration.performance.host.stages",
        ),
        _BreakdownSpec(
            "File I/O",
            "admin/perf/host_summary_by_file_io.sql",
            "administration.performance.host.file_io",
        ),
        _BreakdownSpec(
            "File I/O Types",
            "admin/perf/host_summary_by_file_io_type.sql",
            "administration.performance.host.file_io_type",
        ),
    ]

    def _fetch_grid(self, connection: object) -> GridData:
        return fetch_view(
            connection,  # type: ignore[arg-type]
            "admin/perf/host_summary.sql",
            "administration.performance.hosts",
        )

    def _open_detail(self, row: dict[str, str]) -> None:
        host = row.get("host", "")
        if not host:
            self.notify("No host for this row.", severity="warning")
            return
        self.app.push_screen(_BreakdownDetailScreen(f"Host: {host}", (host,), self._BREAKDOWNS))


@help_topic("administration/performance-waits", fallback="administration/performance")
class WaitsPerfView(PerfGridView):
    """Performance > Waits — global wait events with per-user/host drill-down."""

    BINDINGS = [*LiveTableView.LIVE_BINDINGS]

    id_prefix = "perf-waits"
    copy_name = "Performance Waits"
    noun = "wait events"
    filter_placeholder = "Filter (event) — Enter to keep, Esc to clear"

    _BREAKDOWNS = [
        _BreakdownSpec(
            "By User",
            "admin/perf/waits_by_user_by_latency.sql",
            "administration.performance.wait.by_user",
        ),
        _BreakdownSpec(
            "By Host",
            "admin/perf/waits_by_host_by_latency.sql",
            "administration.performance.wait.by_host",
        ),
    ]

    def _fetch_grid(self, connection: object) -> GridData:
        return fetch_view(
            connection,  # type: ignore[arg-type]
            "admin/perf/waits_global_by_latency.sql",
            "administration.performance.waits",
        )

    def _open_detail(self, row: dict[str, str]) -> None:
        # The global view names the column `events`; the breakdowns key on it
        # as `event`.
        event = row.get("events", "")
        if not event:
            self.notify("No wait event for this row.", severity="warning")
            return
        self.app.push_screen(_BreakdownDetailScreen(f"Wait: {event}", (event,), self._BREAKDOWNS))


@help_topic("administration/performance-io", fallback="administration/performance")
class IoPerfView(PerfGridView):
    """Performance > I/O — file I/O hotspots with global I/O context."""

    BINDINGS = [*LiveTableView.LIVE_BINDINGS]

    id_prefix = "perf-io"
    copy_name = "Performance I/O"
    noun = "files"
    filter_placeholder = "Filter (file) — Enter to keep, Esc to clear"

    # These breakdowns are server-global (not per-file), shown as related I/O
    # context alongside the selected file.
    _BREAKDOWNS = [
        _BreakdownSpec(
            "I/O by Wait Type",
            "admin/perf/io_global_by_wait_by_latency.sql",
            "administration.performance.io.by_wait",
            keyed=False,
        ),
        _BreakdownSpec(
            "I/O by Thread",
            "admin/perf/io_by_thread_by_latency.sql",
            "administration.performance.io.by_thread",
            keyed=False,
        ),
    ]

    def _fetch_grid(self, connection: object) -> GridData:
        return fetch_view(
            connection,  # type: ignore[arg-type]
            "admin/perf/io_global_by_file_by_bytes.sql",
            "administration.performance.io",
        )

    def _open_detail(self, row: dict[str, str]) -> None:
        file = row.get("file", "")
        title = f"I/O: {file}" if file else "I/O context"
        # Global context breakdowns; params unused (keyed=False).
        self.app.push_screen(_BreakdownDetailScreen(title, (), self._BREAKDOWNS))


@help_topic("administration/performance-tables", fallback="administration/performance")
class TablesPerfView(PerfGridView):
    """Performance > Tables — per-table access stats with index/buffer drill-down."""

    BINDINGS = [*LiveTableView.LIVE_BINDINGS]

    id_prefix = "perf-tables"
    copy_name = "Performance Tables"
    noun = "tables"
    filter_placeholder = "Filter (schema, table) — Enter to keep, Esc to clear"

    _BREAKDOWNS = [
        _BreakdownSpec(
            "Indexes",
            "admin/perf/schema_index_statistics.sql",
            "administration.performance.table.indexes",
        ),
        _BreakdownSpec(
            "Buffer Pool",
            "admin/perf/schema_table_statistics_with_buffer.sql",
            "administration.performance.table.buffer",
        ),
    ]

    def _fetch_grid(self, connection: object) -> GridData:
        return fetch_view(
            connection,  # type: ignore[arg-type]
            "admin/perf/schema_table_statistics.sql",
            "administration.performance.tables",
        )

    def _open_detail(self, row: dict[str, str]) -> None:
        schema = row.get("table_schema", "")
        table = row.get("table_name", "")
        if not schema or not table:
            self.notify("No table for this row.", severity="warning")
            return
        self.app.push_screen(
            _BreakdownDetailScreen(f"{schema}.{table}", (schema, table), self._BREAKDOWNS)
        )


@help_topic("administration/performance-indexes", fallback="administration/performance")
class IndexesPerfView(PerfGridView):
    """Performance > Indexes — unused indexes, with redundant indexes as context."""

    BINDINGS = [*LiveTableView.LIVE_BINDINGS]

    id_prefix = "perf-indexes"
    copy_name = "Performance Indexes"
    noun = "unused indexes"
    filter_placeholder = "Filter (schema, table, index) — Enter to keep, Esc to clear"

    _BREAKDOWNS = [
        _BreakdownSpec(
            "Redundant Indexes",
            "admin/perf/schema_redundant_indexes.sql",
            "administration.performance.index.redundant",
            keyed=False,
        ),
    ]

    def _fetch_grid(self, connection: object) -> GridData:
        return fetch_view(
            connection,  # type: ignore[arg-type]
            "admin/perf/schema_unused_indexes.sql",
            "administration.performance.indexes",
        )

    def _open_detail(self, row: dict[str, str]) -> None:
        # Redundant indexes is a server-global list (with DROP statements),
        # shown as related index-housekeeping context.
        self.app.push_screen(_BreakdownDetailScreen("Redundant Indexes", (), self._BREAKDOWNS))


@help_topic("administration/performance-full-scans", fallback="administration/performance")
class FullScansView(TopQueriesView):
    """Performance > Full Scans — statements that scanned tables without an index.

    Shares Top Queries' digest drill-down (full text + sample, open in
    Workspace); only the summary view differs.
    """

    id_prefix = "perf-fullscans"
    copy_name = "Full Scans"
    noun = "statements"
    filter_placeholder = "Filter (query, db) — Enter to keep, Esc to clear"

    def _fetch_grid(self, connection: object) -> GridData:
        return fetch_view(
            connection,  # type: ignore[arg-type]
            "admin/perf/statements_with_full_table_scans.sql",
            "administration.performance.full_scans",
        )


@help_topic("administration/performance-memory", fallback="administration/performance")
class MemoryPerfView(PerfGridView):
    """Performance > Memory — current memory by allocation type, with context."""

    BINDINGS = [*LiveTableView.LIVE_BINDINGS]

    id_prefix = "perf-memory"
    copy_name = "Performance Memory"
    noun = "allocation types"
    filter_placeholder = "Filter (event) — Enter to keep, Esc to clear"

    # Global context breakdowns (not per-event): who holds memory right now.
    _BREAKDOWNS = [
        _BreakdownSpec(
            "By User",
            "admin/perf/memory_by_user_by_current_bytes.sql",
            "administration.performance.memory.by_user",
            keyed=False,
        ),
        _BreakdownSpec(
            "By Thread",
            "admin/perf/memory_by_thread_by_current_bytes.sql",
            "administration.performance.memory.by_thread",
            keyed=False,
        ),
    ]

    def _fetch_grid(self, connection: object) -> GridData:
        return fetch_view(
            connection,  # type: ignore[arg-type]
            "admin/perf/memory_global_by_current_bytes.sql",
            "administration.performance.memory",
        )

    def _open_detail(self, row: dict[str, str]) -> None:
        event = row.get("event_name", "")
        title = f"Memory: {event}" if event else "Memory context"
        self.app.push_screen(_BreakdownDetailScreen(title, (), self._BREAKDOWNS))


@help_topic("administration/performance", fallback="administration/panel")
class PerformanceView(Vertical):
    """Performance — sys-schema diagnostics, organized as a family of sub-tabs.

    Each sub-tab is a summary grid whose rows drill down into keyed breakdown
    views. Read-only; the sys schema and performance_schema must be available
    (absent/limited on MariaDB), and unavailable sub-tabs show a note.
    """

    DEFAULT_CSS = """
    PerformanceView {
        height: 1fr;
    }

    PerformanceView TabPane {
        padding: 0;
        height: 1fr;
    }
    """

    def compose(self) -> ComposeResult:
        """Build the Performance sub-tab layout."""
        with TabbedContent(id="perf-tabs"):
            with TabPane("Top Queries", id="perf-tab-topqueries"):
                yield TopQueriesView()
            with TabPane("Users", id="perf-tab-users"):
                yield UsersPerfView()
            with TabPane("Hosts", id="perf-tab-hosts"):
                yield HostsPerfView()
            with TabPane("Waits", id="perf-tab-waits"):
                yield WaitsPerfView()
            with TabPane("I/O", id="perf-tab-io"):
                yield IoPerfView()
            with TabPane("Tables", id="perf-tab-tables"):
                yield TablesPerfView()
            with TabPane("Indexes", id="perf-tab-indexes"):
                yield IndexesPerfView()
            with TabPane("Full Scans", id="perf-tab-fullscans"):
                yield FullScansView()
            with TabPane("Memory", id="perf-tab-memory"):
                yield MemoryPerfView()

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        """Load the newly activated sub-tab's grid, but only while visible.

        This fires during initial mount too (for the default sub-tab); loading
        then would query for a hidden tab, so we only act when the Performance
        tab is the active Administration tab.
        """
        event.stop()
        update = getattr(self.screen, "_update_wanted", None)
        if callable(update):
            update()
        if not _view_is_active_tab(self):
            return
        pane = event.tabbed_content.get_pane(event.tab)
        if pane is None:
            return
        for live in pane.walk_children(LiveTableView):
            live.refresh_data()

    def refresh_data(self) -> None:
        """Load the currently active sub-tab when the Performance tab is shown."""
        try:
            tabs = self.query_one("#perf-tabs", TabbedContent)
        except Exception:
            return
        active = tabs.active_pane
        if active is None:
            return
        for live in active.walk_children(LiveTableView):
            live.refresh_data()


@help_topic("administration/panel")
class AdministrationScreen(ModuleKeys, LoggedScreen, Screen[None]):
    """Administration — tabbed operational views (Process List, Variables, ...)."""

    BINDINGS = keymap.bindings(
        "administration",
        "nav.back",
        "nav.exit",
        "module.browser",
        "module.monitoring",
        "module.workspace",
        "module.connections",
    )

    CSS = """
    AdministrationScreen {
        overflow: hidden;
    }

    AdministrationScreen #admin-tabs {
        height: 1fr;
    }

    AdministrationScreen KeyFooter {
        dock: bottom;
    }

    AdministrationScreen TabPane {
        padding: 0;
        height: 1fr;
        overflow: hidden;
    }
    """

    _shown_once: bool = False

    def compose(self) -> ComposeResult:
        """Build the tabbed administration layout."""
        yield Header()
        yield StatusBar(id="status-bar")
        with TabbedContent(id="admin-tabs"):
            with TabPane("Process List", id="tab-processlist"):
                yield ProcessListView()
            with TabPane("Connections", id="tab-connections"):
                yield ConnectionsView()
            with TabPane("Transactions", id="tab-transactions"):
                yield TransactionsView()
            with TabPane("InnoDB Locks", id="tab-locks"):
                yield LocksView()
            with TabPane("Metadata Locks", id="tab-metadata-locks"):
                yield MetadataLocksView()
            with TabPane("InnoDB Status", id="tab-innodb-status"):
                yield InnoDbStatusView()
            with TabPane("Users", id="tab-users"):
                yield UsersView()
            with TabPane("Variables", id="tab-variables"):
                yield VariablesView()
            with TabPane("Status", id="tab-status"):
                yield StatusView()
            with TabPane("Replication", id="tab-replication"):
                yield ReplicationView()
            with TabPane("Performance", id="tab-performance"):
                yield PerformanceView()
        yield KeyFooter()

    def on_mount(self) -> None:
        """Sync the status bar on mount."""
        self._sync_status_bar()

    def on_screen_resume(self) -> None:
        """Sync status; load the shown tab if it has no data yet (cheap when loaded)."""
        self._sync_status_bar()
        self._update_wanted()
        # The first resume is the open: the tab handler loads the first tab. A later
        # resume loads a tab whose queued load was skipped while the screen was hidden.
        if self._shown_once:
            self.call_after_refresh(self._load_shown_tab)
        self._shown_once = True

    def on_screen_suspend(self) -> None:
        """Hidden: queued loads for this screen's views are skipped."""
        self._update_wanted(shown=False)

    def _update_wanted(self, shown: bool = True) -> None:
        """Mark which views are on a shown tab (read by the load workers)."""
        for view in self.query("LiveTableView, KeyValueView, ReplicationView, InnoDbStatusView"):
            view._wanted = shown and _shown_in_tabs(view)  # type: ignore[attr-defined]

    def _load_shown_tab(self) -> None:
        """Ask the views on the shown tab to load if they have no data yet."""
        try:
            tabs = self.query_one("#admin-tabs", TabbedContent)
        except Exception:
            return
        pane = tabs.active_pane
        if pane is not None:
            self._refresh_pane(pane)

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        """Refresh the newly activated tab's data (respects each view's policy)."""
        pane = event.tabbed_content.get_pane(event.tab)
        if pane is None:
            return
        log_tab_shown(self, "administration", pane.id or "-")
        self._update_wanted()
        self._refresh_pane(pane)

    def _refresh_pane(self, pane: Any) -> None:
        """Run the shown pane's views' ``refresh_data`` (each decides if it must load)."""
        # The Performance tab manages its own sub-tabs; refresh only its active
        # sub-tab (and don't also match its inner grids via walk_children).
        perf = list(pane.walk_children(PerformanceView))
        if perf:
            for pv in perf:
                pv.refresh_data()
            return
        for view in pane.walk_children(KeyValueView):
            view.refresh_data()
        for live in pane.walk_children(LiveTableView):
            live.refresh_data()
        for repl in pane.walk_children(ReplicationView):
            repl.refresh_data()
        for ist in pane.walk_children(InnoDbStatusView):
            ist.refresh_data()
        # Focus is intentionally left on the tab bar so arrow keys switch tabs;
        # the user presses Tab to move focus into the active tab's content
        # (matching the Object Browser). This applies to the Replication tab
        # too — it is not focused automatically on open.

    def _sync_status_bar(self) -> None:
        """Sync the status bar with the current connection state."""
        status = getattr(self.app, "connection_status", "")
        if status:
            self.query_one("#status-bar", StatusBar).status_text = status

    def action_reconnect(self) -> None:
        """Reconnect to the current profile (same action as in the browser)."""
        self.app.reconnect()  # type: ignore[attr-defined]

    def reload_after_reconnect(self) -> None:
        """Reload the visible tab's views after a successful reconnect.

        Only the active tab queries the server (and, for Performance, only its
        active sub-tab), matching the rest of Administration.
        """
        try:
            pane = self.query_one("#admin-tabs", TabbedContent).active_pane
        except Exception:
            return
        if pane is None:
            return
        scope = pane
        perf = list(pane.walk_children(PerformanceView))
        if perf:
            sub = perf[0].query_one("#perf-tabs", TabbedContent).active_pane
            if sub is None:
                return
            scope = sub
        for view in scope.walk_children():
            if isinstance(view, (LiveTableView, KeyValueView, ReplicationView, InnoDbStatusView)):
                view.action_refresh()
        self._sync_status_bar()

    def action_go_back(self) -> None:
        """Return to the object browser."""
        self.app.pop_screen()

    def action_quit(self) -> None:
        """Exit the application."""
        self.app.exit()
