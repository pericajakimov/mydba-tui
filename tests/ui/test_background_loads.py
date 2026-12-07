"""Administration data loads run on the Monitoring connection, off the UI thread."""

import asyncio
import threading
from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock

from mysql.connector import errors as me
from rich.text import Text
from textual.app import App, ComposeResult
from textual.widgets import DataTable

from mydba_tui.app import _OK, LostState
from mydba_tui.connection import ConnectionResult, ConnectionRole
from mydba_tui.ui.screens.administration import LiveTableView, _can_poll


class _View(LiveTableView):
    id_prefix = "bg"
    columns = ("Id",)
    noun = "things"

    def __init__(self) -> None:
        super().__init__()
        self.fetched_on: list[tuple[str, Any]] = []
        self.error: Exception | None = None
        self.gate: threading.Event | None = None

    def _fetch(self) -> list[object]:
        self.fetched_on.append((threading.current_thread().name, self._conn()))
        if self.gate is not None:
            self.gate.wait(5)
        if self.error is not None:
            raise self.error
        return [("1",), ("2",)]

    def _row_key(self, item: object) -> str:
        return str(item[0])  # type: ignore[index]

    def _row_cells(self, item: object) -> list[Text]:
        return [Text(str(v)) for v in item]  # type: ignore[attr-defined]

    def _matches(self, item: object, needle: str) -> bool:
        return needle in " ".join(item).lower()  # type: ignore[arg-type]


class _Host(App[None]):
    def __init__(self, monitoring: bool = True) -> None:
        super().__init__()
        self.db_connection = ConnectionResult(MagicMock(), None, ConnectionRole.UI, 2)
        self.monitoring_connection: Any = (
            ConnectionResult(MagicMock(), None, ConnectionRole.MONITORING, 3)
            if monitoring
            else None
        )
        self.lost = {role: _OK for role in ConnectionRole}
        self.connection_lost = False
        self.marked: list[tuple[Any, Any]] = []

    def is_lost(self, role: ConnectionRole) -> bool:
        return self.lost[role].kind != "ok"

    def mark_connection_lost(self, err: Any, role: Any = None) -> None:
        self.marked.append((err, role))
        self.lost[role or ConnectionRole.UI] = LostState("reconnecting", 1, 10)

    def compose(self) -> ComposeResult:
        yield _View()


def _run(scenario: Callable[[_Host, _View], Any], monitoring: bool = True) -> None:
    async def go() -> None:
        app = _Host(monitoring)
        async with app.run_test(size=(120, 30)) as pilot:
            await pilot.pause(0.3)
            view = app.query_one(_View)
            await scenario(app, view)
            await pilot.pause(0.1)

    asyncio.run(go())


def _keys(view: _View) -> list[str]:
    return [str(k.value) for k in view.query_one("#bg-table", DataTable).rows]


def test_every_load_runs_on_a_worker_over_the_monitoring_connection() -> None:
    async def scenario(app: _Host, view: _View) -> None:
        main = threading.current_thread().name
        view.fetched_on.clear()
        view.action_refresh()  # R (and the first load, and live ticks, use the same path)
        assert view._loading
        for _ in range(200):
            if not view._loading:
                break
            await asyncio.sleep(0.02)
        assert _keys(view) == ["1", "2"]
        thread, conn = view.fetched_on[-1]
        assert thread != main  # the UI thread never ran the query
        assert conn is app.monitoring_connection
        assert not view._loading

    _run(scenario)


def test_ui_thread_stays_responsive_while_a_load_is_slow() -> None:
    async def scenario(app: _Host, view: _View) -> None:
        view.gate = threading.Event()
        view.action_refresh()
        await asyncio.sleep(0.1)
        assert view._loading  # still running, and we are here: the UI did not block
        view.action_refresh()  # a second load is not stacked
        started = len(view.fetched_on)
        view.gate.set()
        for _ in range(200):
            if not view._loading:
                break
            await asyncio.sleep(0.02)
        assert not view._loading
        assert len(view.fetched_on) == started  # the second request was skipped
        assert _keys(view) == ["1", "2"]

    _run(scenario)


def test_without_a_monitoring_connection_the_load_runs_on_a_worker_over_the_ui_connection() -> None:
    async def scenario(app: _Host, view: _View) -> None:
        main = threading.current_thread().name
        view.fetched_on.clear()
        view.action_refresh()
        for _ in range(200):
            if not view._loading:
                break
            await asyncio.sleep(0.02)
        thread, conn = view.fetched_on[-1]
        assert thread != main and conn is app.db_connection  # never on the UI thread
        assert _keys(view) == ["1", "2"]

    _run(scenario, monitoring=False)


def test_a_monitoring_outage_falls_back_to_the_ui_connection() -> None:
    async def scenario(app: _Host, view: _View) -> None:
        app.lost[ConnectionRole.MONITORING] = LostState("reconnecting", 2, 10)
        view.fetched_on.clear()
        view.action_refresh()
        for _ in range(200):
            if not view._loading:
                break
            await asyncio.sleep(0.02)
        assert view.fetched_on[-1][1] is app.db_connection

    _run(scenario)


def test_lost_monitoring_connection_marks_the_monitoring_role_and_keeps_live_on() -> None:
    async def scenario(app: _Host, view: _View) -> None:
        view.action_refresh()
        await asyncio.sleep(0.2)
        assert _keys(view) == ["1", "2"]
        view._live = True
        view.error = me.OperationalError("gone", errno=2006)
        view.action_refresh()
        for _ in range(100):
            if app.marked:
                break
            await asyncio.sleep(0.02)
        assert app.marked and app.marked[0][1] is ConnectionRole.MONITORING
        assert _keys(view) == ["1", "2"]  # last rows stay readable
        assert view._live is True  # the supervisor restores it; no manual restart needed

    _run(scenario)


def test_can_poll_is_not_blocked_by_a_workspace_statement_with_a_monitoring_connection() -> None:
    async def scenario(app: _Host, view: _View) -> None:
        assert _can_poll(view)
        # Even a lost UI connection does not stop loads that use the Monitoring one.
        app.connection_lost = True
        assert _can_poll(view)
        app.lost[ConnectionRole.MONITORING] = LostState("reconnecting", 1, 10)
        assert not _can_poll(view)  # fallback path: UI connection reported lost

    _run(scenario)


def test_no_driver_call_on_the_ui_thread_during_a_background_load() -> None:
    async def scenario(app: _Host, view: _View) -> None:
        main = threading.current_thread()
        calls: list[threading.Thread] = []
        raw = app.monitoring_connection.guard  # the guard is entered on the worker only
        original = raw.hold

        def hold() -> Any:
            calls.append(threading.current_thread())
            return original()

        raw.hold = hold  # type: ignore[method-assign]
        view.action_refresh()
        await asyncio.sleep(0.3)
        assert calls and all(t is not main for t in calls)

    _run(scenario)
