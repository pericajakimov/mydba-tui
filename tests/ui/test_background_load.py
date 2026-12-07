"""BackgroundLoad: reads on a worker over the Monitoring connection, latest wins."""

import asyncio
import threading
from collections.abc import Callable
from typing import Any

from textual.app import App, ComposeResult
from textual.widgets import Static

from mydba_tui.app import _OK
from mydba_tui.connection import ConnectionResult, ConnectionRole
from mydba_tui.ui.background import BackgroundLoad
from tests.ui.latent import LatentConnection


class _Host(App[None]):
    def __init__(self, monitoring: bool = True) -> None:
        super().__init__()
        self.latent = LatentConnection()
        self.db_connection = ConnectionResult(self.latent, None, ConnectionRole.UI, 2)
        self.monitoring_connection: Any = (
            ConnectionResult(self.latent, None, ConnectionRole.MONITORING, 3)
            if monitoring
            else None
        )
        self.lost = {role: _OK for role in ConnectionRole}

    def is_lost(self, role: ConnectionRole) -> bool:
        return self.lost[role].kind != "ok"

    def compose(self) -> ComposeResult:
        yield Static("x")


def _run(scenario: Callable[[_Host, Static], Any], monitoring: bool = True) -> None:
    async def go() -> None:
        app = _Host(monitoring)
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.pause(0.2)
            await scenario(app, app.query_one(Static))
            await pilot.pause(0.1)

    asyncio.run(go())


async def _wait(load: BackgroundLoad[Any]) -> None:
    for _ in range(200):
        if not load.running:
            return
        await asyncio.sleep(0.02)


def test_fetch_runs_off_the_main_thread_and_result_arrives_on_it() -> None:
    seen: dict[str, Any] = {}

    async def scenario(app: _Host, widget: Static) -> None:
        load: BackgroundLoad[list[int]] = BackgroundLoad(widget, "test.source")

        def fetch(conn: Any) -> list[int]:
            seen["fetch_thread"] = threading.current_thread().name
            seen["conn"] = conn
            return [1, 2, 3]

        def done(result: list[int]) -> None:
            seen["done_thread"] = threading.current_thread().name
            seen["result"] = result

        assert load.start(fetch, done, lambda exc: None, rows=len)
        await _wait(load)

    _run(scenario)
    assert seen["fetch_thread"] != threading.main_thread().name
    assert seen["done_thread"] == threading.main_thread().name
    assert seen["result"] == [1, 2, 3]


def test_latest_start_wins() -> None:
    results: list[str] = []

    async def scenario(app: _Host, widget: Static) -> None:
        load: BackgroundLoad[str] = BackgroundLoad(widget, "test.latest")
        gate = threading.Event()

        def slow(conn: Any) -> str:
            gate.wait(2)
            return "first"

        load.start(slow, results.append, lambda exc: None)
        load.start(lambda conn: "second", results.append, lambda exc: None)
        gate.set()
        await _wait(load)

    _run(scenario)
    assert results == ["second"]


def test_exception_goes_to_on_fail() -> None:
    failed: list[BaseException] = []

    async def scenario(app: _Host, widget: Static) -> None:
        load: BackgroundLoad[int] = BackgroundLoad(widget, "test.fail")

        def boom(conn: Any) -> int:
            raise ValueError("nope")

        load.start(boom, lambda r: None, failed.append)
        await _wait(load)

    _run(scenario)
    assert len(failed) == 1 and isinstance(failed[0], ValueError)


def test_no_background_connection_returns_false_unless_fallback() -> None:
    out: list[Any] = []

    async def scenario(app: _Host, widget: Static) -> None:
        load: BackgroundLoad[int] = BackgroundLoad(widget, "test.none")
        assert load.start(lambda c: 1, out.append, out.append) is False
        assert load.start(lambda c: 2, out.append, out.append, fallback_ui_connection=True)
        await _wait(load)

    _run(scenario, monitoring=False)
    assert out == [2]


def test_cancel_drops_the_result() -> None:
    out: list[Any] = []

    async def scenario(app: _Host, widget: Static) -> None:
        load: BackgroundLoad[int] = BackgroundLoad(widget, "test.cancel")
        gate = threading.Event()
        load.start(lambda c: (gate.wait(2), 1)[1], out.append, out.append)
        load.cancel()
        gate.set()
        await _wait(load)

    _run(scenario)
    assert out == []


def test_timed_line_is_written_with_the_monitoring_role(applog: Callable[[], str]) -> None:
    async def scenario(app: _Host, widget: Static) -> None:
        load: BackgroundLoad[list[int]] = BackgroundLoad(widget, "browser.test")
        load.start(lambda c: [1], lambda r: None, lambda e: None, rows=len)
        await _wait(load)

    _run(scenario)
    assert "load ok source=browser.test role=monitoring rows=1" in applog()


def test_two_keys_both_deliver_and_one_key_delivers_only_the_last() -> None:
    results: list[str] = []

    async def scenario(app: _Host, widget: Static) -> None:
        load: BackgroundLoad[str] = BackgroundLoad(widget, "test.keys")
        gate = threading.Event()

        def slow(conn: Any) -> str:
            gate.wait(2)
            return "a-old"

        load.start(slow, results.append, lambda e: None, key="a")
        load.start(lambda conn: "b", results.append, lambda e: None, key="b")
        load.start(lambda conn: "a-new", results.append, lambda e: None, key="a")
        gate.set()
        await _wait(load)

    _run(scenario)
    assert sorted(results) == ["a-new", "b"]


def test_use_ui_runs_on_the_ui_connection_and_sets_the_role() -> None:
    seen: dict[str, Any] = {}

    async def scenario(app: _Host, widget: Static) -> None:
        load: BackgroundLoad[int] = BackgroundLoad(widget, "test.ui")
        assert load.role is None
        load.start(
            lambda conn: conn.query("x", 1), lambda r: seen.update(r=r), lambda e: None, use="ui"
        )
        assert load.role is ConnectionRole.UI
        await _wait(load)

    _run(scenario)
    assert seen["r"] == 1


def test_checkpoint_stops_a_stale_fetch_without_on_fail(applog: Callable[[], str]) -> None:
    from mydba_tui.ui.background import checkpoint

    steps: list[str] = []
    failed: list[BaseException] = []
    done: list[str] = []

    async def scenario(app: _Host, widget: Static) -> None:
        load: BackgroundLoad[str] = BackgroundLoad(widget, "test.checkpoint")
        gate = threading.Event()

        def fetch(conn: Any) -> str:
            steps.append("one")
            gate.wait(2)
            checkpoint()  # replaced meanwhile: stops here
            steps.append("two")
            return "stale"

        load.start(fetch, done.append, failed.append, key="obj")
        await asyncio.sleep(0.1)
        load.start(lambda conn: "fresh", done.append, failed.append, key="obj")
        gate.set()
        await _wait(load)

    _run(scenario)
    assert steps == ["one"]
    assert done == ["fresh"] and failed == []
    text = applog()
    assert "Load cancelled: source=test.checkpoint" in text
    assert "load cancelled source=test.checkpoint" in text  # logged, at DEBUG
    assert "load error" not in text


def test_loading_text_names_what_and_the_wait() -> None:
    from mydba_tui.ui.background import LOADING, loading

    assert loading() == LOADING
    assert "shop.orders" in loading("shop.orders")
    assert "Waiting for the running SQL Workspace statement" in loading("x", waiting=True)
