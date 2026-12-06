"""Ctrl+N dismisses messages from the keyboard, on any screen."""

import asyncio

from textual.screen import Screen

from mydba_tui.app import MyDBAApp


def test_ctrl_n_dismisses_sticky_messages_on_any_screen_and_in_the_editor() -> None:
    async def go() -> None:
        app = MyDBAApp()
        async with app.run_test(size=(140, 40)) as pilot:
            await pilot.pause(0.5)
            app.notify("Statement finished after 1h.", timeout=7 * 24 * 3600)
            app.notify("Another one", timeout=7 * 24 * 3600)
            await pilot.pause(0.2)
            assert len(app._notifications) == 2
            assert app.check_action("clear_messages", ()) is True

            await pilot.press("ctrl+n")
            await pilot.pause(0.2)
            assert len(app._notifications) == 0
            assert app.check_action("clear_messages", ()) is False  # nothing to dismiss: hidden

            # Also on another screen, and while the SQL editor has the focus.
            for name in ("monitoring", "workspace"):
                app.push_screen(name)
                await pilot.pause(0.4)
                app.notify("again", timeout=7 * 24 * 3600)
                await pilot.pause(0.1)
                assert len(app._notifications) == 1, name
                await pilot.press("ctrl+n")
                await pilot.pause(0.2)
                assert len(app._notifications) == 0, name
                app.pop_screen()
                await pilot.pause(0.2)
            assert isinstance(app.screen, Screen)

    asyncio.run(go())
