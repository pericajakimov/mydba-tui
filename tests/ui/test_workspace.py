"""Tests for the SQL Workspace screen."""

from mydba_tui.connection.roles import ConnectionRole
from mydba_tui.ui.screens.workspace import WorkspaceScreen


def test_workspace_has_bindings() -> None:
    """Workspace has the F-key row, file keys and Esc (keymap-review)."""
    screen = WorkspaceScreen()
    by_key = {b.key: b.action for b in screen.BINDINGS}
    assert by_key == {
        "f2": "more_actions",
        "f3": "format_sql",
        "f4": "switch_focus",
        "f5": "execute",
        "f6": "explain_menu",
        "f7": "view_editor",
        "f8": "view_results",
        "f9": "cancel_statement",
        "f10": "quit",
        "ctrl+s": "save_file",
        "ctrl+g": "copy_here",
        "ctrl+o": "load_file",
        "escape": "go_back",
        # Results copy and save (G and F): only while the results have focus.
        "g": "copy_view",
        "G": "copy_view",
        "f": "save_view",
        "F": "save_view",
    }


def test_workspace_split_statements() -> None:
    """_split_statements should split on semicolons."""
    screen = WorkspaceScreen()

    result = screen._split_statements("SELECT 1; SELECT 2; SELECT 3")
    assert result == [("SELECT 1", False), ("SELECT 2", False), ("SELECT 3", False)]


def test_workspace_split_statements_empty() -> None:
    """_split_statements should handle empty input."""
    screen = WorkspaceScreen()

    assert screen._split_statements("") == []
    assert screen._split_statements("   ") == []


def test_workspace_split_statements_single() -> None:
    """_split_statements should handle single statement without semicolon."""
    screen = WorkspaceScreen()

    result = screen._split_statements("SELECT 1")
    assert result == [("SELECT 1", False)]


def test_workspace_split_statements_trailing_semicolon() -> None:
    """_split_statements should ignore trailing semicolon."""
    screen = WorkspaceScreen()

    result = screen._split_statements("SELECT 1;")
    assert result == [("SELECT 1", False)]


def test_workspace_split_statements_multiline() -> None:
    """_split_statements should handle multiline SQL."""
    screen = WorkspaceScreen()

    sql = "SELECT *\nFROM orders\nWHERE id = 1;\n\nSELECT COUNT(*)\nFROM customers;"
    result = screen._split_statements(sql)
    assert len(result) == 2
    assert "FROM orders" in result[0][0]
    assert "FROM customers" in result[1][0]
    assert result[0][1] is False
    assert result[1][1] is False


def test_workspace_split_statements_vertical_output() -> None:
    r"""_split_statements should detect \\G as vertical output terminator."""
    screen = WorkspaceScreen()

    result = screen._split_statements("SELECT * FROM orders\\G")
    assert result == [("SELECT * FROM orders", True)]


def test_workspace_split_statements_mixed_terminators() -> None:
    r"""_split_statements should handle mix of ; and \\G."""
    screen = WorkspaceScreen()

    sql = "SELECT 1; SELECT * FROM orders\\G SELECT 3;"
    result = screen._split_statements(sql)
    assert len(result) == 3
    assert result[0] == ("SELECT 1", False)
    assert result[1] == ("SELECT * FROM orders", True)
    assert result[2] == ("SELECT 3", False)


def test_sql_quote_escapes_single_quotes() -> None:
    """_sql_quote escapes quotes/backslashes so a schema name can't break out."""
    from mydba_tui.ui.screens.workspace import _sql_quote

    assert _sql_quote("normal") == "normal"
    assert _sql_quote("o'brien") == "o''brien"
    assert _sql_quote("a\\b") == "a\\\\b"
    # A crafted injection attempt stays inside the quoted literal.
    assert _sql_quote("x' OR '1'='1") == "x'' OR ''1''=''1"


# --- Failed statements ------------------------------------------------------


class _ExecApp:
    def __init__(self) -> None:
        self.lost: list[object] = []
        self.roles: list[object] = []
        self.roles: list[object] = []

    def call_from_thread(self, fn: object, *args: object) -> None:
        fn(*args)  # type: ignore[operator]

    def mark_connection_lost(self, err: object, role: object = None) -> None:
        self.lost.append(err)
        self.roles.append(role)


class _FakeWorkspace:
    def __init__(self) -> None:
        self.app = _ExecApp()
        self.shown: list[tuple[str, str, str]] = []

    def _append_error(self, error: str, sql: str = "", hint: str = "") -> None:
        self.shown.append((error, sql, hint))


_FakeWorkspace.__name__ = "WorkspaceScreen"  # reconnect_hint() keys on the class name


