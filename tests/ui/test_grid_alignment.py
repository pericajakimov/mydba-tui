"""Numeric columns are right-aligned in the Administration grids."""

import asyncio
from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock

from rich.text import Text
from textual.app import App, ComposeResult
from textual.widgets import DataTable

from mydba_tui.connection import ConnectionResult
from mydba_tui.ui.screens.administration import LiveTableView


class _StubView(LiveTableView):
    id_prefix = "stub"
    columns = ("Id", "Name", "Time")
    noun = "things"

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[tuple[str, str, str]] = [
            ("1", "alpha", "12345"),
            ("2", "beta", "6"),
            ("3", "gamma", "NULL"),
        ]

    def _fetch(self) -> list[object]:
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

    def compose(self) -> ComposeResult:
        yield _StubView()


def _run(scenario: Callable[[_Host, _StubView], Any]) -> None:
    async def go() -> None:
        app = _Host()
        async with app.run_test(size=(120, 30)) as pilot:
            await pilot.pause(0.2)
            await scenario(app, app.query_one(_StubView))

    asyncio.run(go())


async def _refresh(view: _StubView) -> None:
    view.action_refresh()
    for _ in range(300):
        if not view._loading:
            return
        await asyncio.sleep(0.02)
    raise AssertionError("the load did not finish")


def _justify(view: _StubView, row: int, col: int) -> str | None:
    table = view.query_one("#stub-table", DataTable)
    cell = table.get_row_at(row)[col]
    return cell.justify  # type: ignore[no-any-return,attr-defined]


def _header_justify(view: _StubView, col: int) -> str | None:
    table = view.query_one("#stub-table", DataTable)
    return list(table.columns.values())[col].label.justify


def test_numeric_columns_are_right_aligned_with_header() -> None:
    async def scenario(app: _Host, view: _StubView) -> None:
        await _refresh(view)
        assert _header_justify(view, 0) == "right"
        assert _header_justify(view, 1) == "left"
        assert _header_justify(view, 2) == "right"  # NULL does not break the column
        assert _justify(view, 0, 0) == "right"
        assert _justify(view, 0, 2) == "right"
        assert _justify(view, 0, 1) is None

    _run(scenario)


def test_alignment_is_stable_when_a_filter_hides_rows() -> None:
    async def scenario(app: _Host, view: _StubView) -> None:
        await _refresh(view)
        view._filter = "alpha"
        view._render_table(view._items)
        table = view.query_one("#stub-table", DataTable)
        assert table.row_count == 1
        assert _header_justify(view, 2) == "right"

    _run(scenario)


def test_a_text_value_turns_the_column_left_on_refresh() -> None:
    async def scenario(app: _Host, view: _StubView) -> None:
        await _refresh(view)
        view.rows[1] = ("2", "beta", "n/a")
        await _refresh(view)
        assert _header_justify(view, 2) == "left"
        assert _justify(view, 0, 2) is None

    _run(scenario)
