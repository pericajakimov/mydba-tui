"""Tests for LiveTableView failure handling (lost connection, unavailable, access)."""

import asyncio
from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock

from mysql.connector import errors as me
from rich.text import Text
from textual.app import App, ComposeResult
from textual.widgets import DataTable, Static

from mydba_tui.connection import ConnectionResult
from mydba_tui.ui.screens.administration import LiveTableView


class _StubView(LiveTableView):
    id_prefix = "stub"
    columns = ("Id", "Name")
    noun = "things"

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[tuple[str, str]] = [("1", "a"), ("2", "b")]
        self.error: Exception | None = None

    def _fetch(self) -> list[object]:
        if self.error is not None:
            raise self.error
        return list(self.rows)

    def _row_key(self, item: object) -> str:
        return str(item[0])  # type: ignore[index]

    def _row_cells(self, item: object) -> list[Text]:
        return [Text(str(v)) for v in item]  # type: ignore[attr-defined]

    def _matches(self, item: object, needle: str) -> bool:
        return needle in " ".join(item).lower()  # type: ignore[arg-type]


class _Host(App[None]):
    def __init__(self) -> None:
        super().__init__()
        self.db_connection = ConnectionResult(MagicMock())
        self.connection_lost = False
        self.lost_errors: list[Any] = []

    def mark_connection_lost(self, err: Any, role: Any = None) -> None:
        self.connection_lost = True
        self.lost_errors.append(err)

    def compose(self) -> ComposeResult:
        yield _StubView()


def _run(scenario: Callable[[_Host, _StubView], Any]) -> None:
    async def go() -> None:
        app = _Host()
        async with app.run_test(size=(120, 30)) as pilot:
            await pilot.pause(0.2)
            view = app.query_one(_StubView)
            await scenario(app, view)

    asyncio.run(go())


async def _refresh(view: _StubView) -> None:
    """Refresh and wait for the load (it runs on a worker thread, never inline)."""
    view.action_refresh()
    for _ in range(300):
        if not view._loading:
            return
        await asyncio.sleep(0.02)
    raise AssertionError("the load did not finish")


def _row_keys(view: _StubView) -> list[str]:
    table = view.query_one("#stub-table", DataTable)
    return [str(k.value) for k in table.rows]


def _info(view: _StubView) -> str:
    return str(view.query_one("#stub-info", Static).render())


def test_connection_lost_keeps_rows_stops_live_and_marks_app() -> None:
    async def scenario(app: _Host, view: _StubView) -> None:
        await _refresh(view)
        assert _row_keys(view) == ["1", "2"]
        view._live = True
        view.error = me.OperationalError("gone", errno=2006)
        await _refresh(view)
        assert _row_keys(view) == ["1", "2"]  # last rows stay readable
        assert view._live is False
        assert app.connection_lost and len(app.lost_errors) == 1
        assert "Connection lost" in _info(view)
        assert "reconnect" in _info(view).lower()

    _run(scenario)


def test_access_denied_clears_table_and_shows_placeholder() -> None:
    async def scenario(app: _Host, view: _StubView) -> None:
        await _refresh(view)
        view.error = me.DatabaseError(
            "Access denied; you need (at least one of) the PROCESS privilege(s)",
            errno=1227,
        )
        await _refresh(view)
        assert _row_keys(view) == ["__unavailable__"]
        assert view._selected_item() is None  # placeholder is not a real item
        assert "Access denied" in _info(view)
        assert "PROCESS" in _info(view)
        assert not app.connection_lost

    _run(scenario)


def test_unavailable_then_recovery_restores_rows() -> None:
    async def scenario(app: _Host, view: _StubView) -> None:
        view.error = me.DatabaseError("Table 'sys.x' doesn't exist", errno=1146)
        await _refresh(view)
        assert _row_keys(view) == ["__unavailable__"]
        assert "sys schema" in _info(view)
        view.error = None
        await _refresh(view)
        assert _row_keys(view) == ["1", "2"]
        assert "2" in _info(view) and "things" in _info(view)

    _run(scenario)


def test_other_error_keeps_rows_and_shows_message() -> None:
    async def scenario(app: _Host, view: _StubView) -> None:
        await _refresh(view)
        view.error = me.DatabaseError("weird [bold]failure[/bold]", errno=1064)
        await _refresh(view)
        assert _row_keys(view) == ["1", "2"]
        assert "weird" in _info(view)

    _run(scenario)


def test_empty_success_is_not_unavailable() -> None:
    async def scenario(app: _Host, view: _StubView) -> None:
        view.rows = []
        await _refresh(view)
        assert _row_keys(view) == []
        assert "0" in _info(view) and "things" in _info(view)

    _run(scenario)


def test_timer_tick_skips_fetch_while_connection_lost() -> None:
    async def scenario(app: _Host, view: _StubView) -> None:
        calls: list[int] = []
        view.action_refresh = lambda: calls.append(1)  # type: ignore[method-assign]
        view._live = True
        app.connection_lost = True
        view._on_refresh_tick()
        assert calls == []

    _run(scenario)
