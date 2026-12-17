"""Every tab and sub tab of the app has a help topic (a new tab without one fails here)."""

from __future__ import annotations

import asyncio
import functools
from collections.abc import Awaitable, Callable
from typing import Any

from textual.widget import Widget
from textual.widgets import TabbedContent, TabPane

from mydba_tui.app import MyDBAApp
from mydba_tui.helpsys.topics import HelpLibrary
from mydba_tui.ui.help_topics import _target_of
from mydba_tui.ui.screens import main_workspace as mw


def sync(fn: Callable[..., Awaitable[None]]) -> Callable[..., None]:
    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> None:
        asyncio.run(fn(*args, **kwargs))

    return wrapper


def declared_in(pane: TabPane) -> list[str]:
    """Topic ids of the declared widgets inside a tab pane (outermost first)."""
    found: list[str] = []
    for widget in pane.walk_children(Widget):
        target = _target_of(widget)
        if target is not None:
            found.append(target.topic_id)
    return found


@sync
async def test_every_administration_tab_and_performance_sub_tab_has_a_topic() -> None:
    library = HelpLibrary()
    app = MyDBAApp()
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause(0.5)
        app.push_screen("administration")
        await pilot.pause(0.5)
        screen = app.screen
        missing: list[str] = []
        panes = list(screen.query(TabPane))
        assert len(panes) >= 11 + 9  # eleven tabs and nine Performance sub tabs
        for pane in panes:
            topics = declared_in(pane)
            if not topics:
                missing.append(f"{pane.id}: no declared view")
                continue
            for topic_id in topics:
                if library.topic(topic_id) is None:
                    missing.append(f"{pane.id}: no file for {topic_id}")
        assert not missing, missing


@sync
async def test_every_monitoring_sub_tab_has_a_topic() -> None:
    library = HelpLibrary()
    app = MyDBAApp()
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause(0.5)
        app.push_screen("monitoring")
        await pilot.pause(0.5)
        panes = list(app.screen.query(TabPane))
        assert len(panes) == 4  # Overview, InnoDB, Throughput, Locks: no Replication tab
        for pane in panes:
            topics = declared_in(pane)
            assert topics, pane.id
            assert all(library.topic(t) is not None for t in topics), pane.id


@sync
async def test_the_browser_tabs_of_every_object_type_have_a_topic() -> None:
    """Each metadata tab id maps to a topic that exists; the active tab picks it."""
    library = HelpLibrary()
    cases = {
        mw._TableMetadataTabs: ("schema", "table"),
        mw._ViewMetadataTabs: ("schema", "view"),
        mw._RoutineMetadataTabs: ("schema", "proc", "PROCEDURE"),
        mw._TriggerMetadataTabs: ("schema", "trg"),
        mw._EventMetadataTabs: ("schema", "evt"),
    }
    from textual.app import App, ComposeResult

    class Host(App[None]):
        def __init__(self, widget: Widget) -> None:
            super().__init__()
            self._widget = widget

        def compose(self) -> ComposeResult:
            yield self._widget

    for cls, args in cases.items():
        host = Host(cls(*args))
        async with host.run_test(size=(120, 30)) as host_pilot:
            await host_pilot.pause(0.3)
            widget = host.query_one(cls)
            tabs = widget.query_one("#metadata-tabs", TabbedContent)
            for pane in tabs.query(TabPane):
                tabs.active = str(pane.id)
                await host_pilot.pause(0.1)
                topic_id = widget.help_topic_id()  # type: ignore[attr-defined]
                assert topic_id is not None, f"{cls.__name__} {pane.id}"
                assert library.topic(topic_id) is not None, f"{cls.__name__} {pane.id}"
