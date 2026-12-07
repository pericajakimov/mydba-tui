"""The UI thread never sends a statement (ui-thread-free, story 1).

Walks the main flows against a fake connection that records the thread of every call
and checks the detector in ``log_sql`` as well.
"""

import asyncio
from types import SimpleNamespace
from typing import Any

from textual.widgets import TabbedContent, Tree

from mydba_tui.ui.screens import administration as adm
from mydba_tui.ui.screens.main_workspace import MainWorkspaceScreen
from mydba_tui.ui.screens.workspace import WorkspaceScreen
from tests.ui.test_object_browser_background import Env


async def _walk(env: Env, pilot: Any) -> None:
    app = env.app
    # Connect: the connect worker detects; apply_connection gets the result.
    env.connect()
    app.pop_screen()  # the profiles dialog: the Object Browser shows
    await pilot.pause(0.6)
    browser = app.screen
    assert isinstance(browser, MainWorkspaceScreen)

    # Object Browser: expand, select every kind of object, sample data, refresh.
    tree = browser.query_one("#browser-tree", Tree)
    for schema in list(tree.root.children)[:1]:
        schema.expand()
    await pilot.pause(0.5)
    for category in ("tables", "views", "procedures", "functions", "triggers", "events"):
        node = SimpleNamespace(
            data={"type": "object", "category": category, "schema": "a", "name": "o1"}
        )
        browser.on_tree_node_selected(SimpleNamespace(node=node))  # type: ignore[arg-type]
        await pilot.pause(0.4)
    browser.on_button_pressed(  # type: ignore[arg-type]
        SimpleNamespace(button=SimpleNamespace(id="btn-sample-first"))
    )
    await pilot.pause(0.3)
    browser.action_refresh()
    await pilot.pause(0.5)

    # Every Administration tab, a kill, and a detail dialog.
    await app.push_screen("administration")
    await pilot.pause(0.5)
    tabs = app.screen.query_one("#admin-tabs", TabbedContent)
    for pane in list(tabs.query("TabPane")):
        if pane.id and pane.id.startswith("tab-"):
            tabs.active = pane.id
            await pilot.pause(0.3)
    view = app.screen.query_one(adm.ProcessListView)
    view._run_kill(99, query_only=True)
    await pilot.pause(0.4)
    await app.push_screen(
        adm._UserDetailScreen(adm.UserAccount("Apps", "green", "u", "%", False, False, "", "x"))
    )
    await pilot.pause(0.4)
    app.pop_screen()
    app.pop_screen()
    await pilot.pause(0.3)

    # SQL Workspace: autocomplete while typing.
    await app.push_screen("workspace")
    await pilot.pause(0.4)
    ws = app.screen
    assert isinstance(ws, WorkspaceScreen)
    ws._get_schema_objects_cache()
    ws._get_schema_objects_for("a")
    await pilot.pause(0.6)
    app.pop_screen()
    await pilot.pause(0.2)

    # Monitoring, then a reconnect (a new connection set) and a disconnect.
    await app.push_screen("monitoring")
    await pilot.pause(0.6)
    app.pop_screen()
    env.connect()
    await pilot.pause(0.5)
    app.disconnect()
    await pilot.pause(0.5)


def _run(env: Env) -> None:
    async def go() -> None:
        async with env.app.run_test(size=(160, 50)) as pilot:
            await pilot.pause(0.3)
            await _walk(env, pilot)

    asyncio.run(go())


def test_no_statement_is_sent_on_the_ui_thread_with_a_monitoring_connection(
    ui_thread_queries: list[str],
) -> None:
    env = Env(delay=0.05)
    _run(env)
    assert env.latent.calls, "the flows did talk to the server (on workers)"
    assert env.latent.main_thread_calls() == []
    assert ui_thread_queries == []


def test_no_statement_is_sent_on_the_ui_thread_in_single_connection_mode(
    ui_thread_queries: list[str],
) -> None:
    env = Env(delay=0.05, monitoring=False)
    _run(env)
    assert env.latent.main_thread_calls() == []
    assert ui_thread_queries == []
