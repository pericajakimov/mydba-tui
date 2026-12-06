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
    # Screen changes and the connect: no stall. (The test's own teardown, app.disconnect(),
    # joins the sampler thread on the UI thread; that is a separate finding.)
    before_teardown = text.rsplit("Screen shown: name=main_workspace via=pop", 1)[0]
    after_connect = before_teardown.split("Connected: profile=", 1)[-1]
    assert "UI stall started" not in after_connect, after_connect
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
