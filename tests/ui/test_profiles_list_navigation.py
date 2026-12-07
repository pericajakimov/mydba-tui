"""The Connection Manager cursor skips group headers and stops on real profiles."""

import asyncio

import pytest
from textual.app import App
from textual.widgets import ListView

from mydba_tui.config.settings import Settings
from mydba_tui.models.profile import Profile
from mydba_tui.ui.screens import profiles as profiles_module
from mydba_tui.ui.screens.profiles import ProfilesScreen


class _Host(App[None]):
    def __init__(self) -> None:
        super().__init__()
        self.settings = Settings()

    def on_mount(self) -> None:
        self.push_screen(ProfilesScreen())


def test_cursor_skips_group_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    async def scenario() -> None:
        profiles = [
            Profile(name="p1", group="PROD"),
            Profile(name="p2", group="DEV"),
            Profile(name="p3", group="PROD"),
        ]
        monkeypatch.setattr(profiles_module, "load_profiles", lambda: profiles)
        app = _Host()
        async with app.run_test() as pilot:
            await pilot.pause()
            view = app.screen.query_one("#profile-list", ListView)
            seen = [view.highlighted_child.name if view.highlighted_child else None]
            for _ in range(4):
                await pilot.press("down")
                await pilot.pause()
                seen.append(view.highlighted_child.name if view.highlighted_child else None)
            # DEV group comes first (defined order), headers are never highlighted
            assert seen[:3] == ["p2", "p1", "p3"]
            assert None not in seen
            await pilot.press("up", "up", "up", "up")
            await pilot.pause()
            assert view.highlighted_child is not None
            assert view.highlighted_child.name == "p2"

    asyncio.run(scenario())
