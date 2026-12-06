"""Live timers must not query from hidden screens or while the connection is busy.

Regression for a crash: Textual keeps timers running on installed screens after
the user leaves them, so Monitoring (live by default) kept sampling the shared
connection while the SQL Workspace ran a long statement on its worker thread.
"""

import asyncio
import threading
from typing import Any
from unittest.mock import MagicMock

import pytest
from textual.app import App, ComposeResult
from textual.screen import ModalScreen, Screen
from textual.widgets import Static

from mydba_tui.connection import ConnectionResult
from mydba_tui.ui.screens.administration import _can_poll, _screen_is_visible


class _Plain(Screen[None]):
    def compose(self) -> ComposeResult:
        yield Static("plain", id="probe")


class _Other(Screen[None]):
    def compose(self) -> ComposeResult:
        yield Static("other")


class _Modal(ModalScreen[None]):
    def compose(self) -> ComposeResult:
        yield Static("modal")


class _Host(App[None]):
    SCREENS = {"plain": _Plain, "other": _Other}

    def __init__(self) -> None:
        super().__init__()
        self.db_connection = ConnectionResult(MagicMock())
        self.connection_lost = False


def _run(scenario: Any) -> None:
    async def go() -> None:
        app = _Host()
        async with app.run_test() as pilot:
            await scenario(app, pilot)

    asyncio.run(go())


def test_screen_visibility_tracks_the_stack() -> None:
    async def scenario(app: _Host, pilot: Any) -> None:
        app.push_screen("plain")
        await pilot.pause(0.05)
        probe = app.screen.query_one("#probe")
        assert _screen_is_visible(probe)

        app.push_screen(_Modal())  # a modal on top still shows the screen behind it
        await pilot.pause(0.05)
        assert _screen_is_visible(probe)
        app.pop_screen()

        app.push_screen("other")  # a full screen on top hides it
        await pilot.pause(0.05)
        assert not _screen_is_visible(probe)

        app.pop_screen()
        app.pop_screen()  # popped but still installed (like Monitoring after Esc)
        await pilot.pause(0.05)
        assert not _screen_is_visible(probe)

    _run(scenario)


def test_can_poll_false_when_busy_or_lost() -> None:
    async def scenario(app: _Host, pilot: Any) -> None:
        app.push_screen("plain")
        await pilot.pause(0.05)
        probe = app.screen.query_one("#probe")
        assert _can_poll(probe)

        held, release = threading.Event(), threading.Event()

        def worker() -> None:
            with app.db_connection.guard.hold():
                held.set()
                release.wait(5)

        thread = threading.Thread(target=worker)
        thread.start()
        try:
            assert held.wait(5)
            assert not _can_poll(probe)  # a Workspace statement owns the connection
        finally:
            release.set()
            thread.join()
        assert _can_poll(probe)

        app.connection_lost = True
        assert not _can_poll(probe)

    _run(scenario)


def test_monitoring_fallback_tick_skips_when_it_may_not_poll(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without a Monitoring connection the screen samples on its own timer, but
    only while it may poll (visible, connected, not busy)."""
    import mydba_tui.ui.screens.monitoring as mon

    sampler = MagicMock(paused=False)
    monkeypatch.setattr(mon.MonitoringScreen, "_sampler", property(lambda self: sampler))
    screen = mon.MonitoringScreen()
    calls: list[int] = []
    screen._in_fallback = lambda: True  # type: ignore[method-assign]
    screen._sample_fallback = lambda: calls.append(1)  # type: ignore[method-assign]
    screen.redraw = lambda: None  # type: ignore[method-assign]
    monkeypatch.setattr(mon, "_can_poll", lambda _w: False)
    screen._on_fallback_tick()
    assert calls == []
    monkeypatch.setattr(mon, "_can_poll", lambda _w: True)
    screen._on_fallback_tick()
    assert calls == [1]
    # Paused, or a Monitoring connection exists: the screen does not sample itself.
    sampler.paused = True
    screen._on_fallback_tick()
    sampler.paused = False
    screen._in_fallback = lambda: False  # type: ignore[method-assign]
    screen._on_fallback_tick()
    assert calls == [1]
