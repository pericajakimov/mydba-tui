"""
SQL Workspace screen.

Provides the interactive SQL editor and execution workspace.
Results are displayed with timestamp and SQL for each block.
A session log file is maintained in ~/.config/mydba/logs/sessions/
and auto-deleted on clean exit unless explicitly saved.
"""

import os
import re
import time as _time
from datetime import datetime
from pathlib import Path
from typing import Any

from rich.markup import escape as rich_escape
from rich.text import Text
from textual.app import ComposeResult
from textual.containers import ScrollableContainer, Vertical
from textual.screen import Screen
from textual.widgets import Header, Input, Static, TextArea

from mydba_tui.connection.roles import ConnectionRole
from mydba_tui.logging import log_error, log_event, log_sql
from mydba_tui.logging.actions import log_export
from mydba_tui.logging.nav import LoggedScreen
from mydba_tui.renderers.table import S_BORDER as _S_BORDER
from mydba_tui.renderers.table import S_HEADER as _S_HEADER
from mydba_tui.renderers.table import format_cell as _format_cell
from mydba_tui.renderers.table import numeric_columns
from mydba_tui.renderers.table import styled_cell as _styled_cell
from mydba_tui.services.errors import classify
from mydba_tui.services.sql_loader import load_sql, tag_sql
from mydba_tui.ui import keymap
from mydba_tui.ui.background import BackgroundLoad
from mydba_tui.ui.errors import notify_failure, reconnect_hint
from mydba_tui.ui.navigation import go_to_module
from mydba_tui.ui.widgets import StatusBar
from mydba_tui.ui.widgets.action_menu import ActionMenu, MenuHeading, MenuItem
from mydba_tui.ui.widgets.help_modal import HelpModal
from mydba_tui.ui.widgets.key_footer import KeyFooter
from mydba_tui.ui.widgets.sql_editor import SQLEditor

_SESSIONS_DIR = Path.home() / ".config" / "mydba" / "logs" / "sessions"

# A "statement finished" toast must still be there when the user comes back, hours
# later, on whatever screen is open. Toasts disappear only on a timeout or a click, so
# this one gets a timeout of a week and the user dismisses it with Ctrl+N (any screen).
_STICKY_TOAST_SECONDS = 7 * 24 * 3600

# Display row limits (cycle through with Ctrl+R)
_ROW_LIMITS = [100, 500, 1000, 5000, 10000, 50000, 100000, 0]  # 0 = no limit
_ROW_LIMIT_LABELS = ["100", "500", "1K", "5K", "10K", "50K", "100K", "No limit"]


def _read_schema_objects(conn: Any, current_db: str) -> dict[str, list[str]]:
    """Read what autocomplete needs (runs on a worker thread, UI connection).

    Args:
        conn: The guarded connection.
        current_db: The user's session database; its tables, views, and routines
            are read too (empty: only the schema names).
    """
    cursor = conn.cursor(buffered=True)
    try:
        schemas = [str(r[0]) for r in _run_ac(cursor, load_sql("workspace/schema_names.sql"))]
        tables: list[str] = []
        views: list[str] = []
        procs: list[str] = []
        funcs: list[str] = []
        if current_db:
            sql = load_sql("workspace/objects_in_current_db.sql").replace(
                "{schema}", _sql_quote(current_db)
            )
            for r in _run_ac(cursor, sql):
                (tables if r[1] == "BASE TABLE" else views).append(str(r[0]))
            sql = load_sql("workspace/routines_in_current_db.sql").replace(
                "{schema}", _sql_quote(current_db)
            )
            for r in _run_ac(cursor, sql):
                (procs if r[1] == "PROCEDURE" else funcs).append(str(r[0]))
    finally:
        cursor.close()
    return {
        "schemas": schemas,
        "tables": tables,
        "views": views,
        "procedures": procs,
        "functions": funcs,
    }


def _read_schema_object_names(conn: Any, schema: str) -> list[str]:
    """Names of the objects in one schema (runs on a worker thread, UI connection)."""
    cursor = conn.cursor(buffered=True)
    try:
        sql = load_sql("workspace/objects_in_schema.sql").replace("{schema}", _sql_quote(schema))
        return [str(r[0]) for r in _run_ac(cursor, sql)]
    finally:
        cursor.close()


def _run_ac(cursor: Any, sql: str) -> list[Any]:
    """Run one autocomplete read, write it to the SQL log, and return its rows."""
    start = _time.perf_counter()
    cursor.execute(sql)
    rows: list[Any] = cursor.fetchall()
    log_sql(sql, _time.perf_counter() - start, "workspace.autocomplete")
    return rows


