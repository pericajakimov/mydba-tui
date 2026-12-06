"""Navigation and screen timing lines."""

import asyncio
import re
from collections.abc import Awaitable, Callable

from mydba_tui.app import MyDBAApp
from mydba_tui.logging import nav


def test_display_names() -> None:
    class MainWorkspaceScreen: ...

    class _ExportFormatScreen: ...

    assert nav.screen_display_name(MainWorkspaceScreen()) == "main_workspace"
    assert nav.screen_display_name(_ExportFormatScreen()) == "export_format"
    assert nav.screen_display_name("profiles") == "profiles"


def test_superseded_navigation_is_logged(applog: Callable[[], str]) -> None:
    nav.reset_nav()
    nav.record_nav("push", "monitoring")
    nav.record_nav("pop")
    text = applog()
    assert "Navigation superseded: kind=push target=monitoring" in text
    assert nav.last_nav_label() == "pop"
    nav.reset_nav()


def test_push_pop_and_switch_each_log_one_shown_line(applog: Callable[[], str]) -> None:
    async def go() -> list[object]:
        results: list[object] = []
        app = MyDBAApp()
        async with app.run_test(size=(140, 40)) as pilot:
            await pilot.pause(0.5)
            nav.reset_nav()
            results.append(app.push_screen("monitoring"))
            await pilot.pause(0.5)
            results.append(app.pop_screen())
            await pilot.pause(0.5)
            results.append(app.push_screen("monitoring"))
            await pilot.pause(0.5)
            results.append(app.switch_screen("workspace"))
            await pilot.pause(0.5)
        return results

    results = asyncio.run(go())
    # The overrides return what Textual returns (something to await).
    assert all(isinstance(r, Awaitable) for r in results)
    text = applog()
    shown = re.findall(r"Screen shown: name=(\w+) via=(\w+) elapsed_ms=(\d+)", text)[-4:]
    assert [(n, v) for n, v, _ in shown] == [
        ("monitoring", "push"),
        ("profiles", "pop"),
        ("monitoring", "push"),
        ("workspace", "switch"),
    ]
    assert "Screen left: name=monitoring" in text
