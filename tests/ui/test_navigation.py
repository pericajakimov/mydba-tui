"""Module keys: hops between modules (``ui/navigation.py``)."""

from __future__ import annotations

import asyncio
import functools
from collections.abc import Awaitable, Callable

from textual.app import App, ComposeResult
from textual.screen import ModalScreen, Screen
from textual.widgets import Input, Static

from mydba_tui.ui import keymap
from mydba_tui.ui.navigation import ModuleKeys, go_to_module


def sync(fn: Callable[[], Awaitable[None]]) -> Callable[[], None]:
    """Run an async test body (the project has no async pytest plugin)."""

    @functools.wraps(fn)
    def wrapper() -> None:
        asyncio.run(fn())

    return wrapper


_ALL = (
    "module.browser",
    "module.administration",
    "module.monitoring",
    "module.workspace",
    "module.connections",
)


def _module_scopes(own: str) -> tuple[str, ...]:
    return tuple(s for s in _ALL if s != f"module.{own}")


class _Base(ModuleKeys, Screen[None]):
    TITLE_TEXT = ""

    def compose(self) -> ComposeResult:
        yield Static(self.TITLE_TEXT)
        yield Input(id="box")


class FakeBrowser(_Base):
    IS_OBJECT_BROWSER = True
    BINDINGS = keymap.bindings(*_module_scopes("browser"))


class FakeAdmin(_Base):
    BINDINGS = keymap.bindings(*_module_scopes("administration"))


class FakeMonitoring(_Base):
    BINDINGS = keymap.bindings(*_module_scopes("monitoring"))


class FakeWorkspace(_Base):
    BINDINGS = keymap.bindings(*_module_scopes("workspace"))


class FakeProfiles(_Base):
    BINDINGS: list = []  # the profiles screen has its own letters, not module keys


class Dialog(ModalScreen[None]):
    def compose(self) -> ComposeResult:
        yield Input(id="dialog-box")


class HopApp(App[None]):
    SCREENS = {
        "administration": FakeAdmin,
        "monitoring": FakeMonitoring,
        "workspace": FakeWorkspace,
        "profiles": FakeProfiles,
    }

    def on_mount(self) -> None:
        self.push_screen(FakeBrowser())

    def names(self) -> list[str]:
        return [type(s).__name__ for s in self.screen_stack[1:]]  # skip the default screen


async def _focus_static(app: HopApp) -> None:
    """Focus something that does not take typing, so letters reach the bindings."""
    app.screen.set_focus(None)


@sync
async def test_browser_to_each_module_and_back_with_esc_style_pop() -> None:
    app = HopApp()
    async with app.run_test() as pilot:
        for key, expected in (
            ("a", "FakeAdmin"),
            ("m", "FakeMonitoring"),
            ("w", "FakeWorkspace"),
            ("c", "FakeProfiles"),
        ):
            await _focus_static(app)
            await pilot.press(key)
            await pilot.pause()
            assert app.names() == ["FakeBrowser", expected], key
            go_to_module(app, "browser")
            await pilot.pause()
            assert app.names() == ["FakeBrowser"]


@sync
async def test_hop_between_modules_replaces_instead_of_stacking() -> None:
    app = HopApp()
    async with app.run_test() as pilot:
        go_to_module(app, "administration")
        await pilot.pause()
        await _focus_static(app)
        await pilot.press("m")
        await pilot.pause()
        assert app.names() == ["FakeBrowser", "FakeMonitoring"]
        await _focus_static(app)
        await pilot.press("w")
        await pilot.pause()
        assert app.names() == ["FakeBrowser", "FakeWorkspace"]
        await _focus_static(app)
        await pilot.press("a")
        await pilot.pause()
        assert app.names() == ["FakeBrowser", "FakeAdmin"]
        await _focus_static(app)
        await pilot.press("b")
        await pilot.pause()
        assert app.names() == ["FakeBrowser"]


