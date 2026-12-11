"""G (copy) on the Administration views that only inform: plain text, no SQL comments."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import ExitStack
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

from textual.app import App, ComposeResult
from textual.widgets import DataTable, Static

from mydba_tui.connection import ConnectionResult
from mydba_tui.services.performance import GridData
from mydba_tui.ui import copy_docs
from mydba_tui.ui.screens import administration as adm
from tests.ui.test_object_browser_background import Env


class _Host(App[None]):
    def __init__(self, view: Any) -> None:
        super().__init__()
        self.view = view
        self.db_connection = ConnectionResult(MagicMock())
        self.settings = SimpleNamespace(clipboard="off", result_format="mysql")

    def compose(self) -> ComposeResult:
        yield self.view


def _run(view: Any, scenario: Callable[[_Host, Any, Any], Awaitable[None]]) -> None:
    async def go() -> None:
        app = _Host(view)
        async with app.run_test(size=(140, 30)) as pilot:
            await pilot.pause(0.2)
            await scenario(app, view, pilot)

    asyncio.run(go())


def test_variables_row_copies_name_equals_value() -> None:
    async def scenario(app: _Host, view: Any, pilot: Any) -> None:
        view._rows = [("max_connections", "500"), ("sql_mode", "A,B")]
        view._render_table()
        view.query_one(DataTable).focus()
        await pilot.pause(0.1)
        await pilot.press("g")
        await pilot.pause(0.1)
        assert app.clipboard == "max_connections = 500"

    _run(adm.VariablesView(), scenario)


def test_status_row_with_nothing_selected_says_so() -> None:
    async def scenario(app: _Host, view: Any, pilot: Any) -> None:
        view.query_one(DataTable).focus()
        await pilot.press("g")
        await pilot.pause(0.1)
        assert [n.message for n in app._notifications] == ["No row selected."]

    _run(adm.StatusView(), scenario)


def test_the_value_modal_copies_name_equals_value() -> None:
    async def scenario(app: _Host, view: Any, pilot: Any) -> None:
        await app.push_screen(adm._KeyValueDetailScreen("gtid_executed", "uuid:1-5,\nuuid2:1-9"))
        await pilot.pause(0.1)
        await pilot.press("g")
        await pilot.pause(0.1)
        assert app.clipboard == "gtid_executed = uuid:1-5,\nuuid2:1-9"  # whole, not wrapped

    _run(adm.VariablesView(), scenario)


def test_replication_tab_copies_the_banner_and_the_details_as_plain_text() -> None:
    async def scenario(app: _Host, view: Any, pilot: Any) -> None:
        view.query_one("#repl-banner", Static).update("[green]● Healthy[/green]")
        view.query_one("#repl-lag", Static).update("graph graph graph")
        view.query_one("#repl-body", Static).update(
            "[bold]Channel[/bold] (default)\n  Source: db1:3306\n  GTID: uuid:1-5"
        )
        await pilot.pause(0.1)
        view.focus()
        await pilot.pause(0.1)
        await pilot.press("g")
        await pilot.pause(0.1)
        assert app.clipboard == (
            "Replication\n\n● Healthy\n\nChannel (default)\n  Source: db1:3306\n  GTID: uuid:1-5"
        )
        assert "--" not in app.clipboard  # information, not SQL: no comments

    _run(adm.ReplicationView(), scenario)


def test_innodb_status_tab_copies_without_the_chart() -> None:
    async def scenario(app: _Host, view: Any, pilot: Any) -> None:
        view.query_one("#ist-banner", Static).update("OK")
        view.query_one("#ist-chart", Static).update("▁▂▃")
        view.query_one("#ist-body", Static).update("History list length: 12")
        view.focus()
        await pilot.pause(0.1)
        await pilot.press("g")
        await pilot.pause(0.1)
        assert app.clipboard == "InnoDB Status\n\nOK\n\nHistory list length: 12"

    _run(adm.InnoDbStatusView(), scenario)


def test_a_view_that_is_loading_makes_the_copy_wait() -> None:
    async def scenario(app: _Host, view: Any, pilot: Any) -> None:
        view.query_one("#repl-banner", Static).update("OK")
        view._loading = True
        view.focus()
        await pilot.pause(0.1)
        await pilot.press("g")
        await pilot.pause(0.1)
        assert app.clipboard == ""
        view._loading = False
        await pilot.pause(0.5)
        assert app.clipboard == "Replication\n\nOK"

    _run(adm.ReplicationView(), scenario)


# --- breakdown modals: tables follow result_format ---------------------------------

_GRID = GridData(["user", "total"], [["app", "1,234"], ["rep", "7"]])
_DROPS = GridData(
    ["table_name", "sql_drop_index"],
    [["orders", "ALTER TABLE `shop`.`orders` DROP INDEX `a`"]],
)


def _breakdown(stack: ExitStack, env: Env) -> None:
    def view(conn: Any, sql_file: str, source: str) -> GridData:
        conn.query("breakdown")
        return _DROPS if "redundant" in sql_file else _GRID

    stack.enter_context(patch.object(adm, "fetch_view", view))
    stack.enter_context(patch.object(adm, "fetch_breakdown", lambda c, f, p, s: _GRID))


def _spec(label: str, sql_file: str, keyed: bool) -> adm._BreakdownSpec:
    return adm._BreakdownSpec(label, sql_file, "test", keyed=keyed)


def test_breakdown_modal_copies_the_shown_table_in_both_formats() -> None:
    from tests.ui.test_admin_details import run

    async def scenario(env: Env, pilot: Any) -> None:
        specs = [_spec("By user", "admin/perf/user.sql", True)]
        for fmt, first_line in (("mysql", "+------+-------+"), ("simple", "user  total")):
            env.app.settings.result_format = fmt
            modal = adm._BreakdownDetailScreen("Performance Users", ("app",), specs)
            await env.app.push_screen(modal)
            await pilot.pause(0.8)
            await pilot.press("g")
            await pilot.pause(0.1)
            lines = env.app.clipboard.split("\n")
            assert lines[0] == "Performance Users: By user"
            assert lines[2] == first_line
            assert "1,234" in env.app.clipboard
            table = modal.query_one("#detail-bd-body-0", DataTable)
            assert table.row_count == 2 and table.get_row_at(0)[1].plain == "1,234"
            assert table.get_row_at(0)[1].justify == "right"  # as in the main grids
            assert table.can_focus
            env.app.pop_screen()
            await pilot.pause(0.1)

    run(scenario, _breakdown)


def test_redundant_indexes_copy_adds_the_drop_statements_as_sql() -> None:
    from tests.ui.test_admin_details import run

    async def scenario(env: Env, pilot: Any) -> None:
        specs = [_spec("Redundant Indexes", "admin/perf/redundant.sql", False)]
        modal = adm._BreakdownDetailScreen("Redundant Indexes", (), specs)
        await env.app.push_screen(modal)
        await pilot.pause(0.8)
        await pilot.press("g")
        await pilot.pause(0.1)
        assert env.app.clipboard.endswith(
            "-- Statements\nALTER TABLE `shop`.`orders` DROP INDEX `a`;"
        )
        assert "-- | table_name" in env.app.clipboard  # the table is comments

    run(scenario, _breakdown)


def test_breakdown_doc_states() -> None:
    assert copy_docs.breakdown_doc("T", "L", GridData(["a"], [])).text == "T: L\n\nNo data."
    assert not copy_docs.breakdown_doc("T", "L", None).complete
