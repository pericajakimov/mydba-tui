"""G (copy) on the Object Browser tabs: the text of the tab that is shown."""

from __future__ import annotations

from typing import Any

from textual.containers import Vertical
from textual.widgets import TabbedContent

from mydba_tui.services.browser import TriggerInfo
from mydba_tui.ui.screens import main_workspace as mw
from mydba_tui.ui.screens.main_workspace import MainWorkspaceScreen
from tests.ui.test_object_browser_background import Env, run


async def _open(screen: MainWorkspaceScreen, pilot: Any, category: str, name: str) -> None:
    """Show the tabs of an object (the way ``_apply_object`` does) without reading a server."""
    screen._selected_schema, screen._selected_object, screen._selected_category = (
        "shop",
        name,
        category,
    )
    screen._cp_tab_docs.clear()
    panel = screen.query_one("#content-panel", Vertical)
    await panel.remove_children()
    await panel.mount(mw._OBJECT_KINDS[category].tabs("shop", name))
    await pilot.pause(0.2)


async def _show(screen: MainWorkspaceScreen, pilot: Any, tab: str) -> None:
    screen.query_one("#metadata-tabs", TabbedContent).active = tab
    await pilot.pause(0.2)


def test_an_information_tab_copies_its_shown_text_with_a_title_line() -> None:
    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        await _open(screen, pilot, "tables", "orders")
        screen._update_tab(
            "tab-columns", "[bold]#   Name  Type[/bold]\n1   id    int\n[dim]2   note  text[/dim]"
        )
        await _show(screen, pilot, "tab-columns")
        screen._update_tab(
            "tab-columns", "[bold]#   Name  Type[/bold]\n1   id    int\n[dim]2   note  text[/dim]"
        )
        await pilot.press("g")
        await pilot.pause(0.1)
        assert (
            env.app.clipboard
            == "shop.orders: Columns\n\n#   Name  Type\n1   id    int\n2   note  text"
        )
        assert "--" not in env.app.clipboard

    run(scenario)


def test_the_ddl_tab_copies_the_ddl_as_runnable_sql() -> None:
    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        await _open(screen, pilot, "tables", "orders")
        await _show(screen, pilot, "tab-ddl")
        screen._update_tab_sql("tab-ddl", "CREATE TABLE `orders` (\n  `id` int\n) ENGINE=InnoDB")
        await pilot.press("g")
        await pilot.pause(0.1)
        assert env.app.clipboard == "CREATE TABLE `orders` (\n  `id` int\n) ENGINE=InnoDB;"

    run(scenario)


def test_a_view_definition_has_its_details_as_comments_then_the_body() -> None:
    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        await _open(screen, pilot, "views", "v_orders")
        screen._update_tab_with_body(
            "tab-general", "[dim]Definer:[/dim] app@%\n[dim]Security:[/dim] DEFINER", "SELECT 1"
        )
        await pilot.press("g")
        await pilot.pause(0.1)
        assert env.app.clipboard == (
            "-- View shop.v_orders\n-- Definer: app@%\n-- Security: DEFINER\n\nSELECT 1;"
        )

    run(scenario)


def test_the_triggers_tab_copies_each_trigger_with_its_details_as_comments() -> None:
    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        await _open(screen, pilot, "tables", "orders")
        screen._table_triggers = [
            TriggerInfo("trg_a", "INSERT", "BEFORE", "app@%", "2026-01-01", "SET NEW.a = 1"),
            TriggerInfo("trg_b", "UPDATE", "AFTER", "app@%", "2026-01-02", "SET @x = 1"),
        ]
        await _show(screen, pilot, "tab-triggers")
        screen._render_triggers_tab()
        await pilot.press("g")
        await pilot.pause(0.1)
        assert env.app.clipboard == (
            "-- Triggers of shop.orders\n\n"
            "-- Trigger trg_a (BEFORE INSERT)\n-- Definer: app@%\n-- Created: 2026-01-01\n\n"
            "SET NEW.a = 1;\n\n"
            "-- Trigger trg_b (AFTER UPDATE)\n-- Definer: app@%\n-- Created: 2026-01-02\n\n"
            "SET @x = 1;"
        )

    run(scenario)


def test_the_sample_data_tab_copies_what_is_shown() -> None:
    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        await _open(screen, pilot, "tables", "orders")
        await _show(screen, pilot, "tab-sample")
        screen._show_sample("ASC", ["id", "note"], [("1", "a"), ("2", "NULL")])
        await pilot.pause(0.1)
        await pilot.press("g")
        await pilot.pause(0.1)
        assert env.app.clipboard.startswith("shop.orders: Sample Data\n\nFirst 2 rows:")
        assert "  id: 1" in env.app.clipboard and "note: NULL" in env.app.clipboard

    run(scenario)


def test_the_copy_follows_the_shown_tab_and_resets_with_the_object() -> None:
    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        await _open(screen, pilot, "tables", "orders")
        await _show(screen, pilot, "tab-columns")
        screen._update_tab("tab-columns", "columns text")
        await _show(screen, pilot, "tab-indexes")
        screen._update_tab("tab-indexes", "indexes text")
        await pilot.press("g")
        await pilot.pause(0.1)
        assert env.app.clipboard.endswith("indexes text")
        await _open(screen, pilot, "tables", "customers")
        assert screen._cp_tab_docs == {}

    run(scenario)


def test_nothing_selected_says_so() -> None:
    async def scenario(env: Env, screen: MainWorkspaceScreen, pilot: Any) -> None:
        await pilot.press("g")
        await pilot.pause(0.1)
        assert [n.message for n in env.app._notifications][-1] == (
            "Nothing to copy: select an object first."
        )

    run(scenario)


def test_the_browser_footer_offers_g_copy() -> None:
    from mydba_tui.ui import keymap

    keys = {b.key for b in MainWorkspaceScreen.BINDINGS}  # type: ignore[union-attr]
    assert {"g", "G", "f", "F"} <= keys
    assert keymap.rows("copy")
