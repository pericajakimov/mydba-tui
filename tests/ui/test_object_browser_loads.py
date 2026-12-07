"""Object Browser: nodes, objects, and sample data load on workers (ui-thread-free, story 4)."""

import asyncio
import threading
from collections.abc import Awaitable, Callable
from contextlib import ExitStack
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from textual.widgets import Static, Tree

from mydba_tui.ui.screens import main_workspace as mw
from mydba_tui.ui.screens.main_workspace import MainWorkspaceScreen
from tests.ui.test_object_browser_background import Env

OBJECT_GETTERS = (
    "get_table_info",
    "get_table_columns",
    "get_table_indexes",
    "get_index_sizes",
    "get_table_fk_outgoing",
    "get_table_fk_incoming",
    "get_table_triggers",
    "get_table_partitions",
    "get_table_grants",
    "get_view_info",
    "get_routine_info",
    "get_routine_params",
    "get_trigger_detail",
    "get_event_info",
)


class Fakes:
    def __init__(self, env: Env) -> None:
        self.env = env
        self.gate: threading.Event | None = None  # blocks get_table_info when set
        self.counts_error: Exception | None = None
        self.samples: list[tuple[str, list[Any]]] = []

    def counts(self, conn: Any, schema: str) -> Any:
        conn.query("counts")
        if self.counts_error is not None:
            raise self.counts_error
        return SimpleNamespace(tables=2, views=1, procedures=1, functions=1, events=1, triggers=1)

    def objects(self, conn: Any, schema: str, category: str) -> list[str]:
        conn.query(f"objects:{category}")
        return ["o1", "o2"]

    def getter(self, label: str) -> Callable[..., Any]:
        def get(conn: Any, *args: Any, **kwargs: Any) -> Any:
            conn.query(label)
            if label == "get_table_info" and self.gate is not None:
                self.gate.wait(3)
            return label

        return get

    def sample(self, conn: Any, *args: Any, **kwargs: Any) -> tuple[list[str], list[Any]]:
        conn.query("sample")
        return ["a"], [("1",)]


def run(
    scenario: Callable[[Env, Fakes, MainWorkspaceScreen, Any], Awaitable[None]], delay: float = 0.0
) -> Env:
    env = Env(delay)
    fakes = Fakes(env)

    async def go() -> None:
        with ExitStack() as stack:
            stack.enter_context(patch.object(mw, "get_schemas", env.get_schemas))
            stack.enter_context(
                patch("mydba_tui.services.dependencies.build_dependency_graph", env.build_graph)
            )
            stack.enter_context(patch.object(mw, "get_object_counts", fakes.counts))
            stack.enter_context(patch.object(mw, "get_objects", fakes.objects))
            stack.enter_context(patch.object(mw, "get_sample_data", fakes.sample))
            for name in OBJECT_GETTERS:
                stack.enter_context(patch.object(mw, name, fakes.getter(name)))
            # The tabs' rendering is not under test here (it needs real metadata objects).
            stack.enter_context(
                patch.object(MainWorkspaceScreen, "_render_general_tab", lambda self: None)
            )
            async with env.app.run_test(size=(140, 40)) as pilot:
                await pilot.pause(0.3)
                env.connect()
                env.app.pop_screen()
                await pilot.pause(0.6)
                screen = env.app.screen
                assert isinstance(screen, MainWorkspaceScreen)
                await scenario(env, fakes, screen, pilot)
                env.app.disconnect()
                await pilot.pause(0.1)

    asyncio.run(go())
    return env


def _select(screen: MainWorkspaceScreen, node: Any) -> None:
    screen.on_tree_node_selected(SimpleNamespace(node=node))  # type: ignore[arg-type]


def _panel_text(screen: MainWorkspaceScreen) -> str:
    return " ".join(str(s.render()) for s in screen.query("#content-panel Static").results(Static))


