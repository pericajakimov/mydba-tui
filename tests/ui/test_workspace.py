"""Tests for the SQL Workspace screen."""

from mydba_tui.ui.screens.workspace import WorkspaceScreen


def test_workspace_has_bindings() -> None:
    """Workspace should have execution and navigation bindings."""
    screen = WorkspaceScreen()
    binding_keys = [b.key for b in screen.BINDINGS]

    assert "f5" in binding_keys
    assert "f7" in binding_keys
    assert "f8" in binding_keys
    assert "ctrl+s" in binding_keys
    assert "ctrl+o" in binding_keys
    assert "ctrl+l" in binding_keys
    assert "ctrl+r" in binding_keys
    assert "ctrl+shift+s" in binding_keys
    assert "f6" in binding_keys
    assert "f10" in binding_keys
    assert "escape" in binding_keys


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

    def call_from_thread(self, fn: object, *args: object) -> None:
        fn(*args)  # type: ignore[operator]

    def mark_connection_lost(self, err: object) -> None:
        self.lost.append(err)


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
    rendered = str(mounted[0].render())  # type: ignore[attr-defined]
    assert "ERROR:" in rendered and "Press X to reconnect." in rendered
