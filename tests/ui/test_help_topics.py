"""Declaring a help topic and finding it from the focus (``ui/help_topics.py``)."""

from __future__ import annotations

import asyncio

import pytest
from textual.app import App, ComposeResult
from textual.containers import Vertical
from textual.screen import ModalScreen, Screen
from textual.widgets import Input, Static, TabbedContent, TabPane

from mydba_tui.ui import help_topics
from mydba_tui.ui.help_topics import (
    DEFAULT_TOPIC,
    HelpTarget,
    declared_fallback,
    help_topic,
    registered_topics,
    resolve_topic,
)


@help_topic("t/panel")
class PanelScreen(Screen[None]):
    def compose(self) -> ComposeResult:
        with TabbedContent(id="tabs"):
            with TabPane("One", id="one"):
                yield OneView()
            with TabPane("Two", id="two"):
                yield TwoView()
        yield Input(id="outside")


@help_topic("t/one", fallback="t/panel")
class OneView(Vertical):
    def compose(self) -> ComposeResult:
        yield Input(id="in-one")


@help_topic(topics=("t/two-a", "t/two-b"))
class TwoView(Vertical):
    mode = "a"

    def help_topic_id(self) -> str | None:
        return "t/two-b" if self.mode == "b" else "t/two-a"

    def compose(self) -> ComposeResult:
        yield Input(id="in-two")


@help_topic("t/detail")
class DetailModal(ModalScreen[None]):
    def compose(self) -> ComposeResult:
        yield Input(id="in-detail")


class PlainScreen(Screen[None]):
    def compose(self) -> ComposeResult:
        yield Static("plain")


class HostApp(App[None]):
    pass


def run(coro_factory):  # type: ignore[no-untyped-def]
    asyncio.run(coro_factory())


def test_decorator_registers_ids_and_fallbacks() -> None:
    topics = registered_topics()
    assert {"t/panel", "t/one", "t/two-a", "t/two-b", "t/detail"} <= set(topics)
    assert topics["t/one"] == {f"{__name__}.OneView"}
    assert declared_fallback("t/one") == "t/panel"
    assert declared_fallback("t/panel") is None


def test_decorator_needs_a_topic() -> None:
    with pytest.raises(ValueError):
        help_topic()


def test_focus_in_a_view_gives_the_view_focus_outside_gives_the_panel() -> None:
    async def go() -> None:
        app = HostApp()
        async with app.run_test() as pilot:
            await app.push_screen(PanelScreen())
            await pilot.pause()
            screen = app.screen
            screen.query_one("#in-one", Input).focus()
            await pilot.pause()
            assert resolve_topic(screen) == HelpTarget("t/one", "t/panel")
            screen.query_one("#outside", Input).focus()
            await pilot.pause()
            assert resolve_topic(screen) == HelpTarget("t/panel")
            # the tab bar is not inside any view: the panel
            screen.set_focus(None)
            screen.query_one("Tabs").focus()
            await pilot.pause()
            assert resolve_topic(screen) == HelpTarget("t/panel")
            # nothing focused: the panel
            screen.set_focus(None)
            assert resolve_topic(screen) == HelpTarget("t/panel")

    run(go)


def test_a_view_with_a_dynamic_topic() -> None:
    async def go() -> None:
        app = HostApp()
        async with app.run_test() as pilot:
            await app.push_screen(PanelScreen())
            await pilot.pause()
            screen = app.screen
            screen.query_one(TabbedContent).active = "two"
            await pilot.pause()
            screen.query_one("#in-two", Input).focus()
            await pilot.pause()
            assert resolve_topic(screen).topic_id == "t/two-a"
            screen.query_one(TwoView).mode = "b"
            assert resolve_topic(screen).topic_id == "t/two-b"

    run(go)


def test_a_detail_modal_gives_its_own_topic() -> None:
    async def go() -> None:
        app = HostApp()
        async with app.run_test() as pilot:
            await app.push_screen(PanelScreen())
            await app.push_screen(DetailModal())
            await pilot.pause()
            assert resolve_topic(app.screen) == HelpTarget("t/detail")

    run(go)


def test_a_screen_without_a_declaration_gives_the_default() -> None:
    async def go() -> None:
        app = HostApp()
        async with app.run_test() as pilot:
            await app.push_screen(PlainScreen())
            await pilot.pause()
            assert resolve_topic(app.screen) == HelpTarget(DEFAULT_TOPIC)

    run(go)


def test_attribute_names_do_not_clash_with_textual() -> None:
    from textual.screen import Screen as S
    from textual.widget import Widget

    for name in (help_topics._ATTR_TOPIC, help_topics._ATTR_FALLBACK, help_topics._ATTR_TOPICS):
        assert not hasattr(Widget, name)
        assert not hasattr(S, name)
