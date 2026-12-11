"""G (copy) on the Administration grids and detail views about SQL."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

from textual.app import App, ComposeResult
from textual.widgets import DataTable, Input

from mydba_tui.connection import ConnectionResult
from mydba_tui.services.errors import DbError, ErrorCategory
from mydba_tui.services.locks import LockWait
from mydba_tui.services.metadata_locks import MetadataLockWait
from mydba_tui.services.performance import GridData, StatementDigestSample
from mydba_tui.services.processlist import ProcessRow
from mydba_tui.services.transactions import StatementHistoryEntry, TransactionRow
from mydba_tui.services.users import UserAccount
from mydba_tui.ui import copy_docs
from mydba_tui.ui.screens import administration as adm

PROC = ProcessRow(4217, "app", "10.0.0.1", "shop", "Query", 12, "Sending data", "api", "SELECT 1")
TRX = TransactionRow("421", 100, "app", "h", "shop", "RUNNING", "2026-01-01", 30, 5, "UPDATE t")
LOCK = LockWait(
    8, "shop", "orders", "RECORD", 101, "app", "h", "X", "UPDATE o", 202, "r", "h", "S", ""
)
MDL = MetadataLockWait(
    20, "shop", "orders", 101, "app@h", "EXCLUSIVE", "ALTER TABLE o", 202, "r@h", "SHARED_READ"
)
ACCOUNT = UserAccount(
    "Apps", "green", "app", "%", False, False, "2026-01-01", "caching_sha2_password"
)


class _Host(App[None]):
    def __init__(self, view: Any) -> None:
        super().__init__()
        self.view = view
        self.db_connection = ConnectionResult(MagicMock())
        self.settings = SimpleNamespace(clipboard="off")

    def compose(self) -> ComposeResult:
        yield self.view


def _run(
    view: Any, items: list[Any], scenario: Callable[[_Host, Any, Any], Awaitable[None]]
) -> None:
    async def go() -> None:
        app = _Host(view)
        async with app.run_test(size=(140, 30)) as pilot:
            await pilot.pause(0.2)
            view._items = list(items)
            view._render_table(view._items)
            view.query_one(DataTable).focus()
            await pilot.pause(0.1)
            await scenario(app, view, pilot)

    asyncio.run(go())


def _messages(app: App[None]) -> list[str]:
    return [n.message for n in app._notifications]


def test_process_list_row_copies_details_and_the_full_query() -> None:
    long_query = "SELECT " + ", ".join(f"col{i}" for i in range(60)) + " FROM t"
    proc = ProcessRow(7, "app", "h", "shop", "Query", 1, "s", "p", long_query)

    async def scenario(app: _Host, view: Any, pilot: Any) -> None:
        await pilot.press("g")
        await pilot.pause(0.1)
        assert app.clipboard == copy_docs.session_doc(proc).text
        assert long_query in app.clipboard  # not the 80 character grid cell
        assert _messages(app)[-1].startswith("Copied Process List session 7")

    _run(adm.ProcessListView(), [proc], scenario)


def test_g_with_no_row_says_so() -> None:
    async def scenario(app: _Host, view: Any, pilot: Any) -> None:
        await pilot.press("g")
        await pilot.pause(0.1)
        assert _messages(app) == ["No row selected."]

    _run(adm.ProcessListView(), [], scenario)


def test_transactions_row_waits_for_the_history_then_copies_it() -> None:
    async def scenario(app: _Host, view: Any, pilot: Any) -> None:
        with patch.object(
            adm,
            "fetch_statement_history",
            lambda conn, cid: [StatementHistoryEntry("SELECT 9", 2.0)],
        ):
            await pilot.press("g")
            await pilot.pause(0.6)
        assert "-- Statement history\n\n-- #1  2.0 ms\nSELECT 9;" in app.clipboard
        assert app.clipboard.startswith("-- Transaction 421")

    _run(adm.TransactionsView(), [TRX], scenario)


def test_a_failed_history_gives_an_incomplete_copy_with_a_warning() -> None:
    def failing(conn: Any, cid: int) -> list[Any]:
        raise ValueError("denied")

    async def scenario(app: _Host, view: Any, pilot: Any) -> None:
        with patch.object(adm, "fetch_statement_history", failing):
            await pilot.press("g")
            await pilot.pause(0.6)
        assert "-- Could not be read:" in app.clipboard
        note = list(app._notifications)[-1]
        assert note.severity == "warning" and "Incomplete" in note.message

    _run(adm.TransactionsView(), [TRX], scenario)


def test_lock_wait_row_reads_the_blockers_history() -> None:
    seen: list[int] = []

    def history(conn: Any, pid: int) -> list[StatementHistoryEntry]:
        seen.append(pid)
        return [StatementHistoryEntry("SELECT 5", 1.0)]

    async def scenario(app: _Host, view: Any, pilot: Any) -> None:
        with patch.object(adm, "fetch_statement_history", history):
            await pilot.press("g")
            await pilot.pause(0.6)
        assert seen == [202]
        assert "-- Waiting: session 101" in app.clipboard and "SELECT 5;" in app.clipboard

    _run(adm.LocksView(), [LOCK], scenario)


def test_metadata_lock_row_reads_the_blockers_history() -> None:
    async def scenario(app: _Host, view: Any, pilot: Any) -> None:
        with patch.object(adm, "fetch_statement_history", lambda conn, pid: []):
            await pilot.press("g")
            await pilot.pause(0.6)
        assert "-- Metadata lock wait" in app.clipboard
        assert "ALTER TABLE o;" in app.clipboard and "-- No recent statements." in app.clipboard

    _run(adm.MetadataLocksView(), [MDL], scenario)


def test_user_row_copies_the_grants_after_they_load() -> None:
    async def scenario(app: _Host, view: Any, pilot: Any) -> None:
        with patch(
            "mydba_tui.services.users.fetch_user_grants",
            lambda conn, user, host: ["GRANT USAGE ON *.* TO `app`@`%`"],
        ):
            await pilot.press("g")
            await pilot.pause(0.6)
        assert app.clipboard.endswith("-- Grants\nGRANT USAGE ON *.* TO `app`@`%`;")

    _run(adm.UsersView(), [ACCOUNT], scenario)


def _top_queries(rows: list[list[str]]) -> adm.TopQueriesView:
    view = adm.TopQueriesView()
    view._grid = GridData(columns=["query", "db", "digest"], rows=rows)
    view._table_columns = []
    return view


def test_top_queries_row_reads_the_sample_like_t_does() -> None:
    row = ["SELECT ... (cut by sys)", "shop", "abc"]
    view = _top_queries([row])

    async def scenario(app: _Host, view: Any, pilot: Any) -> None:
        sample = StatementDigestSample("SELECT ?", "SELECT 42", "shop", "3", "a", "b")
        with patch.object(adm, "fetch_statement_digest_sample", lambda conn, digest: sample):
            await pilot.press("g")
            await pilot.pause(0.6)
        assert "-- Normalized statement\nSELECT ?;" in app.clipboard
        assert "-- Sample statement\nSELECT 42;" in app.clipboard

    _run(view, [row], scenario)


def test_top_queries_copy_without_a_sample_uses_the_grids_text() -> None:
    row = ["SELECT 1", "shop", "abc"]
    view = _top_queries([row])

    async def scenario(app: _Host, view: Any, pilot: Any) -> None:
        with patch.object(adm, "fetch_statement_digest_sample", lambda conn, digest: None):
            await pilot.press("g")
            await pilot.pause(0.6)
        assert "-- Normalized statement\nSELECT 1;" in app.clipboard

    _run(view, [row], scenario)


def test_plain_grid_rows_copy_as_column_value_lines() -> None:
    view = adm.UsersPerfView()
    view._grid = GridData(columns=["user", "statements"], rows=[["app", "1,234"]])
    view._table_columns = []

    async def scenario(app: _Host, view: Any, pilot: Any) -> None:
        await pilot.press("G")
        await pilot.pause(0.1)
        assert app.clipboard == "Performance Users row\n\nuser: app\nstatements: 1,234"

    _run(view, [["app", "1,234"]], scenario)


def test_a_filter_box_keeps_the_letters_g_and_f() -> None:
    async def scenario(app: _Host, view: Any, pilot: Any) -> None:
        view.action_filter()
        await pilot.pause(0.1)
        await pilot.press("g", "f")
        await pilot.pause(0.1)
        assert view.query_one(Input).value == "gf"
        assert app.clipboard == ""

    _run(adm.ProcessListView(), [PROC], scenario)


def test_every_live_table_view_can_be_copied() -> None:
    """A new grid must answer ``copy_doc`` (the default row copy or its own)."""
    seen = set()

    def walk(cls: type) -> None:
        for sub in cls.__subclasses__():
            seen.add(sub)
            walk(sub)

    walk(adm.LiveTableView)
    assert adm.ProcessListView in seen and adm.TopQueriesView in seen
    for cls in seen:
        assert cls.copy_doc is not adm.CopyMixin.copy_doc, cls.__name__


def test_error_object_is_an_incomplete_marker() -> None:
    err = DbError(ErrorCategory.OTHER, 1, "x", "m", "", "s", "E")
    assert not copy_docs.transaction_doc(TRX, "", err).complete