def test_expanding_nodes_shows_a_loading_leaf_then_fills_in_on_a_worker() -> None:
    async def scenario(env: Env, fakes: Fakes, screen: MainWorkspaceScreen, pilot: Any) -> None:
        tree = screen.query_one("#browser-tree", Tree)
        schema = tree.root.children[0]
        schema.expand()
        await pilot.pause(0.05)
        assert [str(c.label) for c in schema.children] == ["Loading …"]
        await pilot.pause(0.5)
        assert [str(c.label) for c in schema.children][0] == "Tables (2)"
        tables = schema.children[0]
        tables.expand()
        await pilot.pause(0.6)
        assert [str(c.label) for c in tables.children] == ["o1", "o2"]

    env = run(scenario, delay=0.2)
    assert env.latent.main_thread_calls() == []
    assert "counts" in env.labels() and "objects:tables" in env.labels()


def test_a_failed_node_load_shows_an_error_leaf_and_expanding_again_retries() -> None:
    async def scenario(env: Env, fakes: Fakes, screen: MainWorkspaceScreen, pilot: Any) -> None:
        tree = screen.query_one("#browser-tree", Tree)
        schema = tree.root.children[0]
        fakes.counts_error = ValueError("boom")
        schema.expand()
        await pilot.pause(0.4)
        assert [str(c.label) for c in schema.children] == [
            "Could not load (collapse and expand to retry)"
        ]
        assert isinstance(schema.data, dict) and not schema.data["loading"]
        fakes.counts_error = None
        schema.collapse()
        schema.expand()
        await pilot.pause(0.4)
        assert str(schema.children[0].label) == "Tables (2)"

    run(scenario)


def test_each_object_kind_shows_loading_then_its_tabs_without_a_main_thread_call() -> None:
    kinds = {
        "tables": mw._TableMetadataTabs,
        "views": mw._ViewMetadataTabs,
        "procedures": mw._RoutineMetadataTabs,
        "functions": mw._RoutineMetadataTabs,
        "triggers": mw._TriggerMetadataTabs,
        "events": mw._EventMetadataTabs,
    }

    async def scenario(env: Env, fakes: Fakes, screen: MainWorkspaceScreen, pilot: Any) -> None:
        tree = screen.query_one("#browser-tree", Tree)
        for category, tabs in kinds.items():
            node = SimpleNamespace(
                data={"type": "object", "category": category, "schema": "a", "name": "o1"}
            )
            _select(screen, node)
            assert "Loading" in _panel_text(screen)
            await pilot.pause(0.5)
            assert len(screen.query(tabs)) == 1, category
        assert tree is not None

    env = run(scenario)
    assert env.latent.main_thread_calls() == []


def test_choosing_another_object_while_one_loads_shows_only_the_later_one() -> None:
    async def scenario(env: Env, fakes: Fakes, screen: MainWorkspaceScreen, pilot: Any) -> None:
        first = SimpleNamespace(
            data={"type": "object", "category": "tables", "schema": "a", "name": "first"}
        )
        second = SimpleNamespace(
            data={"type": "object", "category": "views", "schema": "a", "name": "second"}
        )
        fakes.gate = threading.Event()
        before = env.labels().count("get_table_columns")
        _select(screen, first)  # blocks in get_table_info on its worker
        await pilot.pause(0.2)
        _select(screen, second)
        fakes.gate.set()
        await pilot.pause(0.6)
        assert len(screen.query(mw._ViewMetadataTabs)) == 1
        assert len(screen.query(mw._TableMetadataTabs)) == 0
        # The first load stopped at its next statement: it never read the columns.
        assert env.labels().count("get_table_columns") == before + 1  # only the view's

    run(scenario)


def test_sample_data_loads_in_the_background() -> None:
    shown: list[str] = []

    async def scenario(env: Env, fakes: Fakes, screen: MainWorkspaceScreen, pilot: Any) -> None:
        screen._selected_schema, screen._selected_object = "a", "o1"
        with patch.object(
            MainWorkspaceScreen, "_show_sample", lambda self, order, cols, rows: shown.append(order)
        ):
            screen.on_button_pressed(  # type: ignore[arg-type]
                SimpleNamespace(button=SimpleNamespace(id="btn-sample-last"))
            )
            await pilot.pause(0.4)

    env = run(scenario)
    assert shown == ["DESC"]
    assert env.latent.main_thread_calls() == []
