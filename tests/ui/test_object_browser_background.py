"""Object Browser: schema list and dependency graph load in the background."""

import asyncio
import threading
from collections.abc import Awaitable, Callable
from typing import Any
from unittest.mock import patch

from textual.widgets import Tree

from mydba_tui.app import MyDBAApp
from mydba_tui.connection import ConnectionResult, ConnectionRole, ConnectionSet
from mydba_tui.models.profile import Profile
from mydba_tui.server import ServerInfo
from mydba_tui.services.dependencies import DependencyGraph
from mydba_tui.services.schema_details import SchemaDetailsCache
from mydba_tui.ui.screens.main_workspace import MainWorkspaceScreen
from tests.ui.latent import LatentConnection

PROFILE = Profile(name="t", host="h", username="u")


class Env:
    """A connected app with fake services; the schema list and the graph are scripted."""

    def __init__(self, delay: float = 0.0, monitoring: bool = True) -> None:
        self.latent = LatentConnection(delay)
        self.schemas = ["a", "b", "c"]
        self.graph_gate: threading.Event | None = None
        self.graph_error: Exception | None = None
        self.details = SchemaDetailsCache()
        self.details_gate: threading.Event | None = None
        self.details_error: Exception | None = None
        self.monitoring = monitoring
        self.app = MyDBAApp()

    def cset(self) -> ConnectionSet:
        cset = ConnectionSet(PROFILE)
        cset.workspace = ConnectionResult(self.latent, None, ConnectionRole.WORKSPACE, 1)
        cset.ui = ConnectionResult(self.latent, None, ConnectionRole.UI, 2)
        if self.monitoring:
            cset.monitoring = ConnectionResult(self.latent, None, ConnectionRole.MONITORING, 3)
        return cset

    def get_schemas(self, conn: Any) -> list[str]:
        result: list[str] = conn.query("schemas", list(self.schemas))
        return result

    def load_details(self, conn: Any, *args: Any, **kwargs: Any) -> SchemaDetailsCache:
        conn.query("details")
        if self.details_gate is not None:
            self.details_gate.wait(3)
        if self.details_error is not None:
            raise self.details_error
        return self.details

    def build_graph(self, conn: Any) -> DependencyGraph:
        conn.query("graph")
        if self.graph_gate is not None:
            self.graph_gate.wait(3)
        if self.graph_error is not None:
            raise self.graph_error
        return DependencyGraph()

    def connect(self) -> ConnectionSet:
        cset = self.cset()
        self.app.apply_connection(PROFILE, cset, ServerInfo(vendor="oracle", version="8.4.0"))
        return cset

    def labels(self) -> list[str]:
        return [label for _, label in self.latent.calls]


def run(
    scenario: Callable[[Env, MainWorkspaceScreen, Any], Awaitable[None]],
    delay: float = 0.0,
    monitoring: bool = True,
    env: Env | None = None,
) -> Env:
    env = env if env is not None else Env(delay, monitoring)

    async def go() -> None:
        with (
            patch("mydba_tui.ui.screens.main_workspace.get_schemas", env.get_schemas),
            patch("mydba_tui.services.dependencies.build_dependency_graph", env.build_graph),
            patch("mydba_tui.ui.screens.main_workspace.load_schema_details", env.load_details),
        ):
            async with env.app.run_test(size=(140, 40)) as pilot:
                await pilot.pause(0.3)
                env.connect()
                env.app.pop_screen()  # the profiles dialog: the Object Browser resumes
                await pilot.pause(0.6)
                screen = env.app.screen
                assert isinstance(screen, MainWorkspaceScreen)
                await scenario(env, screen, pilot)
                env.app.disconnect()
                await pilot.pause(0.1)

    asyncio.run(go())
    return env


def _names(screen: MainWorkspaceScreen) -> list[str]:
    tree = screen.query_one("#browser-tree", Tree)
    return [str(n.data["name"]) for n in tree.root.children if isinstance(n.data, dict)]


async def _leave_and_return(env: Env, pilot: Any) -> MainWorkspaceScreen:
    await env.app.push_screen("settings")
    await pilot.pause(0.3)
    env.app.pop_screen()
    await pilot.pause(0.6)
    screen = env.app.screen
    assert isinstance(screen, MainWorkspaceScreen)
    return screen


def test_show_runs_no_statement_on_the_ui_thread_and_loads_tree_and_graph() -> None:
    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        assert _names(screen) == ["a", "b", "c"]
        assert screen._dep_state == "ready"

    env = run(scenario)
    assert env.latent.main_thread_calls() == []
    assert sorted(env.labels()) == ["details", "graph", "schemas"]