def test_user_statement_error_is_shown_unchanged_without_hint() -> None:
    from mysql.connector import errors as me

    from mydba_tui.ui.screens.workspace import WorkspaceScreen as Real

    fake = _FakeWorkspace()
    exc = me.ProgrammingError("You have an error in your SQL syntax", errno=1064, sqlstate="42000")
    Real._report_exec_error(fake, exc, "SELEC 1", "workspace.execute")  # type: ignore[arg-type]
    assert fake.shown == [(str(exc), "SELEC 1", "")]
    assert fake.app.lost == []


def test_lost_connection_marks_app_and_adds_reconnect_hint() -> None:
    from mysql.connector import errors as me

    from mydba_tui.ui.screens.workspace import WorkspaceScreen as Real

    fake = _FakeWorkspace()
    exc = me.OperationalError("Lost connection to MySQL server during query", errno=2013)
    Real._report_exec_error(fake, exc, "SELECT 1", "workspace.execute")  # type: ignore[arg-type]
    error, sql, hint = fake.shown[0]
    assert error == str(exc)  # the server text is untouched
    assert hint == "Press Ctrl+Shift+X to reconnect."
    assert len(fake.app.lost) == 1
    # The user's own connection is the one that was lost, not the tool's.
    assert fake.app.roles == [ConnectionRole.WORKSPACE]


def test_append_error_renders_hint_line_dim() -> None:
    from mydba_tui.ui.screens.workspace import WorkspaceScreen as Real

    mounted: list[object] = []

    class _Panel:
        def mount(self, widget: object) -> None:
            mounted.append(widget)

        def scroll_end(self) -> None:
            pass

    class _Self:
        _result_count = 0

        def query_one(self, *_: object) -> _Panel:
            return _Panel()

    Real._append_error(_Self(), "boom [x]", "SELECT 1", "Press X to reconnect.")  # type: ignore[arg-type]
    rendered = mounted[0].content.plain  # type: ignore[attr-defined]
    assert "ERROR:" in rendered and "Press X to reconnect." in rendered


# --- Connection roles, cancel, and run state (connection-model) ---------------

from types import SimpleNamespace  # noqa: E402
from typing import Any  # noqa: E402
from unittest.mock import MagicMock  # noqa: E402

from mydba_tui.connection import ConnectionResult  # noqa: E402


def test_f9_cancels_and_ctrl_c_does_not() -> None:
    """F9 is the cancel key; Ctrl+C stays copy in the editor (no cancel binding)."""
    by_key = {b.key: b.action for b in WorkspaceScreen.BINDINGS}
    assert by_key["f9"] == "cancel_statement"
    assert "ctrl+c" not in by_key
    assert "ctrl+shift+c" not in by_key


class _RunApp:
    def __init__(self) -> None:
        self.workspace_connection: Any = SimpleNamespace(session_id=77)
        self.connections: Any = None
        self.workspace_database = ""
        self.notices: list[str] = []
        self.invalidated = 0
        self.screen: Any = None

    def call_from_thread(self, fn: Any, *args: Any, **kwargs: Any) -> None:
        fn(*args, **kwargs)

    def notify(self, message: str, **kwargs: Any) -> None:
        self.notices.append(message)

    def _invalidate_metadata_caches(self) -> None:
        self.invalidated += 1


class _RunWorkspace:
    """Stands in for the screen: real methods are called with this as ``self``."""

    _send_kill_query = staticmethod(WorkspaceScreen._send_kill_query)

    def __init__(self) -> None:
        self.app = _RunApp()
        self._statement_running = True
        self._cancel_requested = False
        self._batch_failed = 0
        self._batch_lost = False
        self._run_started = 0.0
        self._view_mode = "split"
        self.notices: list[str] = []
        self.workers: list[str] = []
        self.shown_info: list[tuple[str, str]] = []

    def notify(self, message: str, **kwargs: Any) -> None:
        self.notices.append(message)

    def run_worker(self, fn: Any, name: str = "", **kwargs: Any) -> None:
        self.workers.append(name)

    def _append_info(self, stmt: str, summary: str, duration: float) -> None:
        self.shown_info.append((stmt, summary))

    def _cancel_with_control_connection(self, session_id: int) -> None:
        WorkspaceScreen._cancel_with_control_connection(self, session_id)  # type: ignore[arg-type]


def _ui_connection() -> tuple[ConnectionResult, MagicMock]:
    raw = MagicMock()
    return ConnectionResult(raw), raw


