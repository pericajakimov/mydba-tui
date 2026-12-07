"""A slow link (0.3 s per statement) must not freeze the screen (workspace-exit-speed)."""

import asyncio
import logging
import re
from collections.abc import Callable
from typing import Any
from unittest.mock import patch

from textual.widgets import TabbedContent

from mydba_tui.app import MyDBAApp
from mydba_tui.ui.screens.main_workspace import MainWorkspaceScreen
from tests.ui.test_object_browser_background import Env

DELAY = 0.3

# A statement on the UI thread would stall it for DELAY (300 ms) per statement, and is also
# caught exactly by the main-thread call check and the "Query on UI thread" detector. The
# watchdog threshold (250 ms) is close to what mounting a screen costs when the whole suite
# loads the machine (a Monitoring or Administration mount is 150 to 260 ms), so this test
# only fails on a stall that is clearly longer than rendering.
MAX_RENDER_STALL_MS = 600


def _longest_stall_ms(text: str) -> int:
    """Longest ``UI stall ended: total_ms=N`` in the log text (0 when there is none)."""
    return max((int(ms) for ms in re.findall(r"UI stall ended: total_ms=(\d+)", text)), default=0)


def test_leaving_screens_and_opening_administration_does_not_stall_the_ui(
    applog: Callable[[], str],
) -> None:
    env = Env(delay=DELAY)

    async def go() -> None:
        with (
            patch("mydba_tui.ui.screens.main_workspace.get_schemas", env.get_schemas),
            patch("mydba_tui.services.dependencies.build_dependency_graph", env.build_graph),
        ):
            app: MyDBAApp = env.app
            logging.getLogger("mydba").setLevel(logging.DEBUG)  # the app set the settings level
            async with app.run_test(size=(160, 50)) as pilot:
                await pilot.pause(0.3)
                env.connect()  # no statement here: detection came with the connect worker
                app.pop_screen()
                await pilot.pause(1.2)
                assert isinstance(app.screen, MainWorkspaceScreen)
                for name in ("workspace", "administration", "monitoring"):
                    await app.push_screen(name)
                    await pilot.pause(0.6)
                    if name == "administration":
                        tabs: Any = app.screen.query_one("#admin-tabs", TabbedContent)
                        tabs.active = "tab-connections"
                        await pilot.pause(1.0)
                    app.pop_screen()  # back to the Object Browser
                    await pilot.pause(0.8)
                    assert isinstance(app.screen, MainWorkspaceScreen)
                app.disconnect()
                await pilot.pause(0.1)

    asyncio.run(go())
    text = applog()
    returns = re.findall(r"Screen shown: name=main_workspace via=pop elapsed_ms=(\d+)", text)
    assert len(returns) >= 3
    assert all(int(ms) < 250 for ms in returns), returns
    # Screen changes and the connect: no stall (the walk after this test covers disconnect).
    before_teardown = text.rsplit("Screen shown: name=main_workspace via=pop", 1)[0]
    after_connect = before_teardown.split("Connected: profile=", 1)[-1]
    assert _longest_stall_ms(after_connect) < MAX_RENDER_STALL_MS, after_connect
    # Administration opened with one load, the tab switch added one.
    loads = re.findall(r"load start source=(administration\.[\w-]+)", text)
    assert loads[:2] == ["administration.process", "administration.conn"], loads
    assert env.latent.main_thread_calls() == []


def test_graph_parse_on_a_worker_does_not_starve_the_ui_thread() -> None:
    """CPU work on a worker shares the interpreter lock; the UI thread must still run."""
    import threading
    import time

    from mydba_tui.services.dependencies import _parse_references

    definition = (
        "SELECT a.id, b.name FROM sales.orders a JOIN crm.customers b ON a.cid = b.id "
        "LEFT JOIN `billing`.`invoices` c ON c.oid = a.id WHERE a.created > NOW() "
        "AND b.status IN (SELECT status FROM crm.statuses) ORDER BY a.id"
    ) * 3
    done = threading.Event()

    def work() -> None:
        for _ in range(800):
            _parse_references(definition, "sales")
        done.set()

    worker = threading.Thread(target=work, name="parse-worker")
    worker.start()
    worst = 0.0
    last = time.perf_counter()
    while not done.is_set():
        time.sleep(0.01)
        now = time.perf_counter()
        worst = max(worst, now - last - 0.01)
        last = now
    worker.join()
    assert worst < 0.2, f"the UI thread was delayed {worst * 1000:.0f} ms by the parse"


def test_every_flow_on_a_slow_link_has_no_stall_and_no_ui_thread_query(
    applog: Callable[[], str],
) -> None:
    """The ui-thread-free walk (connect, browser, Administration, Workspace, Monitoring,
    reconnect, disconnect) at 0.3 s per statement: the interface never stalls."""
    from tests.ui.test_ui_thread_free import _walk

    env = Env(delay=DELAY)

    async def go() -> None:
        logging.getLogger("mydba").setLevel(logging.DEBUG)
        async with env.app.run_test(size=(160, 50)) as pilot:
            await pilot.pause(0.3)
            await _walk(env, pilot)

    asyncio.run(go())
    text = applog()
    assert "Query on UI thread" not in text
    assert _longest_stall_ms(text) < MAX_RENDER_STALL_MS, text.split("UI stall started")[1][:300]
    # Returning to the Object Browser is the spec's measure. Other screens (Administration
    # composes 11 tabs, about 200 ms on a quiet machine) are checked by "no UI stall".
    returns = [
        int(ms)
        for ms in re.findall(r"Screen shown: name=main_workspace via=pop elapsed_ms=(\d+)", text)
    ]
    assert returns and max(returns) < 250, returns
    assert env.latent.main_thread_calls() == []
