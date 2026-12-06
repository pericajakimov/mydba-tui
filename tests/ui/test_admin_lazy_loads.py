"""Administration loads only the shown tab (workspace-exit-speed, story 3)."""

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable

from textual.widgets import TabbedContent

from mydba_tui.app import MyDBAApp
from mydba_tui.connection import ConnectionResult, ConnectionRole, ConnectionSet
from mydba_tui.models.profile import Profile
from mydba_tui.server import ServerInfo
from tests.ui.latent import LatentConnection


def _cset(latent: LatentConnection) -> ConnectionSet:
    cset = ConnectionSet(Profile(name="t", host="h", username="u"))
    cset.workspace = ConnectionResult(latent, None, ConnectionRole.WORKSPACE, 1)
    cset.ui = ConnectionResult(latent, None, ConnectionRole.UI, 2)
    cset.monitoring = ConnectionResult(latent, None, ConnectionRole.MONITORING, 3)
    return cset


def _loads(text: str) -> list[str]:
    return re.findall(r"load start source=(administration\.[\w-]+)", text)


def _run(scenario: Callable[[MyDBAApp, TabbedContent, LatentConnection], Awaitable[None]]) -> None:
    async def go() -> None:
        latent = LatentConnection()
        app = MyDBAApp()
        logging.getLogger("mydba").setLevel(logging.DEBUG)  # the app set the settings level
        async with app.run_test(size=(160, 50)) as pilot:
            await pilot.pause(0.3)
            app.apply_connection(
                Profile(name="t", host="h", username="u"),
                _cset(latent),
                ServerInfo(vendor="oracle", version="8.4.0"),
            )
            await app.push_screen("administration")
            await pilot.pause(0.8)
            await scenario(app, app.screen.query_one("#admin-tabs", TabbedContent), latent)
            app.disconnect()
            await pilot.pause(0.1)

    asyncio.run(go())


def test_opening_starts_one_load_and_a_tab_switch_one_more(applog: Callable[[], str]) -> None:
    async def scenario(app: MyDBAApp, tabs: TabbedContent, latent: LatentConnection) -> None:
        assert _loads(applog()) == ["administration.process"]
        tabs.active = "tab-connections"
        await asyncio.sleep(0.6)
        assert _loads(applog()) == ["administration.process", "administration.conn"]

    _run(scenario)


def test_performance_loads_only_its_active_sub_tab(applog: Callable[[], str]) -> None:
    async def scenario(app: MyDBAApp, tabs: TabbedContent, latent: LatentConnection) -> None:
        tabs.active = "tab-performance"
        await asyncio.sleep(0.8)
        loaded = _loads(applog())
        assert [x for x in loaded if x.startswith("administration.perf-")] == [
            "administration.perf-stmts"
        ]

    _run(scenario)


def test_a_queued_load_of_a_left_tab_is_skipped_and_loads_on_the_next_visit(
    applog: Callable[[], str],
) -> None:
    async def scenario(app: MyDBAApp, tabs: TabbedContent, latent: LatentConnection) -> None:
        monitoring = app.monitoring_connection
        assert monitoring is not None
        monitoring.guard.acquire()  # the Monitoring connection is busy (for example a graph build)
        try:
            tabs.active = "tab-connections"  # its load queues behind the guard
            await asyncio.sleep(0.3)
            tabs.active = "tab-transactions"  # the user moves on before it ran
            await asyncio.sleep(0.3)
        finally:
            monitoring.guard.release()
        await asyncio.sleep(0.8)
        loaded = _loads(applog())
        assert "administration.conn" not in loaded  # skipped: it was left
        assert "administration.trx" in loaded
        tabs.active = "tab-connections"  # shown again: loads now
        await asyncio.sleep(0.6)
        assert "administration.conn" in _loads(applog())

    _run(scenario)


def test_refresh_key_and_returning_do_not_start_extra_loads(applog: Callable[[], str]) -> None:
    async def scenario(app: MyDBAApp, tabs: TabbedContent, latent: LatentConnection) -> None:
        before = len(_loads(applog()))
        app.screen.query_one("ProcessListView").action_refresh()  # type: ignore[attr-defined]
        await asyncio.sleep(0.5)
        assert len(_loads(applog())) == before + 1  # R on the shown tab still loads
        app.pop_screen()
        await asyncio.sleep(0.3)
        await app.push_screen("administration")
        await asyncio.sleep(0.6)
        # Back on a tab that has data (or an empty result, which reloads once): no burst.
        assert len(_loads(applog())) <= before + 2

    _run(scenario)
