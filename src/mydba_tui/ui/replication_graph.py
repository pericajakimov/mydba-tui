"""
The lag graphs of the Replication tab: one line per channel, one dot per sample.

Pure functions over the history the view keeps: a list of ``Sample`` (the time of a load
and a dict that maps each channel name to its lag in seconds, ``None`` for ``NULL`` or a
channel that was not there). No widgets, no connection.

A channel keeps its palette index while the view is open (by first appearance), so its
colour does not change when another channel appears. The General tab draws every channel
that has a value in the history in one chart (of equal lines
only the first is visible); a channel tab draws
its own line.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from mydba_tui.renderers.chart import (
    ChartLine,
    SampleChart,
    palette_marker,
    palette_style,
    render_sample_chart,
    sample_columns,
)
from mydba_tui.services.replication import lag_trend
from mydba_tui.ui.replication_page import LegendItem

HISTORY_CAP = 1000
"""Samples the view keeps; the widest chart needs about a third of that (a few KB)."""

GRAPH_HEIGHT = 10
"""Rows of every replication graph (General and channels) without its two axis rows."""
Y_STEP = 40
"""The y axis ends at a multiple of this many seconds (40, 80, 120, ...), never below it."""


@dataclass(frozen=True, slots=True)
class Sample:
    """One load: when it happened and the lag of every channel."""

    time: float
    """Monotonic time of the load, in seconds (only differences are used)."""
    lags: Mapping[str, int | None]
    """Channel name to lag in seconds (``None`` for NULL)."""


LagHistory = Sequence[Sample]
"""The samples of the view, oldest first."""


def series_of(history: LagHistory, name: str) -> list[int | None]:
    """The lag of one channel in every sample (``None`` where it has no value)."""
    return [sample.lags.get(name) for sample in history]


def assign_palette(history: LagHistory, palette: dict[str, int]) -> None:
    """Give each channel of the history a palette index by first appearance (kept)."""
    for sample in history:
        for name in sample.lags:
            palette.setdefault(name, len(palette))


def channel_styles(
    names: Iterable[str], history: LagHistory, palette: dict[str, int]
) -> dict[str, str]:
    """The colour of each channel: the one of its line and its legend entry.

    Every channel gets a palette index by first appearance, also one that never has a lag
    value (it has no line, but its section title still needs a colour). The page uses
    these colours for the channel name in the summary and for the titles of its section,
    so a channel is the same colour wherever it shows.
    """
    channels = list(names)
    assign_palette(history, palette)
    for name in channels:
        palette.setdefault(name, len(palette))
    return {name: palette_style(palette[name]) for name in channels}


def shown_channels(history: LagHistory, palette: dict[str, int]) -> list[str]:
    """The channels with a value in the window, in palette order."""
    assign_palette(history, palette)
    names = [n for n in palette if any(v is not None for v in series_of(history, n))]
    return sorted(names, key=lambda n: palette[n])


def display_name(name: str) -> str:
    """The name in the legend and the summary: ``(default)`` for the unnamed channel."""
    return name or "(default)"


def lag_lines(history: LagHistory, palette: dict[str, int]) -> list[ChartLine]:
    """One chart line per shown channel, styled by its palette index."""
    return [
        ChartLine(
            display_name(name),
            [None if v is None else float(v) for v in series_of(history, name)],
            palette_style(palette[name]),
        )
        for name in shown_channels(history, palette)
    ]


def legend_items(history: LagHistory, palette: dict[str, int]) -> list[LegendItem]:
    """The legend: a marker in the line's colour, the channel and its latest lag."""
    last = history[-1].lags if history else {}
    items: list[LegendItem] = []
    for name in shown_channels(history, palette):
        if name not in last:
            value = ""
        else:
            lag = last[name]
            value = "NULL" if lag is None else f"{lag}s"
        index = palette[name]
        items.append(
            LegendItem(display_name(name), palette_style(index), palette_marker(index), value)
        )
    return items


def trends(history: LagHistory) -> dict[str, str]:
    """The trend arrow of each channel, from that channel's own series."""
    names: dict[str, None] = {}
    for sample in history:
        names.update(dict.fromkeys(sample.lags))
    result: dict[str, str] = {}
    for name in names:
        known = [v for v in series_of(history, name) if v is not None]
        result[name] = lag_trend(known)
    return result


def has_lag_value(history: LagHistory, name: str) -> bool:
    """True when the channel has a lag value in at least one sample."""
    return any(v is not None for v in series_of(history, name))


def y_top(peak: float) -> int:
    """The top of the y axis for a highest lag of ``peak`` seconds: 40, 80, 120, ..."""
    return Y_STEP * max(1, math.ceil(peak / Y_STEP))


def _draw(lines: list[ChartLine], history: LagHistory, width: int, interval: float) -> SampleChart:
    """One chart over the fixed window; the y top follows the highest lag drawn in it."""
    times = [sample.time for sample in history]
    drawn = [k for k, col in enumerate(sample_columns(times, width, interval)) if col is not None]
    peak = max(
        (v for line in lines for k in drawn if (v := line.values[k]) is not None), default=0.0
    )
    return render_sample_chart(
        lines,
        times,
        width,
        GRAPH_HEIGHT,
        interval=interval,
        unit="s",
        y_max=float(y_top(peak)),
        value_fmt=lambda v: f"{int(v)}",
    )


def lag_chart(
    history: LagHistory, palette: dict[str, int], width: int, interval: float
) -> SampleChart:
    """The General tab graph for a chart that is ``width`` cells wide, one dot per ``interval``.

    Every channel with a value is a line, in legend order. Returns an empty chart when no
    channel has a value.
    """
    lines = lag_lines(history, palette)
    if not lines:
        return SampleChart("")
    return _draw(lines, history, width, interval)


def channel_chart(
    history: LagHistory, name: str, palette: dict[str, int], width: int, interval: float
) -> SampleChart:
    """The graph of one channel tab: its own line and its own y scale, in its colour.

    Returns an empty chart when the channel has no lag value in the history.
    """
    if not has_lag_value(history, name):
        return SampleChart("")
    assign_palette(history, palette)
    palette.setdefault(name, len(palette))
    line = ChartLine(
        display_name(name),
        [None if v is None else float(v) for v in series_of(history, name)],
        palette_style(palette[name]),
    )
    return _draw([line], history, width, interval)
