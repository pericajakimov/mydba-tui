"""
Braille line-chart renderer.

Renders a numeric series as a compact line chart using Unicode braille
characters (each cell packs a 2x4 dot grid, giving sub-character resolution).
Produces a Rich Text object suitable for a Static widget — no external
charting dependency. ``render_timeseries`` draws one series (Monitoring, InnoDB
Status) over a fixed window; ``render_sample_chart`` draws several lines in one chart as
markup, one dot column per sample (the Replication lag graph).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import NamedTuple

from rich.text import Text

from mydba_tui.utils.format import format_age

# Braille dot bit positions within a cell (Unicode U+2800 base). Columns are
# 2 wide, rows are 4 tall. The bit for (col, row):
#   col 0: rows -> 0x01, 0x02, 0x04, 0x40 (top -> bottom)
#   col 1: rows -> 0x08, 0x10, 0x20, 0x80 (top -> bottom)
_BRAILLE_DOTS = (
    (0x01, 0x02, 0x04, 0x40),
    (0x08, 0x10, 0x20, 0x80),
)


def braille_line_chart(
    values: list[float],
    width: int,
    height: int,
    *,
    color: str = "cyan",
    y_max: float | None = None,
) -> Text:
    """Render values as a braille line chart.

    Args:
        values: The series (oldest first). Rendered left to right.
        width: Chart width in terminal cells (each cell = 2 dot columns).
        height: Chart height in terminal cells (each cell = 4 dot rows).
        color: Line colour.
        y_max: Optional fixed top of the y-axis; defaults to max(values).

    Returns:
        A Rich Text chart (empty Text if there is nothing to render).
    """
    if not values or width < 2 or height < 1:
        return Text()

    dot_cols = width * 2
    dot_rows = height * 4

    top = y_max if y_max is not None else max(values)
    if top <= 0:
        top = 1.0

    # Resample the series to one value per dot-column (nearest sample).
    n = len(values)
    sampled: list[float] = []
    for col in range(dot_cols):
        idx = round(col * (n - 1) / max(dot_cols - 1, 1)) if n > 1 else 0
        sampled.append(values[idx])

    # cell grid: each cell holds a braille bitmask.
    grid = [[0 for _ in range(width)] for _ in range(height)]

    def _plot(dot_col: int, value: float) -> None:
        # Map value -> dot row (0 at top). Clamp into range.
        frac = max(0.0, min(1.0, value / top))
        dot_row_from_top = int(round((1.0 - frac) * (dot_rows - 1)))
        cell_col = dot_col // 2
        cell_row = dot_row_from_top // 4
        sub_col = dot_col % 2
        sub_row = dot_row_from_top % 4
        if 0 <= cell_row < height and 0 <= cell_col < width:
            grid[cell_row][cell_col] |= _BRAILLE_DOTS[sub_col][sub_row]

    # Plot each sampled point; connect consecutive points vertically so the
    # line reads as continuous rather than as dots.
    prev_row: int | None = None
    for dot_col, value in enumerate(sampled):
        frac = max(0.0, min(1.0, value / top))
        row = int(round((1.0 - frac) * (dot_rows - 1)))
        _plot(dot_col, value)
        if prev_row is not None:
            lo, hi = sorted((prev_row, row))
            for r in range(lo, hi + 1):
                cell_col = dot_col // 2
                cell_row = r // 4
                if 0 <= cell_row < height and 0 <= cell_col < width:
                    grid[cell_row][cell_col] |= _BRAILLE_DOTS[dot_col % 2][r % 4]
        prev_row = row

    text = Text()
    for grid_row in grid:
        line = "".join(chr(0x2800 + mask) for mask in grid_row)
        text.append(line, style=color)
        text.append("\n")
    return text


def _format_ago(seconds: int) -> str:
    """Format an elapsed duration as a compact relative label (e.g. 90s, 3m, 2h)."""
    if seconds < 90:
        return f"{seconds}s"
    minutes = seconds / 60
    if minutes < 90:
        return f"{round(minutes)}m"
    return f"{round(minutes / 60)}h"


def _plot_grid(
    grid: list[list[int]],
    plots: Sequence[tuple[int, int] | None],
    width: int,
    height: int,
    max_join: int = 1,
) -> None:
    """Plot (dot_col, dot_row_from_top) points into a braille cell grid.

    Consecutive points are connected vertically so the series reads as a
    continuous line rather than dots. A ``None`` entry is a gap: the point
    after it is not joined to the one before it. Points are joined when they are at
    most ``max_join`` dot columns apart (the join is drawn in the later column).
    """

    def _set(dot_col: int, dot_row: int) -> None:
        cell_col = dot_col // 2
        cell_row = dot_row // 4
        if 0 <= cell_row < height and 0 <= cell_col < width:
            grid[cell_row][cell_col] |= _BRAILLE_DOTS[dot_col % 2][dot_row % 4]

    prev: tuple[int, int] | None = None
    for point in plots:
        if point is None:
            prev = None
            continue
        dot_col, dot_row = point
        _set(dot_col, dot_row)
        if prev is not None and 0 < dot_col - prev[0] <= max_join:
            lo, hi = sorted((prev[1], dot_row))
            for r in range(lo, hi + 1):
                _set(dot_col, r)
        prev = (dot_col, dot_row)


def render_timeseries(
    series: list[float],
    width: int,
    height: int,
    interval: int,
    window_seconds: int,
    *,
    unit: str = "",
    color: str = "cyan",
    y_max: float | None = None,
    value_fmt: Callable[[float], str] | None = None,
) -> Text:
    """Render a framed time-series chart over a fixed time window.

    The x-axis always spans ``window_seconds`` (e.g. 30 minutes). The newest
    sample sits at the right edge ("now") and the line fills from the right
    toward the left as history accumulates — the window does not grow. A
    left gutter shows the y-axis max/min; a bottom row shows the x-axis with
    ``-<window>`` on the left and ``now`` on the right.

    Args:
        series: Sample values, oldest first (one per ``interval`` seconds).
        width: Total width in cells (including the y-axis gutter).
        height: Chart height in cells (excludes the two axis label rows).
        interval: Seconds between samples; with ``window_seconds`` this fixes
            how many samples fill the window.
        window_seconds: The fixed time span of the x-axis.
        unit: Unit suffix for the y-axis labels (e.g. "/s", "%", "s").
        color: Line colour.
        y_max: Optional fixed y-axis ceiling; defaults to max(series) (min 1).
        value_fmt: Optional formatter for the y-axis numbers; defaults to a
            compact numeric format.

    Returns:
        A framed Rich Text chart (empty Text if there is no room to draw).
    """
    gutter = 7
    if width < gutter + 8 or height < 2:
        return Text()

    fmt = value_fmt or (lambda v: f"{v:.0f}" if v >= 10 else f"{v:.1f}")
    chart_w = width - gutter
    dot_cols = chart_w * 2
    dot_rows = height * 4

    # How many samples span the full window; the newest maps to the rightmost
    # dot-column and older samples step left, so the line fills right->left.
    capacity = max(window_seconds // max(interval, 1), 1)
    top = y_max if y_max is not None else (max(series) if series else 1.0)
    if top <= 0:
        top = 1.0

    grid = [[0 for _ in range(chart_w)] for _ in range(height)]

    if series:
        # Keep only what fits the window; map the newest to the right edge.
        visible = series[-capacity:]
        n = len(visible)
        plots: list[tuple[int, int]] = []
        for i, value in enumerate(visible):
            # Age in samples from the newest (0 = now), placed from the right.
            age = (n - 1) - i
            dot_col = (dot_cols - 1) - round(age * (dot_cols - 1) / max(capacity - 1, 1))
            if dot_col < 0:
                continue
            frac = max(0.0, min(1.0, value / top))
            dot_row = int(round((1.0 - frac) * (dot_rows - 1)))
            plots.append((dot_col, dot_row))
        _plot_grid(grid, plots, chart_w, height)

    out = Text()
    n_rows = height
    for i, grid_row in enumerate(grid):
        if i == 0:
            label = f"{fmt(top) + unit:>{gutter - 1}} "
        elif i == n_rows - 1:
            label = f"{fmt(0.0) + unit:>{gutter - 1}} "
        else:
            label = " " * gutter
        out.append(label, style="dim")
        out.append("".join(chr(0x2800 + mask) for mask in grid_row), style=color)
        out.append("\n")

    # X-axis frame + relative time labels (fixed window).
    out.append(" " * gutter + "└" + "─" * (chart_w - 1) + "\n", style="dim")
    left = f"-{_format_ago(window_seconds)}"
    right = "now"
    pad = max(chart_w - len(left) - len(right), 1)
    out.append(" " * gutter + left + " " * pad + right, style="dim")
    return out


# --- Several lines in one chart (replication: one line per channel) ---

PALETTE = ("$text-primary", "$text-accent", "$text-success", "$text-secondary")
"""Line styles (theme variables, so they follow the light and dark theme), in order.