def test_cancel_with_nothing_running_says_so() -> None:
    ws = _RunWorkspace()
    ws._statement_running = False
    WorkspaceScreen.action_cancel_statement(ws)  # type: ignore[arg-type]
    assert ws.notices == ["No statement is running."]
    assert not ws._cancel_requested


def test_cancel_sends_kill_query_for_the_workspace_session_on_the_ui_connection() -> None:
    ws = _RunWorkspace()
    ui, raw = _ui_connection()
    ws.app.connections = SimpleNamespace(ui=ui)
    WorkspaceScreen.action_cancel_statement(ws)  # type: ignore[arg-type]
    assert ws._cancel_requested
    sql = raw.cursor.return_value.execute.call_args.args[0]
    assert sql.endswith("KILL QUERY 77")
    assert ws.workers == []  # no control connection needed


def test_second_cancel_request_is_ignored() -> None:
    ws = _RunWorkspace()
    ui, raw = _ui_connection()
    ws.app.connections = SimpleNamespace(ui=ui)
    WorkspaceScreen.action_cancel_statement(ws)  # type: ignore[arg-type]
    WorkspaceScreen.action_cancel_statement(ws)  # type: ignore[arg-type]
    assert raw.cursor.return_value.execute.call_count == 1
    assert "Cancel already requested." in ws.notices


def test_cancel_in_single_mode_uses_a_control_connection() -> None:
    ws = _RunWorkspace()
    ws.app.connections = SimpleNamespace(ui=None)
    WorkspaceScreen.action_cancel_statement(ws)  # type: ignore[arg-type]
    assert ws.workers == ["cancel"]
    assert ws._cancel_requested


def test_control_connection_sends_the_kill_and_closes() -> None:
    ws = _RunWorkspace()
    control, raw = _ui_connection()
    ws.app.connections = SimpleNamespace(ui=None, open_role=lambda role: control)
    ws._cancel_requested = True
    WorkspaceScreen._cancel_with_control_connection(ws, 77)  # type: ignore[arg-type]
    assert raw.cursor.return_value.execute.call_args.args[0].endswith("KILL QUERY 77")
    raw.close.assert_called_once()
    assert ws._cancel_requested


def test_control_connection_refused_explains_and_resets() -> None:
    from mysql.connector import errors as me

    ws = _RunWorkspace()

    def refuse(role: object) -> None:
        raise me.DatabaseError(msg="too many connections", errno=1040)

    ws.app.connections = SimpleNamespace(ui=None, open_role=refuse)
    ws._cancel_requested = True
    WorkspaceScreen._cancel_with_control_connection(ws, 77)  # type: ignore[arg-type]
    assert not ws._cancel_requested
    assert any("Cannot cancel" in n for n in ws.notices)


def test_interrupted_statement_after_cancel_is_a_result_not_an_error() -> None:
    from mysql.connector import errors as me

    ws = _RunWorkspace()
    ws._cancel_requested = True
    ws.shown = []  # type: ignore[attr-defined]
    exc = me.DatabaseError(msg="Query execution was interrupted", errno=1317)
    WorkspaceScreen._report_exec_error(ws, exc, "SELECT SLEEP(60)", "workspace.execute")  # type: ignore[arg-type]
    assert ws.shown_info == [("SELECT SLEEP(60)", "Statement cancelled")]
    assert ws._batch_failed == 0


def test_cancel_skips_the_rest_of_the_batch() -> None:
    ws = _RunWorkspace()
    ws._results_store = []  # type: ignore[attr-defined]
    ws._row_limit_idx = 2  # type: ignore[attr-defined]
    ws._update_status = lambda *a: None  # type: ignore[attr-defined]
    ws._remove_status = lambda: None  # type: ignore[attr-defined]
    ws._log_to_session = lambda *a: None  # type: ignore[attr-defined]
    ws._read_workspace_database = lambda conn: None  # type: ignore[attr-defined]
    ws._set_workspace_database = lambda db: None  # type: ignore[attr-defined]
    executed: list[str] = []

    def append_info(stmt: str, summary: str, duration: float) -> None:
        executed.append(stmt)
        ws._cancel_requested = True  # the user presses F9 while the first one ran

    ws._append_info = append_info  # type: ignore[assignment]
    cursor = MagicMock(description=None, rowcount=1)
    conn = SimpleNamespace(connection=SimpleNamespace(cursor=lambda **kw: cursor))
    WorkspaceScreen._execute_statements(  # type: ignore[arg-type]
        ws, conn, [("UPDATE a SET x=1", False), ("UPDATE b SET x=2", False)]
    )
    assert executed == ["UPDATE a SET x=1"]


