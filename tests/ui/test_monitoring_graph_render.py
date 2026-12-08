"""Monitoring graphs draw at the real size of their box (no sampler tick needed)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

import pytest
from textual.app import App, ComposeResult
from textual.containers import Grid
from textual.widgets import Static, TabbedContent, TabPane

from mydba_tui.ui.screens import monitoring
from mydba_tui.ui.screens.monitoring import MetricGraph, ReplicationMonView

SERIES = [float(i) for i in range(1, 30)]


class HiddenGraphApp(App[None]):
    CSS = ".mon-graphs { height: 1fr; }"

    """A graph on the second tab, so it has no size until the tab is selected."""

    def compose(self) -> ComposeResult:
        with TabbedContent(initial="one"):
            with TabPane("One", id="one"):
                yield Static("first")
            with TabPane("Two", id="two"):
                with Grid(classes="mon-graphs"):
                    yield MetricGraph(id="g")


class ReplicaApp(App[None]):
    """A Replication sub view on the second tab."""

    def compose(self) -> ComposeResult:
        with TabbedContent(initial="one"):
            with TabPane("One", id="one"):
                yield Static("first")
            with TabPane("Two", id="two"):
                yield ReplicationMonView()


@pytest.fixture
def widths(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Record the width of every chart the graph asks for."""
    seen: list[int] = []
    real: Callable[..., Any] = monitoring.render_timeseries

    def spy(series: list[float], width: int, *args: Any, **kwargs: Any) -> Any:
        seen.append(width)
        return real(series, width, *args, **kwargs)

    monkeypatch.setattr(monitoring, "render_timeseries", spy)
    return seen


def test_draw_without_size_keeps_arguments_and_resize_draws(widths: list[int]) -> None:
    async def go() -> None:
        app = HiddenGraphApp()
        async with app.run_test(size=(100, 30)) as pilot:
            graph = app.query_one("#g", MetricGraph)
            assert graph.size.width == 0
            graph.render_series("Title", SERIES, "/s", "green", 5, 300)
            await pilot.pause()
            assert widths == []
            assert graph._draw_args is not None
            assert graph.border_title == "Title"
            app.query_one(TabbedContent).active = "two"
            await pilot.pause()
            await pilot.pause()
            assert widths
            assert widths[-1] == max(graph.size.width - 2, 20)
            assert graph.size.width > 20

    asyncio.run(go())


def test_collecting_text_is_kept_without_size(widths: list[int]) -> None:
    async def go() -> None:
        app = HiddenGraphApp()
        async with app.run_test(size=(100, 30)) as pilot:
            graph = app.query_one("#g", MetricGraph)
            graph.render_series("Title", [], "/s", "green", 5, 300)
            await pilot.pause()
            assert widths == []
            assert graph.border_title == "Title"

    asyncio.run(go())


def test_replication_lag_chart_draws_after_the_tab_is_shown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import mydba_tui.ui.screens.administration as admin

    seen: list[int] = []

    def fake(series: list[int], width: int, height: int, interval: int) -> str:
        seen.append(width)
        return "chart"

    monkeypatch.setattr(admin, "_render_lag_chart", fake)

    async def go() -> None:
        app = ReplicaApp()
        async with app.run_test(size=(100, 30)) as pilot:
            view = app.query_one(ReplicationMonView)
            assert view.size.width == 0
            view._render_lag([1, 2, 3])
            await pilot.pause()
            assert seen == []
            app.query_one(TabbedContent).active = "two"
            await pilot.pause()
            await pilot.pause()
            assert seen
            assert seen[-1] == max(view.size.width - 4, 20)
            assert view.size.width > 20

    asyncio.run(go())