The colours differ from each other on the built-in themes. ``$text-warning`` is not in it:
on ``textual-dark`` and ``textual-light`` it is the same colour as ``$text-accent`` (checked
with the theme colour systems), so two lines would look the same. ``$text-error`` is not in
it either: red means a fault.
"""

MARKERS = ("■", "▲", "●", "◆", "★", "▼")
"""Legend markers, one per line: two lines differ in the legend even when the theme gives
them colours that are close (``$text-primary`` and ``$text-secondary`` are both blue)."""


def palette_style(index: int) -> str:
    """The style of the ``index``-th line (the palette repeats after four lines)."""
    return PALETTE[index % len(PALETTE)]


def palette_marker(index: int) -> str:
    """The legend marker of the ``index``-th line; it repeats only after six lines."""
    return MARKERS[index % len(MARKERS)]


@dataclass(frozen=True, slots=True)
class ChartLine:
    """One line of a multi-line chart.

    Attributes:
        name: The name in the legend (not drawn by the chart itself).
        values: Samples, oldest first; ``None`` is a gap (no value at that moment).
        style: Markup style of the line (a theme variable such as ``$text-accent``).
    """

    name: str
    values: Sequence[float | None]
    style: str


class SampleChart(NamedTuple):
    """The result of ``render_sample_chart``."""

    markup: str
    """The chart as markup (empty when there is no room to draw)."""


def _cell_owner(candidates: Sequence[float | None]) -> int:
    """The line that owns a braille cell: the one place of the fallback rule (A2.5).

    ``candidates`` has, per line in legend order, that line's value in this cell column
    when it draws in the cell, else ``None``. The highest value owns the cell; of equal
    values only the first line in legend order is visible (later lines are not moved).
    Replaces ``_spread_lines`` (equal lines drawn apart), which was removed.

    Returns:
        The index of the owner, or -1 when no line draws in the cell.
    """
    owner = -1
    best = 0.0
    for k, value in enumerate(candidates):
        if value is not None and (owner < 0 or value > best):
            owner, best = k, value
    return owner


SAMPLE_GUTTER = 7
"""Cells of the y-axis gutter of a sample chart."""

JOIN_GAP = 1.5
"""Neighbouring samples are joined when they are at most this many intervals apart."""


def sample_dot_cols(width: int) -> int:
    """The dot columns of a sample chart that is ``width`` cells wide (two per cell)."""
    return max(width - SAMPLE_GUTTER, 0) * 2


def sample_window(width: int, interval: float) -> float:
    """The fixed time window of a sample chart: dot columns times the refresh interval."""
    return sample_dot_cols(width) * interval


def sample_columns(times: Sequence[float], width: int, interval: float) -> list[int | None]:
    """The dot column of each sample, placed by time (``None`` when it is not drawn).

    The newest sample is at the right edge; a sample ``k`` intervals older is ``k`` columns
    to the left (rounded). Samples left of column 0 are not drawn. When several samples
    share a column only the newest is drawn (the others are ``None``).
    """
    dot_cols = sample_dot_cols(width)
    if not times or dot_cols <= 0:
        return [None] * len(times)
    newest = max(times)
    step = max(interval, 1e-9)
    columns: list[int | None] = []
    taken: dict[int, int] = {}
    for index, t in enumerate(times):
        col = dot_cols - 1 - round((newest - t) / step)
        if col < 0:
            columns.append(None)
            continue
        if col in taken:
            other = taken[col]
            if t >= times[other]:
                columns[other] = None
            else:
                columns.append(None)
                continue
        taken[col] = index
        columns.append(col)
    return columns


def _sample_axis(window: float, chart_w: int) -> str:
    """The x-axis label row: the fixed window on the left, ``now`` on the right."""
    left = f"-{format_age(window)}"
    right = "now"
    pad = max(chart_w - len(left) - len(right), 1)
    return left + " " * pad + right


def render_sample_chart(
    lines: Sequence[ChartLine],
    times: Sequence[float],
    width: int,
    height: int,
    *,
    interval: float,
    unit: str = "",
    y_max: float | None = None,
    value_fmt: Callable[[float], str] | None = None,
) -> SampleChart:
    """Render several lines in one framed chart over a fixed time window.

    The window is ``dot_cols * interval`` (see ``sample_window``); it depends only on the
    width and the interval, never on the samples. Each sample is placed by its time (see
    ``sample_columns``): the newest at the right edge, one dot column per interval. Two
    neighbouring samples are joined when they are at most ``JOIN_GAP`` intervals apart; a
    longer pause stays empty. A ``None`` value is a gap: nothing is drawn and the line is
    not joined across it.

    A braille cell has one colour: a cell that several lines draw in takes the style of
    the line with the highest value in that cell column; of equal lines only the first in
    legend order is visible (see ``_cell_owner``). Every line stays at its true y value.

    Args:
        lines: The lines, in legend order; each has one value per sample.
        times: The time of each sample in seconds (any clock), oldest first; only the
            differences are used, to place the samples.
        width: Total width in cells (including the y-axis gutter).
        height: Chart height in cells (excludes the two axis label rows).
        interval: The refresh interval in seconds: the time of one dot column.
        unit: Unit suffix for the y-axis labels.
        y_max: Fixed y-axis ceiling; defaults to the highest value of any line (min 1).
        value_fmt: Formatter for the y-axis numbers.

    Returns:
        The markup (rows joined by a newline, braille cells grouped into one span per
        style); empty markup when there is no room.
    """
    gutter = SAMPLE_GUTTER
    if width < gutter + 8 or height < 2:
        return SampleChart("")

    fmt = value_fmt or (lambda v: f"{v:.0f}" if v >= 10 else f"{v:.1f}")
    chart_w = width - gutter
    dot_rows = height * 4
    columns = sample_columns(times, width, interval)
    drawn = [k for k, col in enumerate(columns) if col is not None]
    drawn.sort(key=lambda k: columns[k])  # type: ignore[arg-type,return-value]

    def value_at(line: ChartLine, k: int) -> float | None:
        """The value of ``line`` at sample ``k`` (a shorter line is padded at the old end)."""
        j = k - (len(times) - len(line.values))
        return line.values[j] if j >= 0 else None

    seen = [v for line in lines for k in drawn if (v := value_at(line, k)) is not None]
    top = y_max if y_max is not None else (max(seen) if seen else 1.0)
    if top <= 0:
        top = 1.0

    grids: list[list[list[int]]] = []
    column_values: list[dict[int, float]] = []
    for line in lines:
        grid = [[0 for _ in range(chart_w)] for _ in range(height)]
        plots: list[tuple[int, int] | None] = []
        column_value: dict[int, float] = {}
        previous: int | None = None  # the sample drawn just before, for the time gap
        for k in drawn:
            col = columns[k]
            value = value_at(line, k)
            too_far = previous is not None and times[k] - times[previous] > JOIN_GAP * interval
            previous = k
            if too_far:
                plots.append(None)
            if value is None or col is None:
                plots.append(None)
                continue
            frac = max(0.0, min(1.0, value / top))
            plots.append((col, int(round((1.0 - frac) * (dot_rows - 1)))))
            cell_col = col // 2
            column_value[cell_col] = max(column_value.get(cell_col, value), value)
        _plot_grid(grid, plots, chart_w, height, max_join=2)
        grids.append(grid)
        column_values.append(column_value)

    out_rows: list[str] = []
    for r in range(height):
        if r == 0:
            label = f"{fmt(top) + unit:>{gutter - 1}} "
        elif r == height - 1:
            label = f"{fmt(0.0) + unit:>{gutter - 1}} "
        else:
            label = " " * gutter
        cells: list[tuple[str, str]] = []  # (style, character)
        for c in range(chart_w):
            mask = 0
            candidates: list[float | None] = []
            for k, grid in enumerate(grids):
                cell = grid[r][c]
                mask |= cell
                candidates.append(column_values[k].get(c, 0.0) if cell else None)
            owner = _cell_owner(candidates)
            cells.append((lines[owner].style if owner >= 0 else "", chr(0x2800 + mask)))
        out_rows.append(f"[dim]{label}[/]" + _spans(cells))

    out_rows.append("[dim]" + " " * gutter + "└" + "─" * (chart_w - 1) + "[/]")
    out_rows.append(
        "[dim]" + " " * gutter + _sample_axis(sample_window(width, interval), chart_w) + "[/]"
    )
    return SampleChart("\n".join(out_rows))


def _spans(cells: Sequence[tuple[str, str]]) -> str:
    """Join cells into markup, one ``[style]...[/]`` span per run of the same style."""
    out: list[str] = []
    run = ""
    current = ""
    for style, char in cells:
        if style != current and run:
            out.append(f"[{current}]{run}[/]" if current else run)
            run = ""
        current = style
        run += char
    if run:
        out.append(f"[{current}]{run}[/]" if current else run)
    return "".join(out)