def test_statements_run_on_the_workspace_connection_not_the_ui_one() -> None:
    ws = _RunWorkspace()
    workspace_raw, ui_raw = MagicMock(), MagicMock()
    ws.app.workspace_connection = ConnectionResult(workspace_raw)
    ws.app.db_connection = ConnectionResult(ui_raw)  # type: ignore[attr-defined]
    seen: list[Any] = []
    ws._split_statements = lambda sql: [("SELECT 1", False)]  # type: ignore[attr-defined]
    ws._execute_statements = lambda conn, stmts: seen.append(conn)  # type: ignore[attr-defined]
    ws._finish_run = lambda: None  # type: ignore[attr-defined]
    WorkspaceScreen._execute_in_thread(ws, "SELECT 1")  # type: ignore[arg-type]
    assert seen == [ws.app.workspace_connection]


def test_session_database_is_read_and_autocomplete_invalidated_on_change() -> None:
    ws = _RunWorkspace()
    ws._set_workspace_database = lambda db: WorkspaceScreen._set_workspace_database(ws, db)  # type: ignore[arg-type,attr-defined]
    cursor = MagicMock()
    cursor.fetchone.return_value = ("shop",)
    conn = SimpleNamespace(connection=SimpleNamespace(cursor=lambda: cursor))
    WorkspaceScreen._read_workspace_database(ws, conn)  # type: ignore[arg-type]
    assert ws.app.workspace_database == "shop"
    assert ws.app.invalidated == 1
    # Unchanged: nothing is invalidated again.
    WorkspaceScreen._read_workspace_database(ws, conn)  # type: ignore[arg-type]
    assert ws.app.invalidated == 1
    assert cursor.execute.call_args.args[0].endswith("SELECT DATABASE()")


def test_autocomplete_read_uses_the_sessions_database() -> None:
    """The read (run on a worker, over the UI connection) looks at the session's database."""
    from mydba_tui.ui.screens.workspace import _read_schema_objects

    ui_raw = MagicMock()
    cursor = ui_raw.cursor.return_value
    cursor.fetchall.side_effect = [[("shop",), ("mysql",)], [("orders", "BASE TABLE")], []]
    cache = _read_schema_objects(ConnectionResult(ui_raw).connection, "shop")
    assert cache["schemas"] == ["shop", "mysql"] and cache["tables"] == ["orders"]
    sent = [c.args[0] for c in cursor.execute.call_args_list]
    assert not any("SELECT DATABASE()" in s for s in sent)
    assert any("'shop'" in s for s in sent)


def test_finish_notifies_only_when_the_user_is_elsewhere() -> None:
    ws = _RunWorkspace()
    ws.app.screen = ws  # on the Workspace: no toast
    WorkspaceScreen._finish_run(ws)  # type: ignore[arg-type]
    assert ws.app.notices == [] and not ws._statement_running

    ws._statement_running = True
    ws.app.screen = object()  # elsewhere
    WorkspaceScreen._finish_run(ws)  # type: ignore[arg-type]
    assert "Statement finished" in ws.app.notices[-1]

    ws._statement_running, ws._batch_failed = True, 1
    WorkspaceScreen._finish_run(ws)  # type: ignore[arg-type]
    assert "Statement failed" in ws.app.notices[-1]

    ws._statement_running, ws._batch_failed, ws._cancel_requested = True, 0, True
    WorkspaceScreen._finish_run(ws)  # type: ignore[arg-type]
    assert "cancelled" in ws.app.notices[-1]
    assert not ws._cancel_requested


def test_second_run_is_refused_while_one_is_running() -> None:
    ws = _RunWorkspace()
    assert WorkspaceScreen._begin_run(ws) is False  # type: ignore[arg-type]
    assert "already running" in ws.notices[-1]
    ws._statement_running = False
    assert WorkspaceScreen._begin_run(ws) is True  # type: ignore[arg-type]
    assert ws._statement_running


def test_statement_flag_does_not_collide_with_textual_internals() -> None:
    """Regression: a ``_running`` attribute overwrote Textual's own flag, so F5 on a
    fresh Workspace said "a statement is already running"."""
    import asyncio

    from textual.app import App

    async def go() -> None:
        class Host(App[None]):
            pass

        app = Host()
        async with app.run_test() as pilot:
            screen = WorkspaceScreen()
            await app.push_screen(screen)
            await pilot.pause(0.2)
            assert screen._statement_running is False
            assert screen._begin_run() is True  # F5 on a fresh screen starts the run
            assert screen._statement_running is True
            screen._finish_run()
            assert screen._statement_running is False
            assert screen._begin_run() is True  # and again after it finished

    asyncio.run(go())


