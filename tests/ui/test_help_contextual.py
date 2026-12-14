"""``F1`` opens the help topic that matches the focused part of the real screens."""

from __future__ import annotations

import asyncio
import functools
from collections.abc import Awaitable, Callable
from typing import Any

from textual.widgets import DataTable, TabbedContent

from mydba_tui.app import MyDBAApp
from mydba_tui.ui.screens.administration import AdministrationScreen, ProcessListView
from mydba_tui.ui.screens.help_browser import HelpBrowser


def sync(fn: Callable[..., Awaitable[None]]) -> Callable[..., None]:
    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> None:
        asyncio.run(fn(*args, **kwargs))

    return wrapper


async def open_help(app: MyDBAApp, pilot: Any) -> HelpBrowser:
    await pilot.press("f1")
    await pilot.pause(0.5)
    assert isinstance(app.screen, HelpBrowser)
    return app.screen


@sync
async def test_f1_in_the_process_list_opens_its_topic_and_on_the_tab_bar_the_panel() -> None:
    app = MyDBAApp()
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause(0.5)
        app.push_screen("administration")
        await pilot.pause(0.5)
        screen = app.screen
        assert isinstance(screen, AdministrationScreen)
        assert screen.query_one("#admin-tabs", TabbedContent).active == "tab-processlist"

        # focus inside the Process List tab
        screen.query_one(ProcessListView).query_one(DataTable).focus()
        await pilot.pause(0.2)
        browser = await open_help(app, pilot)
        current = browser.current_topic()
        assert current is not None and current.id == "administration/process-list"
        await pilot.press("escape")
        await pilot.pause(0.3)

        # focus on the tab bar: the panel
        screen.query_one("#admin-tabs").query_one("Tabs").focus()
        await pilot.pause(0.2)
        browser = await open_help(app, pilot)
        current = browser.current_topic()
        assert current is not None and current.id == "administration/panel"
        await pilot.press("escape")


@sync
async def test_f1_on_the_start_screen_opens_the_profiles_topic() -> None:
    app = MyDBAApp()
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause(0.5)
        browser = await open_help(app, pilot)
        current = browser.current_topic()
        assert current is not None and current.id == "connections/profiles"


@sync
async def test_f1_on_a_dialog_without_its_own_topic_opens_first_steps() -> None:
    from mydba_tui.ui.widgets.confirm_dialog import ConfirmDialog

    app = MyDBAApp()
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause(0.5)
        app.push_screen(ConfirmDialog("Sure?"))
        await pilot.pause(0.3)
        browser = await open_help(app, pilot)
        current = browser.current_topic()
        assert current is not None and current.id == "getting-started/first-steps"


@sync
async def test_every_shipped_topic_opens_without_an_error_page() -> None:
    """Each help file draws (placeholders, Markdown) and has its callouts styled."""
    from mydba_tui.helpsys.topics import HelpLibrary
    from mydba_tui.ui.widgets.help_page import HelpPage

    library = HelpLibrary()
    app = MyDBAApp()
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause(0.5)
        browser = await open_help(app, pilot)
        for topic in library.ordered():
            await browser.open_topic(topic.id, via="test", record=False)
            page = browser.query_one(HelpPage)
            source = page.markdown.source
            assert "Help file problem" not in source, topic.id
            assert source.startswith(f"# {topic.title}"), topic.id
            assert "{keys" not in source, topic.id
        # the search finds a known topic by a word of its text
        hits = browser._hp_index.search("blocking transaction")
        assert hits and hits[0].topic.id == "guides/find-blocking-transaction"