@sync
async def test_esc_style_pop_after_a_hop_lands_on_the_browser() -> None:
    app = HopApp()
    async with app.run_test() as pilot:
        go_to_module(app, "administration")
        go_to_module(app, "monitoring")
        await pilot.pause()
        app.pop_screen()
        await pilot.pause()
        assert app.names() == ["FakeBrowser"]


@sync
async def test_the_key_of_the_own_module_does_nothing() -> None:
    app = HopApp()
    async with app.run_test() as pilot:
        go_to_module(app, "administration")
        await pilot.pause()
        await _focus_static(app)
        await pilot.press("a")
        await pilot.pause()
        assert app.names() == ["FakeBrowser", "FakeAdmin"]
        go_to_module(app, "administration")
        await pilot.pause()
        assert app.names() == ["FakeBrowser", "FakeAdmin"]


@sync
async def test_workspace_over_administration_then_hop() -> None:
    """After ``T`` the stack is [browser, admin, workspace]; hops still work."""
    app = HopApp()
    async with app.run_test() as pilot:
        go_to_module(app, "administration")
        await pilot.pause()
        app.push_screen("workspace")  # what "To Workspace" does
        await pilot.pause()
        assert app.names() == ["FakeBrowser", "FakeAdmin", "FakeWorkspace"]

        go_to_module(app, "administration")  # the sender is still below: just pop
        await pilot.pause()
        assert app.names() == ["FakeBrowser", "FakeAdmin"]

        app.push_screen("workspace")
        await pilot.pause()
        go_to_module(app, "monitoring")  # the Workspace and Admin are both replaced
        await pilot.pause()
        assert app.names() == ["FakeBrowser", "FakeMonitoring"]

        app.push_screen("workspace")
        await pilot.pause()
        go_to_module(app, "browser")
        await pilot.pause()
        assert app.names() == ["FakeBrowser"]


@sync
async def test_a_screen_keeps_its_state_over_a_hop() -> None:
    app = HopApp()
    async with app.run_test() as pilot:
        go_to_module(app, "workspace")
        await pilot.pause()
        workspace = app.screen
        workspace.query_one("#box", Input).value = "my text"
        go_to_module(app, "administration")
        await pilot.pause()
        go_to_module(app, "workspace")
        await pilot.pause()
        assert app.screen is workspace
        assert app.screen.query_one("#box", Input).value == "my text"


@sync
async def test_a_letter_does_not_hop_while_an_input_has_focus() -> None:
    app = HopApp()
    async with app.run_test() as pilot:
        app.screen.query_one("#box", Input).focus()
        await pilot.press("a", "m", "w", "b", "c", "A")
        await pilot.pause()
        assert app.names() == ["FakeBrowser"]
        assert app.screen.query_one("#box", Input).value == "amwbcA"


@sync
async def test_a_letter_does_not_hop_while_a_dialog_is_open() -> None:
    app = HopApp()
    async with app.run_test() as pilot:
        app.push_screen(Dialog())
        await pilot.pause()
        await pilot.press("a", "m")
        await pilot.pause()
        assert app.names() == ["FakeBrowser", "Dialog"]


@sync
async def test_letters_work_in_both_cases() -> None:
    app = HopApp()
    async with app.run_test() as pilot:
        await _focus_static(app)
        await pilot.press("A")
        await pilot.pause()
        assert app.names() == ["FakeBrowser", "FakeAdmin"]
        await _focus_static(app)
        await pilot.press("M")
        await pilot.pause()
        assert app.names() == ["FakeBrowser", "FakeMonitoring"]


@sync
async def test_without_a_browser_the_module_is_just_shown() -> None:
    class NoBrowser(App[None]):
        SCREENS = {"administration": FakeAdmin}

    app = NoBrowser()
    async with app.run_test() as pilot:
        go_to_module(app, "administration")
        await pilot.pause()
        assert type(app.screen).__name__ == "FakeAdmin"
        go_to_module(app, "browser")  # nothing to go to; no error
        await pilot.pause()


def test_unknown_module_is_rejected() -> None:
    import pytest

    with pytest.raises(ValueError):
        go_to_module(object(), "nope")
