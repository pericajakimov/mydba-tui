"""The shared letter menu (``ActionMenu``) used by F2 and F6."""

from __future__ import annotations

import asyncio

import pytest
from textual.app import App
from textual.screen import Screen

from mydba_tui.ui.widgets.action_menu import ActionMenu, MenuHeading, MenuItem

ENTRIES = [
    MenuItem("export", "e", "Export last result"),
    MenuItem("clear", "l", "Clear results"),
    MenuHeading("Go to"),
    MenuItem("admin", "a", "Administration"),
]


class _Host(App[None]):
    def __init__(self) -> None:
        super().__init__()
        self.picked: list[str | None] = []

    def on_mount(self) -> None:
        self.push_screen(Screen())

    def open_menu(self) -> None:
        self.push_screen(ActionMenu("More actions", ENTRIES), self.picked.append)


def _run(steps: list[str], expected_picked: list[str | None], expected_open: bool) -> None:
    async def go() -> None:
        app = _Host()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            app.open_menu()
            await pilot.pause()
            assert isinstance(app.screen, ActionMenu)
            for step in steps:
                await pilot.press(step)
                await pilot.pause()
            assert app.picked == expected_picked
            assert isinstance(app.screen, ActionMenu) is expected_open

    asyncio.run(go())


@pytest.mark.parametrize(
    ("key", "item"), [("e", "export"), ("E", "export"), ("a", "admin"), ("L", "clear")]
)
def test_a_letter_picks_the_item_in_either_case(key: str, item: str) -> None:
    _run([key], [item], False)


def test_escape_closes_with_nothing() -> None:
    _run(["escape"], [None], False)


def test_enter_picks_the_first_item_and_down_moves() -> None:
    _run(["enter"], ["export"], False)
    _run(["down", "enter"], ["clear"], False)


def test_down_skips_the_heading() -> None:
    _run(["down", "down", "enter"], ["admin"], False)


def test_an_unknown_letter_does_nothing() -> None:
    _run(["z"], [], True)


def test_the_same_letter_twice_is_rejected() -> None:
    with pytest.raises(ValueError):
        ActionMenu("x", [MenuItem("a", "e", "one"), MenuItem("b", "E", "two")])
