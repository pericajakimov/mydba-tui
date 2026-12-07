"""SQL Workspace autocomplete never waits for the server (ui-thread-free, story 5)."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any
from unittest.mock import patch

from mydba_tui.ui.screens.workspace import WorkspaceScreen
from tests.ui.test_object_browser_background import Env


def run(scenario: Callable[[Env, WorkspaceScreen, Any], Awaitable[None]]) -> Env:
    env = Env(delay=0.2)

    async def go() -> None:
        async with env.app.run_test(size=(140, 40)) as pilot:
            await pilot.pause(0.3)
            env.connect()
            await env.app.push_screen("workspace")
            await pilot.pause(0.6)
            screen = env.app.screen
            assert isinstance(screen, WorkspaceScreen)
            env.latent.calls.clear()
            await scenario(env, screen, pilot)
            env.app.disconnect()
            await pilot.pause(0.1)

    asyncio.run(go())
    return env


def test_a_cold_cache_answers_at_once_and_fills_in_on_a_worker() -> None:
    retriggered: list[int] = []

    async def scenario(env: Env, screen: WorkspaceScreen, pilot: Any) -> None:
        app: Any = env.app
        app._autocomplete_cache = None
        with patch.object(
            WorkspaceScreen, "_retrigger_autocomplete", lambda self: retriggered.append(1)
        ):
            assert screen._get_schema_objects_cache() is None  # no waiting
            assert env.latent.main_thread_calls() == []
            screen._get_schema_objects_cache()  # a second key press: still one read
            await pilot.pause(1.2)
        assert app._autocomplete_cache is not None
        assert retriggered == [1]  # the popup is refreshed when the data arrives
        assert screen._get_schema_objects_cache() is app._autocomplete_cache

    env = run(scenario)
    assert env.latent.main_thread_calls() == []
    assert env.latent.calls  # the read happened, on a worker thread


def test_schema_dot_completion_reads_the_schema_in_the_background() -> None:
    async def scenario(env: Env, screen: WorkspaceScreen, pilot: Any) -> None:
        app: Any = env.app
        app._schema_objects_map = None
        with patch.object(WorkspaceScreen, "_retrigger_autocomplete", lambda self: None):
            assert screen._get_schema_objects_for("shop") == []
            await pilot.pause(0.7)
        assert app._schema_objects_map == {"shop": []}

    env = run(scenario)
    assert env.latent.main_thread_calls() == []


def test_a_failed_read_is_not_retried_on_every_key_press() -> None:
    async def scenario(env: Env, screen: WorkspaceScreen, pilot: Any) -> None:
        app: Any = env.app
        app._autocomplete_cache = None

        def boom(conn: Any, current_db: str) -> dict[str, list[str]]:
            conn.query("boom")
            raise ValueError("denied")

        with patch("mydba_tui.ui.screens.workspace._read_schema_objects", boom):
            screen._get_schema_objects_cache()
            await pilot.pause(0.7)
            screen._get_schema_objects_cache()
            await pilot.pause(0.5)

    env = run(scenario)
    assert env.labels().count("boom") == 1