def test_an_ordinary_return_keeps_tree_and_content_and_builds_nothing() -> None:
    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        tree = screen.query_one("#browser-tree", Tree)
        first = list(tree.root.children)
        screen._selected_schema, screen._selected_object = "a", "t1"
        screen = await _leave_and_return(env, pilot)
        assert list(tree.root.children) == first  # the same nodes, not rebuilt
        assert (screen._selected_schema, screen._selected_object) == ("a", "t1")

    env = run(scenario)
    assert env.labels().count("graph") == 1  # once per connection, not per return
    assert env.labels().count("details") == 1
    assert env.labels().count("schemas") == 2  # the initial load and one merge read
    assert env.latent.main_thread_calls() == []


def test_a_return_merges_the_schema_list_and_keeps_expanded_nodes() -> None:
    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        tree = screen.query_one("#browser-tree", Tree)
        node_a = tree.root.children[0]
        node_a.add_leaf("Tables (1)")
        assert isinstance(node_a.data, dict)
        node_a.data["loaded"] = True  # its children are "loaded": expanding queries nothing
        node_a.expand()
        env.schemas = ["a", "aa", "c", "d"]  # b dropped; aa and d created
        screen = await _leave_and_return(env, pilot)
        assert _names(screen) == ["a", "aa", "c", "d"]
        assert tree.root.children[0] is node_a and node_a.is_expanded
        assert [str(c.label) for c in node_a.children] == ["Tables (1)"]

    run(scenario)


def test_the_selected_schema_being_dropped_resets_the_content() -> None:
    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        screen._selected_schema, screen._selected_object = "b", "t"
        env.schemas = ["a", "c"]
        screen = await _leave_and_return(env, pilot)
        assert screen._selected_schema == "" and screen._selected_object == ""

    run(scenario)


def test_a_new_connection_set_reloads_everything() -> None:
    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        tree = screen.query_one("#browser-tree", Tree)
        first = list(tree.root.children)
        env.schemas = ["x", "y"]
        env.connect()  # a reconnect creates a new set
        screen = await _leave_and_return(env, pilot)
        assert _names(screen) == ["x", "y"]
        assert all(node not in first for node in tree.root.children)

    env = run(scenario)
    assert env.labels().count("graph") == 2


def test_r_reloads_and_rebuilds_the_graph() -> None:
    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        env.schemas = ["a", "new"]
        screen.action_refresh()
        await pilot.pause(0.6)
        assert _names(screen) == ["a", "new"]
        assert screen._dep_state == "ready"

    env = run(scenario)
    assert env.labels().count("graph") == 2


def test_dependencies_tab_shows_building_error_and_ready_states() -> None:
    texts: list[str] = []

    def select(screen: MainWorkspaceScreen) -> None:
        # A reload resets the selection, so select again before drawing the tab.
        screen._selected_schema, screen._selected_object = "a", "t"
        screen._selected_category = "tables"

    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        with patch.object(screen, "_update_tab", lambda tab, text: texts.append(text)):
            env.graph_gate = threading.Event()
            screen.action_refresh()
            await pilot.pause(0.3)
            select(screen)
            assert screen._dep_state == "building"
            screen._render_dependencies_tab()
            env.graph_gate.set()
            env.graph_gate = None
            await pilot.pause(0.5)
            assert screen._dep_state == "ready"
            env.graph_error = ValueError("boom")
            screen.action_refresh()
            await pilot.pause(0.5)
            assert screen._dep_state == "error"
            select(screen)
            screen._render_dependencies_tab()
        assert any("being built" in t for t in texts)
        assert any("Press R" in t for t in texts)

    run(scenario)


def test_without_a_monitoring_connection_the_graph_waits_for_r() -> None:
    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        assert _names(screen) == ["a", "b", "c"]  # the schema list still loads
        assert screen._dep_state == "idle"
        screen.action_refresh()  # R falls back to the UI connection
        await pilot.pause(0.6)
        assert screen._dep_state == "ready"

    env = run(scenario, monitoring=False)
    assert env.labels().count("graph") == 1
    assert env.latent.main_thread_calls() == []


def test_a_graph_for_a_connection_that_is_gone_is_dropped() -> None:
    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        stale_epoch = object()
        before = screen._dep_graph
        screen._on_graph_built(DependencyGraph(), stale_epoch, False)
        assert screen._dep_graph is before

    run(scenario)


def test_reload_after_reconnect_does_not_build_twice_for_one_connection() -> None:
    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        screen.reload_after_reconnect()  # the app calls this after every connect
        screen.reload_after_reconnect()
        await pilot.pause(0.6)
        env.connect()  # a new set: one reload, one graph build, however often it is asked
        screen.reload_after_reconnect()
        screen.reload_after_reconnect()
        await pilot.pause(0.8)

    env = run(scenario)
    assert env.labels().count("graph") == 2
