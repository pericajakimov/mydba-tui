"""The Profile Groups screen: add, edit (rename moves profiles), delete, move."""

import asyncio

from textual.app import App
from textual.widgets import Input, ListView

from mydba_tui.config.profiles import (
    load_profile_groups,
    load_profiles,
    save_profile_groups,
    save_profiles,
)
from mydba_tui.models.profile import Profile, ProfileGroup
from mydba_tui.ui.screens.groups import GroupFormScreen, GroupsScreen
from mydba_tui.ui.screens.profiles import ProfilesScreen


class _Host(App[None]):
    def __init__(self) -> None:
        super().__init__()
        save_profile_groups([ProfileGroup("A", "red"), ProfileGroup("B", "green")])

    def on_mount(self) -> None:
        self.push_screen(GroupsScreen())


def _names(app: _Host) -> list[str]:
    return [g.name for g in load_profile_groups()]


def _selected(app: _Host) -> str | None:
    item = app.screen.query_one("#group-list", ListView).highlighted_child
    return item.name if item else None


def test_move_down_and_up_saves_order() -> None:
    async def scenario() -> None:
        app = _Host()
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("shift+down")
            await pilot.pause()
            assert _names(app) == ["B", "A"]
            assert _selected(app) == "A"
            await pilot.press("shift+up")
            await pilot.pause()
            assert _names(app) == ["A", "B"]

    asyncio.run(scenario())


def test_add_group_through_form() -> None:
    async def scenario() -> None:
        app = _Host()
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("a")
            await pilot.pause()
            assert isinstance(app.screen, GroupFormScreen)
            app.screen.query_one("#input-group-name", Input).value = "New"
            app.screen.query_one("#input-group-color", Input).value = "#112233"
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, GroupsScreen)
            assert _names(app) == ["A", "B", "New"]
            saved = load_profile_groups()
            assert (saved[2].name, saved[2].color) == ("New", "#112233")

    asyncio.run(scenario())


def test_form_rejects_duplicate_name_and_bad_colour() -> None:
    async def scenario() -> None:
        app = _Host()
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("a")
            await pilot.pause()
            form = app.screen
            form.query_one("#input-group-name", Input).value = "A"
            await pilot.press("enter")
            await pilot.pause()
            assert app.screen is form
            form.query_one("#input-group-name", Input).value = "C"
            form.query_one("#input-group-color", Input).value = "bogus"
            await pilot.press("enter")
            await pilot.pause()
            assert app.screen is form
            assert _names(app) == ["A", "B"]

    asyncio.run(scenario())


def test_rename_moves_profiles() -> None:
    async def scenario() -> None:
        save_profiles([Profile(name="p1", group="A"), Profile(name="p2", group="B")])
        app = _Host()
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("e")
            await pilot.pause()
            app.screen.query_one("#input-group-name", Input).value = "Renamed"
            await pilot.press("enter")
            await pilot.pause()
            assert _names(app) == ["Renamed", "B"]
            assert [p.group for p in load_profiles()] == ["Renamed", "B"]

    asyncio.run(scenario())


def test_delete_asks_and_keeps_profiles_and_refuses_last_group() -> None:
    async def scenario() -> None:
        save_profiles([Profile(name="p1", group="A")])
        app = _Host()
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("d")
            await pilot.pause()
            await pilot.press("tab", "enter")  # focus Yes, confirm
            await pilot.pause()
            assert _names(app) == ["B"]
            assert [p.group for p in load_profiles()] == ["A"]  # profile untouched
            await pilot.press("d")  # last group: refused, no dialog
            await pilot.pause()
            assert isinstance(app.screen, GroupsScreen)
            assert _names(app) == ["B"]

    asyncio.run(scenario())


def test_g_opens_groups_from_profiles_screen() -> None:
    class Host(_Host):
        def on_mount(self) -> None:
            self.push_screen(ProfilesScreen())

    async def scenario() -> None:
        app = Host()
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("g")
            await pilot.pause()
            assert isinstance(app.screen, GroupsScreen)
            await pilot.press("escape")
            await pilot.pause()
            assert isinstance(app.screen, ProfilesScreen)

    asyncio.run(scenario())