def test_leaving_during_a_run_explains_it_once_and_finish_toast_is_sticky() -> None:
    """Real app: the user is told the statement keeps running, and the done message
    stays on screen (a week-long timeout, Ctrl+N to dismiss) on any other screen."""
    import asyncio

    from textual.app import App
    from textual.screen import Screen

    async def go() -> None:
        class Host(App[None]):
            pass

        app = Host()
        async with app.run_test() as pilot:
            ws = WorkspaceScreen()
            await app.push_screen(ws)
            await pilot.pause(0.2)

            # No run: leaving says nothing.
            await app.push_screen(Screen())
            await pilot.pause(0.2)
            assert len(app._notifications) == 0
            app.pop_screen()
            await pilot.pause(0.2)

            # A run is going: leaving explains that it continues, once.
            assert ws._begin_run()
            await app.push_screen(Screen())
            await pilot.pause(0.2)
            texts = [n.message for n in app._notifications]
            assert len(texts) == 1 and "keeps running" in texts[0]
            app.pop_screen()
            await pilot.pause(0.2)
            await app.push_screen(Screen())  # leaving again during the same run
            await pilot.pause(0.2)
            assert len(app._notifications) == 1

            # It finishes while the user is on another screen: a sticky message.
            ws._finish_run()
            await pilot.pause(0.2)
            done = [n for n in app._notifications if "finished" in n.message]
            assert len(done) == 1
            assert done[0].timeout >= 24 * 3600
            assert "Ctrl+N" in done[0].message
            assert not done[0].has_expired

    asyncio.run(go())


# --- No SELECT DATABASE() per run (remote-connection-speed) ---


def _tracking_workspace(lower_case_names: int = 0) -> tuple[Any, list[str], list[str]]:
    ws = _RunWorkspace()
    ws.app.server_info = SimpleNamespace(lower_case_names=lower_case_names)  # type: ignore[attr-defined]
    ws._results_store = []  # type: ignore[attr-defined]
    ws._row_limit_idx = 2  # type: ignore[attr-defined]
    ws._update_status = lambda *a: None  # type: ignore[attr-defined]
    ws._remove_status = lambda: None  # type: ignore[attr-defined]
    ws._log_to_session = lambda *a: None  # type: ignore[attr-defined]
    ws._append_info = lambda *a: None  # type: ignore[attr-defined]
    ws._set_workspace_database = lambda db: WorkspaceScreen._set_workspace_database(ws, db)  # type: ignore[arg-type,attr-defined]
    reads: list[str] = []
    ws._read_workspace_database = lambda conn: reads.append("read")  # type: ignore[attr-defined]
    sent: list[str] = []
    cursor = MagicMock(description=None, rowcount=0)
    cursor.execute.side_effect = lambda sql: sent.append(sql)
    ws.conn = SimpleNamespace(connection=SimpleNamespace(cursor=lambda **kw: cursor))  # type: ignore[attr-defined]
    return ws, sent, reads


def _run(ws: Any, *statements: str) -> None:
    WorkspaceScreen._execute_statements(ws, ws.conn, [(s, False) for s in statements])  # type: ignore[arg-type]


def test_plain_statements_send_no_select_database() -> None:
    ws, sent, reads = _tracking_workspace()
    ws.app.workspace_database = "shop"
    _run(ws, "SELECT 1", "UPDATE t SET a = 1", "CALL p()")
    assert reads == [] and not any("DATABASE()" in s for s in sent)
    assert ws.app.workspace_database == "shop" and ws.app.invalidated == 0


def test_use_sets_the_database_without_asking() -> None:
    ws, sent, reads = _tracking_workspace()
    _run(ws, "USE `Shop`", "SELECT 1")
    assert reads == []
    assert ws.app.workspace_database == "Shop" and ws.app.invalidated == 1


def test_use_is_lowercased_when_the_server_stores_lower_case() -> None:
    ws, _, reads = _tracking_workspace(lower_case_names=1)
    _run(ws, "USE Shop")
    assert reads == [] and ws.app.workspace_database == "shop"


def test_unknown_statement_reads_the_database_once_per_batch() -> None:
    ws, _, reads = _tracking_workspace()
    _run(ws, "DROP DATABASE shop", "SELECT 1", "FOOBAR x")
    assert reads == ["read"]


def test_a_failed_use_changes_nothing() -> None:
    ws, _, reads = _tracking_workspace()
    ws.app.workspace_database = "shop"
    ws._report_exec_error = lambda *a: None  # type: ignore[attr-defined]
    ws.conn.connection.cursor().execute.side_effect = RuntimeError("Unknown database")
    _run(ws, "USE nope")
    assert reads == [] and ws.app.workspace_database == "shop"