class WorkspaceScreen(LoggedScreen, Screen[None]):
    """SQL Workspace — interactive SQL editor and results viewer."""

    BINDINGS = keymap.bindings("workspace")

    CSS = """
    #workspace-layout {
        height: 1fr;
    }

    #sql-editor {
        height: 40%;
        min-height: 5;
        border-bottom: solid $panel-darken-1;
    }

    #results-panel {
        height: 60%;
        overflow-x: auto;
        overflow-y: auto;
    }
    #view-hint {
        display: none;
        height: 1;
        padding: 0 1;
        color: $text-muted;
        background: $panel;
    }
    #view-hint.visible {
        display: block;
    }
    #workspace-layout.view-editor #results-panel {
        display: none;
    }
    #workspace-layout.view-editor #sql-editor {
        height: 1fr;
        border-bottom: none;
    }
    #workspace-layout.view-results #sql-editor {
        display: none;
    }
    #workspace-layout.view-results #results-panel {
        height: 1fr;
    }

    .result-block {
        padding: 0 1;
        margin-bottom: 1;
    }

    .result-data {
        padding: 0 1;
        margin-bottom: 1;
    }

    .result-info {
        color: $text-muted;
        padding: 0 1;
    }
    """

    def __init__(self) -> None:
        """Initialize the workspace."""
        super().__init__()
        self._file_path: str = ""
        self._focus_on_editor: bool = True
        # Which part of the screen is on view: the split, or one part full screen.
        self._view_mode: str = "split"  # "split" | "editor" | "results"
        self._result_count: int = 0
        self._session_log_path: Path | None = None
        self._session_saved: bool = False
        self._row_limit_idx: int = 2  # Default: 1000
        self._results_store: list[tuple[list[str], list[Any]]] = []
        self._pending_query: str | None = None
        # Run state: a statement (or direct export) is running on the user's
        # session; F9 asks the server to cancel it.
        self._statement_running: bool = False
        self._cancel_requested: bool = False
        # Autocomplete data is read in the background (UI connection), never on a key press.
        self._ac_cache_load: BackgroundLoad[dict[str, list[str]]] = BackgroundLoad(
            self, "workspace.autocomplete"
        )
        self._ac_schema_load: BackgroundLoad[list[str]] = BackgroundLoad(
            self, "workspace.autocomplete.schema"
        )
        self._ac_failed_epoch: object | None = None
        self._batch_failed: int = 0
        self._batch_lost: bool = False
        self._run_started: float = 0.0
        self._left_notice_shown: bool = False

    def compose(self) -> ComposeResult:
        """Build the workspace layout."""
        yield Header()
        yield StatusBar(id="status-bar")
        yield Static("", id="view-hint")

        with Vertical(id="workspace-layout"):
            yield SQLEditor(id="sql-editor")
            yield ScrollableContainer(
                Static(
                    "[dim]F5 runs SQL, F6 explains, F2 more actions, F1 help.[/dim]",
                    classes="result-info",
                ),
                id="results-panel",
            )

        yield KeyFooter()

    def on_mount(self) -> None:
        """Focus the editor on mount and apply custom SQL theme."""
        from mydba_tui.ui.sql_theme import SQL_THEME, SQL_THEME_NAME

        self._sync_status_bar()
        sql_editor = self.query_one("#sql-editor", SQLEditor)
        editor = sql_editor.editor
        editor.register_theme(SQL_THEME)
        editor.theme = SQL_THEME_NAME
        editor.focus()

        # Apply any query queued before the screen was mounted.
        if self._pending_query is not None:
            pending, self._pending_query = self._pending_query, None
            self._apply_loaded_query(pending)

    def on_screen_resume(self) -> None:
        """Update status bar when returning to this screen."""
        self._sync_status_bar()
        # Apply any query queued while the screen was not active.
        if self._pending_query is not None:
            pending, self._pending_query = self._pending_query, None
            self._apply_loaded_query(pending)

    def on_text_area_changed(self, event: TextArea.Changed) -> None:
        """Trigger autocomplete on typing in the SQL editor."""
        if event.text_area.id != "sql-editor-inner":
            return
        # Skip if we just accepted a completion (prevents re-trigger loop)
        sql_editor = self.query_one("#sql-editor", SQLEditor)
        if sql_editor._skip_next_trigger:
            sql_editor._skip_next_trigger = False
            return
        self._trigger_autocomplete()

    def _sync_status_bar(self) -> None:
        """Sync status bar with current connection state."""
        status = getattr(self.app, "connection_status", "")
        if status:
            self.query_one("#status-bar", StatusBar).status_text = status

    # --- Session Log ---

    def _ensure_session_log(self) -> None:
        """Create the session log file on first execution."""
        if self._session_log_path is not None:
            return

        _SESSIONS_DIR.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self._session_log_path = _SESSIONS_DIR / f"session_{timestamp}.log"

        # Create with restricted permissions (owner only)
        fd = os.open(
            str(self._session_log_path),
            os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
            0o600,
        )
        os.close(fd)

        # Write header with connection info
        header_lines = [
            "# mydba session log",
            f"# Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        ]

        conn_status = getattr(self.app, "connection_status", "")
        if conn_status:
            # Strip Rich markup for plain text log
            from rich.text import Text

            plain_status = Text.from_markup(conn_status).plain
            header_lines.append(f"# Connection: {plain_status.strip()}")

        header_lines.append("")
        self._session_log_path.write_text("\n".join(header_lines) + "\n", encoding="utf-8")

    def _log_to_session(
        self,
        sql: str,
        result_text: str,
        duration: float,
    ) -> None:
        """Append an execution record with results to the session log."""
        if self._session_log_path is None:
            return

        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        entry = f"-- [{ts}] ({_format_duration(duration)})\n{sql};\n\n{result_text}\n\n"
        try:
            with open(self._session_log_path, "a", encoding="utf-8") as f:
                f.write(entry)
        except Exception:
            pass

    def _cleanup_session_log(self) -> None:
        """Delete the session log if it wasn't explicitly saved."""
        if self._session_log_path and not self._session_saved:
            try:
                self._session_log_path.unlink(missing_ok=True)
            except Exception:
                pass
            self._session_log_path = None

    def reset_for_new_connection(self) -> None:
        """Reset workspace state when switching to a different connection.

        Called when the active connection endpoint changes (a genuine profile
        switch, not a same-host reconnect). Rotates the session log and clears
        the editor and results so the new connection starts clean. A same-host
        reconnect deliberately does not call this, preserving the work session.
        """
        # Rotate the session log (delete unsaved, force a fresh one next time).
        self._cleanup_session_log()
        self._session_saved = False

        # Clear the editor.
        try:
            editor = self.query_one("#sql-editor", SQLEditor).editor
            editor.clear()
        except Exception:
            pass

        # Clear results and status.
        try:
            panel = self.query_one("#results-panel", ScrollableContainer)
            panel.remove_children()
            panel.mount(
                Static(
                    "[dim]F5 runs SQL, F6 explains, F2 more actions, F1 help.[/dim]",
                    classes="result-info",
                )
            )
        except Exception:
            pass
        self._result_count = 0
        self._results_store.clear()
        self._file_path = ""
        if self.is_mounted:
            self._sync_status_bar()

    def reload_after_reconnect(self) -> None:
        """Refresh workspace state after a reconnect to the same endpoint.

        The session log and editor are preserved; only the status bar is
        re-synced (metadata caches are rebuilt lazily on next autocomplete).
        """
        if self.is_mounted:
            self._sync_status_bar()

    def load_query(self, text: str) -> None:
        """Load SQL text into the editor.

        If the editor is empty, the text replaces its contents; otherwise the
        text is appended below the existing content (separated by a blank line)
        so work in progress is never lost. The editor is focused afterward so
        EXPLAIN/execute keys are immediately usable.

        Safe to call before the screen is mounted: the text is queued and
        applied once the editor exists (see on_mount).

        Args:
            text: The SQL text (optionally with leading comment metadata) to
                load.
        """
        if not self.is_mounted:
            # Screen not mounted yet — queue and apply in on_mount.
            self._pending_query = text
            return
        self._apply_loaded_query(text)

    def _apply_loaded_query(self, text: str) -> None:
        """Insert loaded query text into the editor (editor must exist)."""
        editor = self.query_one("#sql-editor", SQLEditor).editor
        existing = editor.text
        if existing.strip():
            separator = "\n\n" if not existing.endswith("\n") else "\n"
            # An edit, not ``editor.text = ...``: setting the text wipes the undo history.
            editor.insert(separator + text, editor.document.end)
        else:
            self._replace_all_text(editor, text)
        # Place the cursor at the end and focus so EXPLAIN/execute is ready.
        editor.move_cursor(editor.document.end)
        editor.focus()

    @staticmethod
    def _replace_all_text(editor: TextArea, text: str) -> None:
        """Replace the whole document as one undoable edit (cursor at the end).

        ``clear()`` then ``insert()`` is two undo steps and ``editor.text = ...``
        wipes the undo history; ``replace()`` over the whole document is neither.
        """
        editor.replace(text, (0, 0), editor.document.end, maintain_selection_offset=False)

    # --- Execution ---

    def action_execute(self) -> None:
        """Execute the selected text or entire editor contents."""
        sql = self._get_sql_to_execute()
        if not sql.strip():
            return
        self._ensure_session_log()
        self._run_in_worker(sql)

    def action_explain_menu(self) -> None:
        """Ask which EXPLAIN to run (F6): tree, JSON or analyze."""
        menu = ActionMenu(
            "Explain",
            [
                MenuItem("explain", "t", "Tree (EXPLAIN)"),
                MenuItem("explain_json", "j", "JSON (EXPLAIN FORMAT=JSON)"),
                MenuItem("explain_analyze", "a", "Analyze (EXPLAIN ANALYZE)"),
            ],
        )
        self.app.push_screen(menu, self._run_menu_action)

    def action_more_actions(self) -> None:
        """Open the menu of the less frequent actions (F2)."""
        limit = _ROW_LIMIT_LABELS[self._row_limit_idx]
        menu = ActionMenu(
            "More actions",
            [
                MenuItem("export_results", "e", "Export last result"),
                MenuItem("direct_export", "d", "Direct export (stream to file)"),
                MenuItem("clear_results", "l", "Clear results"),
                MenuItem("cycle_row_limit", "r", f"Row limit: {limit} (cycle)"),
                MenuItem("save_log", "g", "Save session log"),
                MenuItem("reconnect", "x", "Reconnect"),
                MenuHeading("Go to"),
                MenuItem("module:browser", "b", "Object Browser"),
                MenuItem("module:administration", "a", "Administration"),
                MenuItem("module:monitoring", "m", "Monitoring"),
                MenuItem("module:connections", "c", "Connections"),
            ],
        )
        self.app.push_screen(menu, self._run_menu_action)

    def _run_menu_action(self, choice: str | None) -> None:
        """Run what a menu picked (the menu has closed by now)."""
        if not choice:
            return
        if choice.startswith("module:"):
            module = choice.split(":", 1)[1]
            # Leave on the next refresh, so the menu is fully gone first.
            self.call_after_refresh(go_to_module, self.app, module)
            return
        getattr(self, f"action_{choice}")()

    def action_explain(self) -> None:
        """Run EXPLAIN on the selected text or editor contents."""
        sql = self._get_sql_to_execute()
        if not sql.strip():
            return
        self._ensure_session_log()
        self._run_in_worker(f"EXPLAIN {sql.strip().rstrip(';')}")

    def action_explain_json(self) -> None:
        """Run EXPLAIN FORMAT=JSON on the selected text or editor contents."""
        sql = self._get_sql_to_execute()
        if not sql.strip():
            return
        self._ensure_session_log()
        self._run_in_worker(f"EXPLAIN FORMAT=JSON {sql.strip().rstrip(';')}")

    def action_explain_analyze(self) -> None:
        """Run EXPLAIN ANALYZE on the selected text or editor contents."""
        sql = self._get_sql_to_execute()
        if not sql.strip():
            return
        self._ensure_session_log()
        self._run_in_worker(f"EXPLAIN ANALYZE {sql.strip().rstrip(';')}")

    def _get_sql_to_execute(self) -> str:
        """Get SQL text: selected text if any, otherwise full editor contents."""
        editor = self.query_one("#sql-editor", SQLEditor).editor
        selected = editor.selected_text
        if selected and selected.strip():
            return selected
        return editor.text

    def _run_in_worker(self, sql: str) -> None:
        """Run SQL execution in a background thread to keep UI responsive."""
        if not self._begin_run():
            return
        self._append_status("Executing...")
        self.run_worker(
            lambda: self._execute_in_thread(sql),
            name="sql_exec",
            exclusive=True,
            thread=True,
        )

    # --- Run state, cancel, and finish notification ---

    def _begin_run(self) -> bool:
        """Mark a statement as running. False (with a message) if one already is."""
        if self._statement_running:
            self.notify(
                "A statement is already running. Press F9 to cancel it.",
                severity="warning",
            )
            return False
        self._statement_running = True
        self._cancel_requested = False
        self._batch_failed = 0
        self._batch_lost = False
        self._left_notice_shown = False
        self._run_started = _time.perf_counter()
        return True

    def on_screen_suspend(self) -> None:
        """The user left the Workspace: say a running statement keeps running."""
        if self._statement_running and not self._left_notice_shown:
            # The new screen is not on the stack yet; look once things settled.
            self.call_later(self._announce_left_while_running)

    def _announce_left_while_running(self) -> None:
        """Tell the user, once per run, that the statement continues in the background."""
        if not self._statement_running or self._left_notice_shown:
            return
        current = self.app.screen
        # Opening this screen's own dialogs (export format, file prompt) is not leaving.
        if current is self or isinstance(
            current, _ExportFormatScreen | _FilePromptScreen | ActionMenu | HelpModal
        ):
            return
        self._left_notice_shown = True
        self.app.notify(
            "A statement is still running in the SQL Workspace. It keeps running while you "
            "use other screens, and you will get a message here when it is done, wherever "
            "you are.",
            title="SQL Workspace",
            severity="information",
            timeout=15,
        )

    def _finish_run(self) -> None:
        """A run ended (UI thread): reset the flags and tell the user if they left."""
        was_cancelled = self._cancel_requested
        failed = self._batch_failed
        self._statement_running = False
        self._cancel_requested = False
        on_screen = getattr(self.app, "screen", self) is self
        results_hidden = on_screen and self._view_mode == "editor"
        if on_screen and not results_hidden:
            return
        seconds = _time.perf_counter() - self._run_started
        took = _format_duration(seconds)
        # These stay until dismissed (Ctrl+N), so they are still there on return.
        dismiss = "\n(Press Ctrl+N to dismiss.)"
        where = "Press F8 to see them." if results_hidden else "Results are in the Workspace."
        details = "Press F8 for details." if results_hidden else "See the Workspace for details."
        if was_cancelled:
            self.app.notify(
                f"Statement cancelled after {took}.{dismiss}",
                title="SQL Workspace",
                severity="warning",
                timeout=_STICKY_TOAST_SECONDS,
            )
        elif failed:
            self.app.notify(
                f"Statement failed after {took}. {details}{dismiss}",
                title="SQL Workspace",
                severity="error",
                timeout=_STICKY_TOAST_SECONDS,
            )
        else:
            self.app.notify(
                f"Statement finished after {took}. {where}{dismiss}",
                title="SQL Workspace",
                severity="information",
                timeout=_STICKY_TOAST_SECONDS,
            )

    def action_cancel_statement(self) -> None:
        """Cancel the running statement (F9).

        Sends ``KILL QUERY <workspace session id>`` from the UI connection, so the
        user's session is untouched except for the running statement. In
        single-connection mode (no UI connection) a short-lived control connection
        sends it, like the ``mysql`` client does.
        """
        if not self._statement_running:
            self.notify("No statement is running.")
            return
        if self._cancel_requested:
            self.notify("Cancel already requested.")
            return
        workspace = getattr(self.app, "workspace_connection", None)
        session_id = getattr(workspace, "session_id", 0)
        if not session_id:
            self.notify("Cannot cancel: the session ID is unknown.", severity="warning")
            return
        self._cancel_requested = True
        log_event("Cancel requested: session=%s", session_id)
        cset = getattr(self.app, "connections", None)
        ui = getattr(cset, "ui", None)
        if ui is not None:
            try:
                self._send_kill_query(ui, session_id)
                self.notify("Cancelling the statement ...")
                return
            except Exception as exc:
                log_error(classify(exc, "workspace.cancel"), exc)
        # No UI connection (single-connection mode), or it failed: control connection.
        self.run_worker(
            lambda: self._cancel_with_control_connection(session_id),
            name="cancel",
            thread=True,
        )

    @staticmethod
    def _send_kill_query(connection_result: Any, session_id: int) -> None:
        """Run ``KILL QUERY`` for the user's session on the given connection."""
        from mydba_tui.services.processlist import kill_session

        with connection_result.guard.hold():
            kill_session(
                connection_result.connection,
                session_id,
                query_only=True,
                source="workspace.cancel",
            )

    def _cancel_with_control_connection(self, session_id: int) -> None:
        """Open a short-lived connection just for the ``KILL QUERY`` (worker thread)."""
        cset = getattr(self.app, "connections", None)
        control = None
        try:
            if cset is None:
                raise RuntimeError("not connected")
            control = cset.open_role(ConnectionRole.UI)
            self._send_kill_query(control, session_id)
        except Exception as exc:
            self._cancel_requested = False
            log_error(classify(exc, "workspace.cancel"), exc)
            self.app.call_from_thread(
                self.notify,
                "Cannot cancel: the server accepts no extra connection for this account. "
                "Wait for the statement to finish, or kill it from another client.",
                severity="error",
                timeout=12,
            )
        else:
            self.app.call_from_thread(self.notify, "Cancelling the statement ...")
        finally:
            if control is not None:
                try:
                    control.close()
                except Exception:
                    pass

    def _execute_in_thread(self, sql: str) -> None:
        """Execute SQL statements (runs in background thread)."""
        from mydba_tui.connection import ConnectionResult

        try:
            conn_result = getattr(self.app, "workspace_connection", None)
            if conn_result is None or not isinstance(conn_result, ConnectionResult):
                self.app.call_from_thread(self._remove_status)
                self.app.call_from_thread(self._append_error, "Not connected to a database.")
                return

            # Split into individual statements (handles ; and \G)
            statements = self._split_statements(sql)
            # Own the Workspace connection for the whole batch. In single-connection
            # mode the UI thread shares it and gets "connection busy" instead of
            # using it concurrently, which crashes the C driver.
            with conn_result.guard.hold():
                self._execute_statements(conn_result, statements)
        finally:
            self.app.call_from_thread(self._finish_run)

    def _execute_statements(self, conn_result: Any, statements: list[tuple[str, bool]]) -> None:
        """Run the split statements sequentially on the user's session."""
        from mydba_tui.logging import log_sql
        from mydba_tui.workspace.session_state import database_effect

        # The session's database is tracked from the statements that ran, so a
        # run sends no extra SELECT DATABASE() unless a statement could have
        # changed it in a way the client cannot tell (docs/16, SQL Round Trips).
        info = getattr(self.app, "server_info", None)
        lower_case_names = int(getattr(info, "lower_case_names", 0) or 0)
        database = str(getattr(self.app, "workspace_database", "") or "")
        database_known = True

        for stmt, vertical in statements:
            stmt = stmt.strip()
            if not stmt:
                continue
            if self._cancel_requested:
                break  # the user cancelled: skip the rest of the batch

            self.app.call_from_thread(self._update_status, f"Executing: {stmt[:60]}...")

            start = _time.perf_counter()
            try:
                cursor = conn_result.connection.cursor(buffered=True)
                cursor.execute(stmt)

                duration = _time.perf_counter() - start
                log_sql(stmt, duration, "workspace")

                effect = database_effect(stmt, lower_case_names)
                if effect.kind == "set":
                    database = effect.database
                elif effect.kind == "unknown":
                    database_known = False

                if cursor.description:
                    col_names = [desc[0] for desc in cursor.description]

                    self.app.call_from_thread(self._update_status, "Fetching results...")

                    # Fetch ALL rows (stored for potential export)
                    rows = cursor.fetchall()
                    cursor.close()

                    total_rows = len(rows)
                    self.app.call_from_thread(
                        self._update_status,
                        f"Rendering {total_rows:,} rows...",
                    )

                    # Store full result set for export
                    self._results_store.append((col_names, rows))

                    # Determine display limit
                    limit = _ROW_LIMITS[self._row_limit_idx]
                    if limit > 0 and total_rows > limit:
                        display_rows = rows[:limit]
                        truncated = True
                    else:
                        display_rows = rows
                        truncated = False

                    self.app.call_from_thread(self._remove_status)
                    self.app.call_from_thread(
                        self._append_result_set,
                        stmt,
                        col_names,
                        display_rows,
                        duration,
                        vertical,
                        truncated,
                        total_rows,
                    )
                else:
                    affected = cursor.rowcount
                    cursor.close()
                    summary = f"{affected} row(s) affected"

                    self.app.call_from_thread(self._remove_status)
                    self.app.call_from_thread(self._append_info, stmt, summary, duration)
                    self._log_to_session(stmt, summary, duration)

            except Exception as e:
                duration = _time.perf_counter() - start
                log_sql(stmt, duration, "workspace.error")
                self.app.call_from_thread(self._remove_status)
                self._report_exec_error(e, stmt, "workspace.execute")
                self._log_to_session(stmt, f"ERROR: {e}", duration)

        # Autocomplete runs on the UI connection and follows this value. Ask the
        # server only when a statement could have changed it unknowably.
        if self._batch_lost:
            return
        if database_known:
            self.app.call_from_thread(self._set_workspace_database, database)
        else:
            self._read_workspace_database(conn_result)

    def _read_workspace_database(self, conn_result: Any) -> None:
        """Read the session's current database (still holding the connection)."""
        from mydba_tui.logging import log_sql

        sql = tag_sql("SELECT DATABASE()")
        start = _time.perf_counter()
        try:
            cursor = conn_result.connection.cursor()
            try:
                cursor.execute(sql)
                row = cursor.fetchone()
            finally:
                cursor.close()
        except Exception:
            return  # best effort: autocomplete keeps the previous database
        log_sql(sql, _time.perf_counter() - start, "workspace.session")
        database = str(row[0]) if row and row[0] else ""
        self.app.call_from_thread(self._set_workspace_database, database)

    def _set_workspace_database(self, database: str) -> None:
        """Remember the session's database; reload autocomplete when it changed."""
        if database == getattr(self.app, "workspace_database", ""):
            return
        self.app.workspace_database = database  # type: ignore[attr-defined]
        invalidate = getattr(self.app, "_invalidate_metadata_caches", None)
        if callable(invalidate):
            invalidate()

    def _split_statements(self, sql: str) -> list[tuple[str, bool]]:
        r"""Split SQL text into individual statements.

        Handles both ; and \G as terminators.
        Returns list of (statement, vertical_output) tuples.
        """
        results: list[tuple[str, bool]] = []
        parts = re.split(r"(;|\\G)", sql)

        current = ""
        for part in parts:
            if part == ";":
                if current.strip():
                    results.append((current.strip(), False))
                current = ""
            elif part == "\\G":
                if current.strip():
                    results.append((current.strip(), True))
                current = ""
            else:
                current += part

        # Handle trailing statement without terminator
        if current.strip():
            results.append((current.strip(), False))

        return results

    # --- Status Indicator ---

    def _append_status(self, message: str) -> None:
        """Show a status message at the bottom of results."""
        panel = self.query_one("#results-panel", ScrollableContainer)
        panel.mount(Static(f"[bold yellow]⏳ {message}[/bold yellow]", id="exec-status"))
        panel.scroll_end()

    def _update_status(self, message: str) -> None:
        """Update the status message."""
        try:
            status = self.query_one("#exec-status", Static)
            status.update(f"[bold yellow]⏳ {message}[/bold yellow]")
        except Exception:
            pass

    def _remove_status(self) -> None:
        """Remove the status indicator."""
        try:
            self.query_one("#exec-status", Static).remove()
        except Exception:
            pass

    # --- Result Display ---

    def _append_result_set(
        self,
        sql: str,
        col_names: list[str],
        rows: list[Any],
        duration: float,
        vertical: bool = False,
        truncated: bool = False,
        total_rows: int = 0,
    ) -> None:
        """Append a result set to the results panel."""
        self._result_count += 1
        panel = self.query_one("#results-panel", ScrollableContainer)

        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        displayed = len(rows)
        if truncated:
            limit_label = _ROW_LIMIT_LABELS[self._row_limit_idx]
            row_label = (
                f"{displayed:,} of {total_rows:,} rows shown"
                f" (display limit: {limit_label}, Ctrl+R to change)"
            )
        else:
            row_label = f"{displayed:,} row{'s' if displayed != 1 else ''}"
        summary = f"{row_label} ({_format_duration(duration)})"

        # Header (with markup): timestamp + SQL
        header_lines: list[str] = []
        header_lines.append(f"[bold]── {ts} ──[/bold]")
        header_lines.append(f"[dim]{rich_escape(sql.rstrip(';'))};[/dim]")

        panel.mount(Static("\n".join(header_lines), classes="result-block"))

        # Data (colored Rich Text)
        data_lines: list[str] = []
        if not rows:
            panel.mount(Static("[dim]Empty set.[/dim]", classes="result-block"))
        elif vertical:
            # Vertical output (\G style) — colored
            data_text = _build_vertical_text(col_names, rows)
            data_widget = Static(data_text, classes="result-data")
            panel.mount(data_widget)
            # Plain text for log
            data_lines = _build_vertical_plain(col_names, rows)
        else:
            # Tabular output — colored
            result_format = getattr(getattr(self.app, "settings", None), "result_format", "mysql")
            data_text = _build_table_text(col_names, rows, result_format)
            data_widget = Static(data_text, classes="result-data")
            data_widget.styles.width = "auto"
            panel.mount(data_widget)
            # Plain text for log
            data_lines = _build_table_plain(col_names, rows, result_format)

        # Summary AFTER results
        panel.mount(Static(f"[bold]{summary}[/bold]\n", classes="result-block"))

        panel.scroll_end()

        # Log to session file — mirrors displayed output
        self._log_result_to_session(sql, data_lines, summary, duration)

    def _log_result_to_session(
        self,
        sql: str,
        data_lines: list[str],
        summary: str,
        duration: float,
    ) -> None:
        """Log a result set to the session file — mirrors the displayed output."""
        if self._session_log_path is None:
            return

        result_text = "\n".join(data_lines) + f"\n\n{summary}"
        self._log_to_session(sql, result_text, duration)

    def _append_info(self, sql: str, message: str, duration: float) -> None:
        """Append an info message (DML result) to the results panel."""
        self._result_count += 1
        panel = self.query_one("#results-panel", ScrollableContainer)

        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        content = (
            f"[bold]── {ts} ──[/bold]\n"
            f"[dim]{rich_escape(sql.rstrip(';'))};[/dim]\n\n"
            f"[bold]{message} ({_format_duration(duration)})[/bold]\n"
        )
        panel.mount(Static(content, classes="result-block"))
        panel.scroll_end()

    def _report_exec_error(self, exc: BaseException, sql: str, source: str) -> None:
        """Show a failed statement; runs on the worker thread.

        The server's message is shown exactly as before. Errors that come from
        the user's own statement (syntax errors, constraint violations) are
        results, not application faults: they are in the SQL log and are not
        written to the application log. A lost connection is different: it
        marks the app (status bar) and adds a reconnect hint line. Anything that
        is not a server error is logged with its traceback.
        """
        from mysql.connector import errors as mysql_errors

        err = classify(exc, source)
        hint = ""
        if getattr(self, "_cancel_requested", False) and err.errno == 1317:
            # The user pressed F9: this is the cancelled statement, not a failure.
            self.app.call_from_thread(self._append_info, sql, "Statement cancelled", 0.0)
            return
        if hasattr(self, "_batch_failed"):
            self._batch_failed += 1
        if err.is_connection_lost:
            log_error(err, exc)
            if hasattr(self, "_batch_lost"):
                self._batch_lost = True
            self.app.call_from_thread(
                self.app.mark_connection_lost,  # type: ignore[attr-defined]
                err,
                ConnectionRole.WORKSPACE,
            )
            hint = reconnect_hint(self)
        elif not isinstance(exc, mysql_errors.Error):
            log_error(err, exc)
        self.app.call_from_thread(self._append_error, str(exc), sql, hint)

    def _append_error(self, error: str, sql: str = "", hint: str = "") -> None:
        """Append an error message to the results panel.

        Args:
            error: The server message, shown unchanged.
            sql: The statement that failed (optional).
            hint: An extra dim line, for example how to reconnect (optional).
        """
        self._result_count += 1
        panel = self.query_one("#results-panel", ScrollableContainer)

        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        lines: list[str] = [f"[bold]── {ts} ──[/bold]"]
        if sql:
            lines.append(f"[dim]{rich_escape(sql.rstrip(';'))};[/dim]")
            lines.append("")
        lines.append(f"[bold red]ERROR:[/bold red] [red]{rich_escape(error)}[/red]")
        if hint:
            lines.append(f"[dim]  → {rich_escape(hint)}[/dim]")
        lines.append("")

        panel.mount(Static("\n".join(lines), classes="result-block"))
        panel.scroll_end()

    # --- File Operations ---

    def action_save_file(self) -> None:
        """Save editor contents to a file."""
        editor = self.query_one("#sql-editor", SQLEditor).editor
        text = editor.text

        if not text.strip():
            self.notify("Nothing to save.", severity="warning")
            return

        if self._file_path:
            try:
                Path(self._file_path).write_text(text, encoding="utf-8")
                self.notify(f"Saved to {self._file_path}")
            except Exception as e:
                notify_failure(self, "Save failed", e, "workspace.save")
        else:
            self.app.push_screen(
                _FilePromptScreen("Save as:", self._do_save),
            )

    def _do_save(self, path: str) -> None:
        """Perform the save operation."""
        if not path:
            return
        editor = self.query_one("#sql-editor", SQLEditor).editor
        try:
            Path(path).write_text(editor.text, encoding="utf-8")
            self._file_path = path
            self.notify(f"Saved to {path}")
        except Exception as e:
            notify_failure(self, "Save failed", e, "workspace.save")

    def action_load_file(self) -> None:
        """Load a SQL file into the editor."""
        self.app.push_screen(
            _FilePromptScreen("Open file:", self._do_load),
        )

    def _do_load(self, path: str) -> None:
        """Perform the load operation."""
        if not path:
            return
        try:
            text = Path(path).read_text(encoding="utf-8")
            editor = self.query_one("#sql-editor", SQLEditor).editor
            self._replace_all_text(editor, text)
            self._file_path = path
            self.notify(f"Loaded {path}")
        except Exception as e:
            notify_failure(self, "Load failed", e, "workspace.load")

    # --- Focus, Clear, and Exit ---

    def action_switch_focus(self) -> None:
        """Switch focus between the editor and the results (F4).

        In a full-screen view it restores the split and focuses the other part.
        """
        if self._view_mode == "editor":
            self._set_view("split", focus_editor=False)
        elif self._view_mode == "results":
            self._set_view("split", focus_editor=True)
        else:
            self._focus_part(editor=not self._focus_on_editor)

    def action_view_editor(self) -> None:
        """Editor full screen, or back to the split (F7)."""
        self._set_view("split" if self._view_mode == "editor" else "editor", focus_editor=True)

    def action_view_results(self) -> None:
        """Results full screen, or back to the split (F8)."""
        self._set_view("split" if self._view_mode == "results" else "results", focus_editor=False)

    def _focus_part(self, *, editor: bool) -> None:
        """Move focus to the editor or the results panel."""
        self._focus_on_editor = editor
        if editor:
            self.query_one("#sql-editor", SQLEditor).editor.focus()
        else:
            self.query_one("#results-panel", ScrollableContainer).focus()

    def _set_view(self, mode: str, *, focus_editor: bool) -> None:
        """Show the split or one part full screen, and focus a part.

        The hidden part stays mounted, so the editor text, its undo history and
        the results are untouched.
        """
        self._view_mode = mode
        layout = self.query_one("#workspace-layout", Vertical)
        layout.set_class(mode == "editor", "view-editor")
        layout.set_class(mode == "results", "view-results")
        hint = self.query_one("#view-hint", Static)
        hint.set_class(mode != "split", "visible")
        if mode == "editor":
            hint.update("Editor full screen.  F7 restores the split, F8 shows the results.")
        elif mode == "results":
            hint.update("Results full screen.  F8 restores the split, F7 shows the editor.")
        self.query_one("#sql-editor", SQLEditor).hide_completions()
        self._focus_part(editor=focus_editor)

    def action_clear_results(self) -> None:
        """Clear all results from the results panel."""
        panel = self.query_one("#results-panel", ScrollableContainer)
        panel.remove_children()
        panel.mount(Static("[dim]Results cleared.[/dim]", classes="result-info"))
        self._result_count = 0
        self._results_store.clear()

    def action_export_results(self) -> None:
        """Export the last result set to a file."""
        if not self._results_store:
            self.notify("No results to export.", severity="warning")
            return

        # Show format selection
        self.app.push_screen(
            _ExportFormatScreen(self._do_export),
        )

    def _do_export(self, fmt: str) -> None:
        """Handle format selection — prompt for file path."""
        if not fmt:
            return
        self._export_format = fmt
        self.app.push_screen(
            _FilePromptScreen(
                f"Export as {fmt.upper()} — save to:",
                self._do_export_to_file,
            ),
        )

    def _do_export_to_file(self, path_str: str) -> None:
        """Perform the actual export to the given path."""
        if not path_str:
            return

        from mydba_tui.exporters import EXPORTERS, export_result_set

        fmt = getattr(self, "_export_format", "csv")
        exporter_cls = EXPORTERS.get(fmt)
        if not exporter_cls:
            self.notify(f"Unknown format: {fmt}", severity="error")
            return

        path = Path(path_str)

        # Get the last result set
        col_names, rows = self._results_store[-1]

        started = _time.perf_counter()
        try:
            exporter = exporter_cls()
            count = export_result_set(col_names, rows, path, exporter)
            self.notify(f"Exported {count:,} rows to {path}")
            log_export(
                fmt=fmt,
                rows=count,
                ms=(_time.perf_counter() - started) * 1000,
                path=path,
                result="ok",
            )
        except FileExistsError:
            self.notify(
                f"File already exists: {path}. Choose another name.",
                severity="error",
            )
            log_export(fmt=fmt, rows=None, ms=0, path=path, result="error")
        except Exception as e:
            notify_failure(self, "Export failed", e, "workspace.export")
            log_export(
                fmt=fmt,
                rows=None,
                ms=(_time.perf_counter() - started) * 1000,
                path=path,
                result="error",
            )

    # --- Direct Export (stream to file) ---

    def action_direct_export(self) -> None:
        """Execute query and stream results directly to a file."""
        sql = self._get_sql_to_execute()
        if not sql.strip():
            self.notify("No SQL to export.", severity="warning")
            return
        self._ensure_session_log()
        self._direct_export_sql = sql
        self.app.push_screen(
            _ExportFormatScreen(self._do_direct_export_format),
        )

    def _do_direct_export_format(self, fmt: str) -> None:
        """Handle format selection for direct export."""
        if not fmt:
            return
        self._direct_export_format = fmt
        self.app.push_screen(
            _FilePromptScreen(
                f"Direct export as {fmt.upper()} — save to:",
                self._do_direct_export_to_file,
            ),
        )

    def _do_direct_export_to_file(self, path_str: str) -> None:
        """Execute and stream results directly to file."""
        if not path_str:
            return

        path = Path(path_str)
        if path.exists():
            self.notify(
                f"File already exists: {path}. Choose another name.",
                severity="error",
            )
            return

        sql = getattr(self, "_direct_export_sql", "")
        fmt = getattr(self, "_direct_export_format", "csv")

        if not self._begin_run():
            return
        self._append_status("Direct export: executing...")
        self.run_worker(
            lambda: self._direct_export_thread(sql, path, fmt),
            name="direct_export",
            exclusive=True,
            thread=True,
        )

    def _direct_export_thread(self, sql: str, path: Path, fmt: str) -> None:
        """Execute query and stream rows to file (runs in thread).

        Holds the shared connection for the whole export: rows are read from an
        unbuffered cursor after ``execute`` returns, so no other thread may use
        the connection until the stream is finished.
        """
        from mydba_tui.connection import ConnectionResult

        try:
            conn_result = getattr(self.app, "workspace_connection", None)
            if isinstance(conn_result, ConnectionResult):
                with conn_result.guard.hold():
                    self._direct_export_locked(sql, path, fmt)
            else:
                self._direct_export_locked(sql, path, fmt)
        finally:
            self.app.call_from_thread(self._finish_run)

    def _direct_export_locked(self, sql: str, path: Path, fmt: str) -> None:
        """Body of the direct export (the caller holds the connection)."""
        from mydba_tui.connection import ConnectionResult
        from mydba_tui.exporters import EXPORTERS
        from mydba_tui.logging import log_sql

        conn_result = getattr(self.app, "workspace_connection", None)
        if conn_result is None or not isinstance(conn_result, ConnectionResult):
            self.app.call_from_thread(self._remove_status)
            self.app.call_from_thread(self._append_error, "Not connected to a database.")
            return

        exporter_cls = EXPORTERS.get(fmt)
        if not exporter_cls:
            self.app.call_from_thread(self._remove_status)
            self.app.call_from_thread(self._append_error, f"Unknown format: {fmt}")
            return

        start = _time.perf_counter()
        try:
            # Use unbuffered cursor for streaming
            cursor = conn_result.connection.cursor(buffered=False)
            cursor.execute(sql)

            duration_exec = _time.perf_counter() - start
            log_sql(sql, duration_exec, "workspace.direct_export")

            if not cursor.description:
                cursor.close()
                self.app.call_from_thread(self._remove_status)
                self.app.call_from_thread(
                    self._append_error,
                    "Query did not return a result set.",
                    sql,
                )
                return

            col_names = [desc[0] for desc in cursor.description]
            exporter = exporter_cls()

            path.parent.mkdir(parents=True, exist_ok=True)
            row_count = 0

            with path.open("w", encoding="utf-8", newline="") as f:
                exporter.initialize(f, col_names)

                for row in cursor:  # type: ignore[union-attr]
                    exporter.write_row(row)
                    row_count += 1
                    if row_count % 10000 == 0:
                        self.app.call_from_thread(
                            self._update_status,
                            f"Exporting: {row_count:,} rows...",
                        )

                exporter.finalize()

            cursor.close()
            duration_total = _time.perf_counter() - start

            self.app.call_from_thread(self._remove_status)

            from rich.markup import escape as rich_escape

            ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            msg = (
                f"[bold]── {ts} ──[/bold]\n"
                f"[dim]{rich_escape(sql.rstrip(';'))};[/dim]\n\n"
                f"[bold]Direct export complete:[/bold]\n"
                f"  Rows: {row_count:,}\n"
                f"  Format: {exporter_cls.name}\n"
                f"  File: {path}\n"
                f"  Duration: {_format_duration(duration_total)}\n"
            )
            self.app.call_from_thread(self._append_direct_export_result, msg)

            # Log to session
            log_text = (
                f"Direct export: {row_count:,} rows to {path}\n"
                f"Format: {exporter_cls.name}\n"
                f"Duration: {_format_duration(duration_total)}"
            )
            self._log_to_session(sql, log_text, duration_total)
            log_export(
                fmt=fmt,
                rows=row_count,
                ms=duration_total * 1000,
                path=path,
                result="ok",
            )

        except Exception as e:
            self.app.call_from_thread(self._remove_status)
            self._report_exec_error(e, sql, "workspace.direct_export")
            log_export(
                fmt=fmt,
                rows=None,
                ms=(_time.perf_counter() - start) * 1000,
                path=path,
                result="error",
            )

    def _append_direct_export_result(self, msg: str) -> None:
        """Show direct export result in the results panel."""
        panel = self.query_one("#results-panel", ScrollableContainer)
        panel.mount(Static(msg, classes="result-block"))
        panel.scroll_end()

    def action_cycle_row_limit(self) -> None:
        """Cycle through row display limits."""
        self._row_limit_idx = (self._row_limit_idx + 1) % len(_ROW_LIMITS)
        label = _ROW_LIMIT_LABELS[self._row_limit_idx]
        self.notify(f"Row display limit: {label}")

    def action_save_log(self) -> None:
        """Save session log to a user-chosen location."""
        if not self._session_log_path or not self._session_log_path.exists():
            self.notify("No session log to save.", severity="warning")
            return

        self.app.push_screen(
            _FilePromptScreen("Save log as:", self._do_save_log),
        )

    def _do_save_log(self, path: str) -> None:
        """Move session log to user-chosen path and continue writing there."""
        if not path:
            return
        try:
            import shutil

            shutil.move(str(self._session_log_path), path)
            self._session_log_path = Path(path)
            self._session_saved = True
            self.notify(f"Log moved to {path}")
        except Exception as e:
            notify_failure(self, "Save log failed", e, "workspace.save_log")

    def action_format_sql(self) -> None:
        """Format SQL in the editor using sqlglot (MySQL dialect).

        Formats selected text if any, otherwise formats entire editor contents.
        Version comments (``/*!80000 ... */``), hints (``/*+ ... */``) and
        partition clauses are handled by ``workspace.formatting``. Applies
        configurable post-processing rules from settings.
        """
        from mydba_tui.workspace.formatting import format_sql_text

        editor = self.query_one("#sql-editor", SQLEditor).editor
        selected = editor.selected_text
        has_selection = bool(selected and selected.strip())
        sql = selected if has_selection else editor.text

        if not sql.strip():
            return

        try:
            rules = getattr(getattr(self.app, "settings", None), "format_rules", None)
            outcome = format_sql_text(sql, rules)
            result = outcome.text

            if has_selection:
                # Replace only the selected text
                start, end = editor.selection
                if start > end:
                    start, end = end, start
                editor.replace(result, start, end)
            else:
                # Replace all content
                self._replace_all_text(editor, result)

            if outcome.left_as_written:
                self.notify(
                    f"SQL formatted. {outcome.left_as_written} statement(s) left as written "
                    f"(not readable by the formatter): {outcome.first_reason}",
                    severity="warning",
                )
            else:
                self.notify("SQL formatted.")
        except Exception as e:
            notify_failure(self, "Format failed", e, "workspace.format")

    def _trigger_autocomplete(self) -> None:
        """Show SQL autocomplete suggestions at the cursor."""
        from mydba_tui.ui.mysql_autocomplete import (
            get_completions,
            get_completions_after_dot,
        )

        sql_editor = self.query_one("#sql-editor", SQLEditor)
        editor = sql_editor.editor

        # Get the current word being typed
        cursor_row, cursor_col = editor.cursor_location
        line = str(editor.get_line(cursor_row))
        text_before = line[:cursor_col]

        # Detect dot completion (schema.object or table.column)
        dot_match = _DOT_PATTERN.search(text_before)
        prefix = ""
        if dot_match:
            name_before_dot = dot_match.group(1)
            prefix_after_dot = dot_match.group(2) or ""

            # First check if it's a schema name → suggest objects from that schema
            schema_objects = self._get_schema_objects_cache()
            schemas = (schema_objects or {}).get("schemas", [])
            if name_before_dot in schemas or name_before_dot.lower() in [
                s.lower() for s in schemas
            ]:
                # It's schema.object completion
                objects = self._get_schema_objects_for(name_before_dot)
                upper_prefix = prefix_after_dot.upper()
                from mydba_tui.ui.mysql_autocomplete import (
                    CompletionItem,
                    CompletionKind,
                )

                items = [
                    CompletionItem(text=obj, kind=CompletionKind.TABLE)
                    for obj in objects
                    if obj.upper().startswith(upper_prefix)
                ][:50]
            else:
                # It's table.column completion
                table_columns = self._get_table_columns_cache()
                items = get_completions_after_dot(name_before_dot, table_columns, prefix_after_dot)
        else:
            # Get word prefix — need at least 2 chars to trigger
            prefix = _get_word_at_cursor(text_before)
            if not prefix or len(prefix) < 2:
                sql_editor.hide_completions()
                return

            # Get schema objects from app
            schema_objects = self._get_schema_objects_cache()
            table_columns = self._get_table_columns_cache()
            current_table = self._detect_current_table(editor.text, cursor_row)
            # Detect if we're at the start of a statement
            at_start = _is_statement_start(text_before)
            items = get_completions(
                prefix,
                schema_objects,
                table_columns,
                current_table,
                at_statement_start=at_start,
            )

        if not items:
            sql_editor.hide_completions()
            return

        # If the typed word exactly matches the only suggestion, hide
        typed = (dot_match.group(2) or "") if dot_match else prefix
        if len(items) == 1 and items[0].text.upper() == typed.upper():
            sql_editor.hide_completions()
            return

        # Show completions
        display_items = [item.display for item in items]
        insert_texts = [item.text for item in items]
        kinds = [item.kind.value for item in items]
        sql_editor.show_completions(display_items, insert_texts, kinds)

    def _get_schema_objects_cache(self) -> dict[str, list[str]] | None:
        """Schema objects for autocomplete, from the cache; never waits for the server.

        Returns the cached dict with keys ``schemas``, ``tables``, ``views``,
        ``procedures``, ``functions`` (current schema), or None while the cache is not
        there yet. In that case a background read is started; when it arrives the
        completion popup is refreshed. Also stores the per-schema cache in
        ``app._schema_objects_map``.
        """
        if getattr(self.app, "db_connection", None) is None:
            return None
        existing = getattr(self.app, "_autocomplete_cache", None)
        if existing:
            return existing  # type: ignore[no-any-return]
        epoch = getattr(self.app, "connections", None)
        if self._ac_failed_epoch is not None and self._ac_failed_epoch is epoch:
            return None  # the last read failed for this connection; do not retry per key press
        current_db = str(getattr(self.app, "workspace_database", "") or "")

        def done(cache: dict[str, list[str]]) -> None:
            if getattr(self.app, "connections", None) is not epoch:
                return  # the connection changed while it loaded
            self.app._autocomplete_cache = cache  # type: ignore[attr-defined]
            self.app._autocomplete_current_db = current_db  # type: ignore[attr-defined]
            self._retrigger_autocomplete()

        def fail(exc: BaseException) -> None:
            self._ac_failed_epoch = epoch
            log_error(classify(exc, "workspace.autocomplete"), exc)

        if not self._ac_cache_load.running:
            self._ac_cache_load.start(
                lambda conn: _read_schema_objects(conn, current_db), done, fail, use="ui"
            )
        return None

    def _retrigger_autocomplete(self) -> None:
        """Show the completions again now that more data is known (UI thread)."""
        try:
            if self.query_one("#sql-editor", SQLEditor).editor.has_focus:
                self._trigger_autocomplete()
        except Exception:
            pass

    def _get_schema_objects_for(self, schema: str) -> list[str]:
        """Objects of one schema for ``schema.`` completion; never waits for the server.

        Answers from the per-schema cache, or with an empty list while a background
        read fills it (the popup is refreshed when it arrives).
        """
        schema_map = getattr(self.app, "_schema_objects_map", None)
        if schema_map and schema in schema_map:
            return schema_map[schema]  # type: ignore[no-any-return]
        if getattr(self.app, "db_connection", None) is None:
            return []
        epoch = getattr(self.app, "connections", None)

        def done(objects: list[str]) -> None:
            if getattr(self.app, "connections", None) is not epoch:
                return
            current = getattr(self.app, "_schema_objects_map", None) or {}
            current[schema] = objects
            self.app._schema_objects_map = current  # type: ignore[attr-defined]
            self._retrigger_autocomplete()

        def fail(exc: BaseException) -> None:
            log_error(classify(exc, "workspace.autocomplete"), exc)

        self._ac_schema_load.start(
            lambda conn: _read_schema_object_names(conn, schema),
            done,
            fail,
            use="ui",
            key=schema,
        )
        return []

    def _get_table_columns_cache(self) -> dict[str, list[str]] | None:
        """Get table→columns mapping from cached data."""
        return getattr(self.app, "_column_cache", None)

    def _detect_current_table(self, sql: str, cursor_row: int) -> str | None:
        """Try to detect the current table context from SQL near cursor."""
        # Simple heuristic: look for FROM/JOIN table_name near cursor
        lines = sql.split("\n")
        # Look backwards from cursor for FROM/JOIN
        for i in range(cursor_row, max(cursor_row - 10, -1), -1):
            if i < len(lines):
                line_upper = lines[i].upper()
                for kw in ("FROM ", "JOIN ", "UPDATE ", "INTO "):
                    pos = line_upper.find(kw)
                    if pos >= 0:
                        # Extract table name after keyword
                        after = lines[i][pos + len(kw) :].strip()
                        table = after.split()[0].strip("`") if after else ""
                        if table:
                            return table
        return None

    def action_go_back(self) -> None:
        """Exit workspace (or dismiss completions if visible)."""
        try:
            sql_editor = self.query_one("#sql-editor", SQLEditor)
            if sql_editor.popup.is_visible:
                sql_editor.hide_completions()
                return
        except Exception:
            pass
        # Don't delete session log — it persists across workspace visits
        self.app.pop_screen()

    def action_reconnect(self) -> None:
        """Reconnect to the current profile (preserves session log/editor)."""
        self.app.reconnect(from_workspace=True)  # type: ignore[attr-defined]

    def action_quit(self) -> None:
        """Exit the application."""
        self._cleanup_session_log()
        self.app.exit()


# --- Autocomplete helpers ---

_DOT_PATTERN = re.compile(r"`?(\w+)`?\.\s*`?(\w*)$")


def _sql_quote(value: str) -> str:
    """Escape a value for safe use inside a single-quoted SQL string literal.

    Used when substituting a schema/database name into an autocomplete query's
    ``'{schema}'`` placeholder, so a name containing a quote cannot break out.
    """
    return value.replace("\\", "\\\\").replace("'", "''")


def _get_word_at_cursor(text_before_cursor: str) -> str:
    """Extract the word being typed at the cursor position."""
    i = len(text_before_cursor) - 1
    while i >= 0 and (text_before_cursor[i].isalnum() or text_before_cursor[i] == "_"):
        i -= 1
    return text_before_cursor[i + 1 :]


def _format_duration(seconds: float) -> str:
    """Format a duration in human-readable form.

    < 60s: show with millisecond precision (e.g., "1.234s")
    >= 60s and < 1h: show as "Xm Ys" (e.g., "2m 34s")
    >= 1h: show as "Xh Ym Zs" (e.g., "1h 23m 45s")
    """
    if seconds < 60:
        return f"{seconds:.3f}s"
    minutes = int(seconds // 60)
    secs = int(seconds % 60)
    if minutes < 60:
        return f"{minutes}m {secs}s"
    hours = minutes // 60
    mins = minutes % 60
    return f"{hours}h {mins}m {secs}s"


def _is_statement_start(text_before_cursor: str) -> bool:
    """Check if cursor is at the start of a SQL statement.

    Returns True if there are no previous keywords on the current line
    (just whitespace or nothing before the prefix).
    """
    # Strip the current word being typed
    stripped = text_before_cursor.rstrip()
    # Remove trailing word chars (the prefix being typed)
    i = len(stripped) - 1
    while i >= 0 and (stripped[i].isalnum() or stripped[i] == "_"):
        i -= 1
    before_word = stripped[: i + 1].strip()
    # At statement start if nothing meaningful before, or after ; or blank line
    if not before_word:
        return True
    if before_word.endswith(";"):
        return True
    return False


def _build_table_text(col_names: list[str], rows: list[Any], fmt: str) -> Text:
    """Build a colored Rich Text table from result data."""
    # Calculate widths and format cells
    col_widths = [len(name) for name in col_names]
    cell_strings: list[list[str]] = []
    for row in rows:
        str_row = []
        for i, val in enumerate(row):
            s = _format_cell(val)
            str_row.append(s)
            if i < len(col_widths):
                col_widths[i] = max(col_widths[i], len(s))
        cell_strings.append(str_row)

    # Numeric columns are right-aligned: header and cells pad on the left.
    numeric = numeric_columns(rows, parse_strings=False)
    numeric = (numeric + [False] * len(col_widths))[: len(col_widths)]

    def pad(i: int, cell_len: int) -> str:
        """Padding that fills a cell to its column width (none past the last name)."""
        return " " * (col_widths[i] - cell_len) if i < len(col_widths) else ""

    def lead(i: int, cell_len: int) -> str:
        """Left padding for a numeric column's cell (empty otherwise)."""
        return pad(i, cell_len) if i < len(numeric) and numeric[i] else ""

    def trail(i: int, cell_len: int) -> str:
        """Right padding for a text column's cell (empty for numeric ones)."""
        return "" if i < len(numeric) and numeric[i] else pad(i, cell_len)

    def head(i: int, name: str) -> str:
        """A header padded to the column width, aligned like its cells."""
        if numeric[i]:
            return f"{name:>{col_widths[i]}}"
        return f"{name:<{col_widths[i]}}"

    text = Text()

    if fmt == "mysql":
        border = "+" + "+".join("-" * (w + 2) for w in col_widths) + "+"
        text.append(border + "\n", style=_S_BORDER)

        # Header
        text.append("|", style=_S_BORDER)
        for i, name in enumerate(col_names):
            text.append(f" {head(i, name)} ", style=_S_HEADER)
            text.append("|", style=_S_BORDER)
        text.append("\n")
        text.append(border + "\n", style=_S_BORDER)

        # Data rows
        for row_idx, row in enumerate(rows):
            text.append("|", style=_S_BORDER)
            for i, val in enumerate(row):
                n = len(cell_strings[row_idx][i])
                text.append(" ")
                text.append(lead(i, n))
                text.append_text(_styled_cell(val))
                text.append(trail(i, n))
                text.append(" ", style=_S_BORDER)
                text.append("|", style=_S_BORDER)
            text.append("\n")
        text.append(border, style=_S_BORDER)
    else:
        # Simple format
        hdr = "  ".join(head(i, name) for i, name in enumerate(col_names))
        text.append(hdr + "\n", style=_S_HEADER)
        sep = "  ".join("-" * w for w in col_widths)
        text.append(sep + "\n", style=_S_BORDER)

        for row_idx, row in enumerate(rows):
            for i, val in enumerate(row):
                n = len(cell_strings[row_idx][i])
                text.append(lead(i, n))
                text.append_text(_styled_cell(val))
                text.append(trail(i, n))
                if i < len(row) - 1:
                    text.append("  ")
            text.append("\n")

    return text


def _build_vertical_text(col_names: list[str], rows: list[Any]) -> Text:
    """Build colored Rich Text for vertical (\\G) output."""
    max_name_len = max(len(name) for name in col_names)
    text = Text()

    for row_num, row in enumerate(rows, 1):
        text.append(f"{'*' * 27} {row_num}. row {'*' * 27}\n", style=_S_BORDER)
        for i, val in enumerate(row):
            name = col_names[i] if i < len(col_names) else f"col{i}"
            text.append(f"{name:>{max_name_len}}: ", style=_S_HEADER)
            cell = _styled_cell(val)
            text.append_text(cell)
            text.append("\n")
        text.append("\n")

    return text


def _build_table_plain(col_names: list[str], rows: list[Any], fmt: str) -> list[str]:
    """Build plain text table for log file (no colors)."""
    col_widths = [len(name) for name in col_names]
    str_rows: list[list[str]] = []
    for row in rows:
        str_row = [_format_cell(val) for val in row]
        for i, s in enumerate(str_row):
            if i < len(col_widths):
                col_widths[i] = max(col_widths[i], len(s))
        str_rows.append(str_row)

    lines: list[str] = []
    if fmt == "mysql":
        border = "+" + "+".join("-" * (w + 2) for w in col_widths) + "+"
        hdr = "|" + "|".join(f" {name:<{col_widths[i]}} " for i, name in enumerate(col_names)) + "|"
        lines.append(border)
        lines.append(hdr)
        lines.append(border)
        for str_row in str_rows:
            row_line = (
                "|"
                + "|".join(
                    f" {val:<{col_widths[i]}} " if i < len(col_widths) else f" {val} "
                    for i, val in enumerate(str_row)
                )
                + "|"
            )
            lines.append(row_line)
        lines.append(border)
    else:
        hdr = "  ".join(f"{name:<{col_widths[i]}}" for i, name in enumerate(col_names))
        sep = "  ".join("-" * w for w in col_widths)
        lines.append(hdr)
        lines.append(sep)
        for str_row in str_rows:
            row_line = "  ".join(
                f"{val:<{col_widths[i]}}" if i < len(col_widths) else val
                for i, val in enumerate(str_row)
            )
            lines.append(row_line)
    return lines


def _build_vertical_plain(col_names: list[str], rows: list[Any]) -> list[str]:
    """Build plain text vertical output for log file."""
    max_name_len = max(len(name) for name in col_names)
    lines: list[str] = []
    for row_num, row in enumerate(rows, 1):
        lines.append(f"{'*' * 27} {row_num}. row {'*' * 27}")
        for i, val in enumerate(row):
            name = col_names[i] if i < len(col_names) else f"col{i}"
            lines.append(f"{name:>{max_name_len}}: {_format_cell(val)}")
        lines.append("")
    return lines


class _ExportFormatScreen(LoggedScreen, Screen[str]):
    """Modal dialog for selecting export format."""

    BINDINGS = keymap.bindings("dialog.cancel")

    DEFAULT_CSS = """
    _ExportFormatScreen {
        align: center middle;
        background: $background 80%;
    }

    #export-format-container {
        width: 40;
        height: auto;
        border: solid $accent;
        padding: 1 2;
        background: $surface;
    }

    .format-option {
        padding: 0 1;
        margin-bottom: 0;
    }

    .format-option:hover {
        background: $accent;
    }
    """

    def __init__(self, callback: Any) -> None:
        super().__init__()
        self._callback = callback

    def compose(self) -> ComposeResult:
        from textual.widgets import OptionList

        from mydba_tui.exporters import EXPORTERS

        with Vertical(id="export-format-container"):
            yield Static("[bold]Export format:[/bold]\n")
            options = [EXPORTERS[key].name for key in sorted(EXPORTERS.keys())]
            yield OptionList(*options, id="format-list")

    def on_mount(self) -> None:
        """Focus the list."""
        from textual.widgets import OptionList

        self.query_one("#format-list", OptionList).focus()

    def on_option_list_option_selected(self, event: Any) -> None:
        """Handle format selection."""
        from mydba_tui.exporters import EXPORTERS

        keys = sorted(EXPORTERS.keys())
        idx = event.option_index
        if 0 <= idx < len(keys):
            self.dismiss(keys[idx])
            self._callback(keys[idx])

    def action_cancel(self) -> None:
        """Cancel export."""
        self.dismiss("")


class _FilePromptScreen(LoggedScreen, Screen[str]):
    """Modal file browser for selecting or entering file paths."""

    BINDINGS = keymap.bindings("dialog.cancel")

    DEFAULT_CSS = """
    _FilePromptScreen {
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

    def __init__(self, prompt: str, callback: Any, start_dir: str = "~") -> None:
        super().__init__()
        self._prompt = prompt
        self._callback = callback
        self._start_dir = start_dir
        self._current_dir: Path = Path(start_dir).expanduser()

    def compose(self) -> ComposeResult:
        from textual.widgets import DirectoryTree

        with Vertical(id="file-dialog"):
            yield Static(self._prompt)
            yield DirectoryTree(self._current_dir, id="file-tree")
            yield Input(
                placeholder="Enter file path or select above...",
                id="file-path-input",
                value=str(self._current_dir) + "/",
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
