"""F1 opens the (empty) help on every screen, and closes it again."""

from __future__ import annotations

import asyncio

from mydba_tui.app import MyDBAApp
from mydba_tui.ui.widgets.help_modal import HelpModal


def test_f1_opens_help_on_every_screen_and_f1_or_escape_closes_it() -> None:
    async def go() -> None:
        app = MyDBAApp()
        async with app.run_test(size=(140, 40)) as pilot:
            await pilot.pause(0.5)
            for name in (None, "administration", "monitoring", "workspace"):
                if name:
                    app.push_screen(name)
                    await pilot.pause(0.4)
                owner = type(app.screen).__name__
                await pilot.press("f1")
                await pilot.pause(0.2)
                assert isinstance(app.screen, HelpModal), name
                assert app.screen.help_screen_name == owner
                await pilot.press("f1")  # a second press closes it
                await pilot.pause(0.2)
                assert not isinstance(app.screen, HelpModal), name
                await pilot.press("f1")
                await pilot.pause(0.2)
                assert isinstance(app.screen, HelpModal)
                await pilot.press("escape")
                await pilot.pause(0.2)
                assert not isinstance(app.screen, HelpModal), name
                if name:
                    app.pop_screen()
                    await pilot.pause(0.2)

    asyncio.run(go())


def test_help_knows_the_focused_part_of_the_workspace() -> None:
    async def go() -> None:
        app = MyDBAApp()
        async with app.run_test(size=(140, 40)) as pilot:
            await pilot.pause(0.5)
            app.push_screen("workspace")
            await pilot.pause(0.5)
            await pilot.press("f1")  # focus is in the editor
            await pilot.pause(0.2)
            assert isinstance(app.screen, HelpModal)
            assert app.screen.help_focus_path[0] == "sql-editor-inner"

    asyncio.run(go())


def test_help_text_is_empty_for_now() -> None:
    async def go() -> None:
        app = MyDBAApp()
        async with app.run_test(size=(140, 40)) as pilot:
            await pilot.pause(0.5)
            await pilot.press("f1")
            await pilot.pause(0.2)
            body = app.screen.query_one("#help-body")
            assert "not written yet" in str(body.render())

    asyncio.run(go())
