"""The schema page in the Object Browser: read once, drawn from the cache."""

import threading
from datetime import datetime
from typing import Any

from textual.widgets import Static, Tree

from mydba_tui.services.schema_details import SchemaDetails, SchemaDetailsCache, SchemaGrant
from mydba_tui.ui.copying import static_plain
from mydba_tui.ui.screens.main_workspace import MainWorkspaceScreen
from tests.ui.test_object_browser_background import Env, run


def _cache(**over: Any) -> SchemaDetailsCache:
    shop = SchemaDetails(
        name="a",
        character_set="utf8mb4",
        collation="utf8mb4_special_ci",
        tables=3,
        data_size=2048,
    )
    cache = SchemaDetailsCache(
        schemas={"a": shop},
        read_at=datetime(2026, 12, 16, 10, 0, 0),
        grants=[SchemaGrant("root", "localhost", "GLOBAL", "", "ALL")],
    )
    for key, value in over.items():
        setattr(cache, key, value)
    return cache


async def _select(screen: MainWorkspaceScreen, pilot: Any, name: str) -> None:
    tree = screen.query_one("#browser-tree", Tree)
    for node in tree.root.children:
        if isinstance(node.data, dict) and node.data.get("name") == name:
            tree.select_node(node)
            break
    await pilot.pause(0.3)


def _page(screen: MainWorkspaceScreen) -> str:
    return static_plain(screen.query_one("#schema-page-text", Static))


def test_selecting_a_schema_draws_from_the_cache_and_sends_nothing() -> None:
    seen: list[str] = []

    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        env.latent.calls.clear()
        await _select(screen, pilot, "a")
        seen.append(_page(screen))
        await _select(screen, pilot, "b")  # not in the cache
        seen.append(_page(screen))
        # Selecting also expands the node (as before): that reads the object counts
        # for the tree. Nothing is read for the schema details.
        assert all("tables_count" in label for label in env.labels())
        assert "details" not in env.labels()

    env = Env()
    env.details = _cache()
    run(scenario, env=env)
    assert "utf8mb4_special_ci" in seen[0]
    assert "read 10:00:00" in seen[0]
    assert "Not in the schema details" in seen[1]


def test_the_load_runs_once_after_connect_on_a_worker() -> None:
    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        assert screen._sd_state == "ready"

    env = run(scenario)
    assert env.labels().count("details") == 1
    assert env.latent.main_thread_calls() == []


def test_a_page_selected_while_loading_fills_in_when_the_load_ends() -> None:
    gate = threading.Event()
    seen: list[str] = []

    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        assert screen._sd_state == "loading"
        await _select(screen, pilot, "a")
        seen.append(_page(screen))
        gate.set()
        await pilot.pause(0.5)
        seen.append(_page(screen))

    env = Env()
    env.details = _cache()
    env.details_gate = gate
    run(scenario, env=env)
    assert "Loading schema details" in seen[0]
    assert "utf8mb4_special_ci" in seen[1]


def test_a_failed_load_shows_the_error_and_r_reads_again() -> None:
    seen: list[str] = []

    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        assert screen._sd_state == "error"
        await _select(screen, pilot, "a")
        seen.append(_page(screen))
        env.details_error = None
        env.details = _cache(read_at=datetime(2026, 12, 16, 11, 0, 0))
        screen.action_refresh()
        await pilot.pause(0.6)
        assert screen._sd_state == "ready"
        await _select(screen, pilot, "a")
        seen.append(_page(screen))

    env = Env()
    env.details_error = RuntimeError("no access")
    run(scenario, env=env)
    assert "no access" in seen[0]
    assert "read 11:00:00" in seen[1]
    assert env.labels().count("details") == 2


def test_copy_of_a_schema_page_waits_for_the_load_and_copies_the_page() -> None:
    gate = threading.Event()

    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        await _select(screen, pilot, "a")
        assert screen.copy_loads() == [screen._sd_load]
        assert screen.copy_doc() is None  # nothing yet
        gate.set()
        await pilot.pause(0.5)
        doc = screen.copy_doc()
        assert doc is not None
        assert doc.kind == "info"
        assert doc.text.startswith("schema a\n")
        assert "utf8mb4_special_ci" in doc.text

    env = Env()
    env.details = _cache()
    env.details_gate = gate
    run(scenario, env=env)


def test_without_a_background_connection_the_page_asks_for_r() -> None:
    seen: list[str] = []

    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        assert screen._sd_state == "idle"
        await _select(screen, pilot, "a")
        seen.append(_page(screen))

    env = Env(monitoring=False)
    run(scenario, env=env)
    assert "Press R" in seen[0]
    assert "details" not in env.labels()
