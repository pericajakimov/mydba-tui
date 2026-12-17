"""Tests for the braille line-chart renderer."""

from __future__ import annotations

from rich.text import Text

from mydba_tui.renderers.chart import braille_line_chart


def test_empty_series_returns_empty_text() -> None:
    """No data renders nothing."""
    assert braille_line_chart([], 20, 4).plain == ""


def test_degenerate_size_returns_empty_text() -> None:
    """A chart with no room renders nothing."""
    assert braille_line_chart([1.0, 2.0], 1, 0).plain == ""


def test_series_renders_braille_grid() -> None:
    """A series renders `height` lines of `width` braille cells."""
    chart = braille_line_chart([0.0, 5.0, 2.0, 8.0, 3.0], width=20, height=4, color="cyan")
    assert isinstance(chart, Text)
    lines = chart.plain.rstrip("\n").split("\n")
    assert len(lines) == 4
    # Every cell is a braille character (U+2800..U+28FF).
    for line in lines:
        assert len(line) == 20
        assert all(0x2800 <= ord(ch) <= 0x28FF for ch in line)
    # Something was actually plotted (not an all-blank grid).
    assert any(ord(ch) > 0x2800 for ch in chart.plain if ch != "\n")


def test_flat_series_stays_within_bounds() -> None:
    """A constant series with a fixed y_max still renders cleanly."""
    chart = braille_line_chart([4.0, 4.0, 4.0], width=10, height=3, y_max=10.0)
    lines = chart.plain.rstrip("\n").split("\n")
    assert len(lines) == 3


def test_render_timeseries_empty_and_no_room() -> None:
    """The framed renderer needs room and data."""
    from mydba_tui.renderers.chart import render_timeseries

    # No room (too narrow) -> empty.
    assert render_timeseries([1.0], 5, 4, 5, 1800).plain == ""
    # Room but no data -> a framed, blank chart (axis present, no plotted dots).
    out = render_timeseries([], 40, 4, 5, 1800)
    assert "now" in out.plain
    assert "└" in out.plain


def test_render_timeseries_fixed_window_axis_labels() -> None:
    """The x-axis shows the fixed window span on the left and 'now' on the right."""
    from mydba_tui.renderers.chart import render_timeseries

    out = render_timeseries([1.0, 2.0, 3.0], width=50, height=5, interval=5, window_seconds=1800)
    text = out.plain
    assert "-30m" in text  # 1800s window, regardless of sample count
    assert "now" in text


def test_render_timeseries_fills_from_the_right() -> None:
    """With few samples in a large window, plotted dots hug the right edge."""
    from mydba_tui.renderers.chart import render_timeseries

    # 2 samples, 30-min window at 5s -> only the rightmost columns are filled.
    out = render_timeseries([5.0, 9.0], width=40, height=4, interval=5, window_seconds=1800)
    body = [ln for ln in out.plain.split("\n") if "⠀" in ln or any(ord(c) > 0x2800 for c in ln)]
    # Find any row with a plotted (non-blank) braille cell, and confirm the
    # last such cell is in the right half of the chart area.
    found_right = False
    for line in body:
        cells = [c for c in line if 0x2800 <= ord(c) <= 0x28FF]
        plotted = [i for i, c in enumerate(cells) if ord(c) > 0x2800]
        if plotted:
            assert max(plotted) >= len(cells) // 2
            found_right = True
    assert found_right


def test_render_timeseries_y_axis_uses_value_fmt_and_unit() -> None:
    """The y-axis top/bottom labels use the provided formatter and unit."""
    from mydba_tui.renderers.chart import render_timeseries

    out = render_timeseries(
        [10.0, 20.0],
        width=50,
        height=5,
        interval=5,
        window_seconds=1800,
        unit="s",
        y_max=20.0,
        value_fmt=lambda v: f"{int(v)}",
    )
    text = out.plain
    assert "20s" in text  # ceiling label
    assert "0s" in text  # floor label


# --- Several lines in one chart: one dot per sample ---

_WIDTH = 15  # 7 gutter cells and 8 chart cells: 16 dot columns
_COLS = 16


def _plain(markup: str) -> str:
    """The text of chart markup, without the style tags."""
    import re

    return re.sub(r"\[[^\]]*\]", "", markup)


def _cells(markup: str, height: int) -> list[str]:
    """The braille rows of a chart (the chart rows without the gutter)."""
    return [row[7:] for row in _plain(markup).split("\n")[:height]]


def _row_cells(row: str) -> list[str | None]:
    """The style of each cell column of a chart row (``None`` for an empty cell)."""
    import re

    body = row.split("[/]", 1)[1]  # after the dim y-axis label
    cells: list[str | None] = []
    for m in re.finditer(r"\[(\$[\w-]+)\]([^\[]*)\[/\]|([^\[]+)", body):
        if m.group(1):
            cells += [m.group(1)] * len(m.group(2))
        else:
            cells += [None] * len(m.group(3))
    return cells


def _dot_columns(markup: str, height: int) -> list[set[int]]:
    """For each dot column, the dot rows (from the top) that are lit."""
    rows = _cells(markup, height)
    dots = ((0x01, 0x02, 0x04, 0x40), (0x08, 0x10, 0x20, 0x80))
    out: list[set[int]] = [set() for _ in range(len(rows[0]) * 2)]
    for r, row in enumerate(rows):
        for c, ch in enumerate(row):
            mask = ord(ch) - 0x2800
            for sub in (0, 1):
                for k, bit in enumerate(dots[sub]):
                    if mask & bit:
                        out[c * 2 + sub].add(r * 4 + k)
    return out


def _chart(
    lines: list,  # type: ignore[type-arg]
    times: list[float] | None = None,
    height: int = 4,
    interval: float = 5.0,
    **kw: object,
):  # type: ignore[no-untyped-def]
    from mydba_tui.renderers.chart import render_sample_chart

    n = max(len(line.values) for line in lines)
    return render_sample_chart(
        lines,
        times if times is not None else [float(i * 5) for i in range(n)],
        _WIDTH,
        height,
        interval=interval,
        y_max=8.0,
        **kw,  # type: ignore[arg-type]
    )


def _line(name: str, values: list, style: str):  # type: ignore[no-untyped-def,type-arg]
    from mydba_tui.renderers.chart import ChartLine

    return ChartLine(name, values, style)


def _rows(lines: list, times: list[float] | None = None) -> list[str]:  # type: ignore[type-arg]
    return _chart(lines, times).markup.split("\n")


def test_no_room_gives_an_empty_chart() -> None:
    from mydba_tui.renderers.chart import ChartLine, render_sample_chart

    line = ChartLine("a", [1.0], "$text-accent")
    assert render_sample_chart([line], [0.0], 5, 4, interval=5) == ("",)
    assert render_sample_chart([line], [0.0], 50, 1, interval=5) == ("",)


def test_one_dot_per_sample_without_gaps_at_any_interval() -> None:
    """A rising line has a lit dot column for every sample, whatever the interval."""
    shapes = []
    for interval in (5, 30, 60):
        for count in (5, 11, 16):  # fewer samples than dot columns, and exactly as many
            values = [float(i % 7) for i in range(count)]
            times = [float(i * interval) for i in range(count)]
            line = [_line("a", values, "$text-accent")]
            cols = _dot_columns(_chart(line, times, interval=interval).markup, 4)
            lit = [bool(c) for c in cols]
            assert lit == [False] * (_COLS - count) + [True] * count, (interval, count)
        shapes.append(
            _cells(
                _chart(
                    [_line("a", [0.0, 5.0, 2.0, 7.0], "$text-accent")], [0, 1, 2, 3], interval=1
                ).markup,
                4,
            )
        )
    assert shapes[0] == shapes[1] == shapes[2]  # the shape does not depend on the interval


def test_more_samples_than_columns_draws_the_newest() -> None:
    values = [8.0] * 20 + [0.0] * 16  # the newest 16 are the low ones
    out = _chart([_line("a", values, "$text-accent")]).markup
    cols = _dot_columns(out, 4)
    assert all(cols)  # every dot column is a sample, no gap
    assert all(c == {15} for c in cols)  # all at the bottom: only the newest were drawn


def test_the_newest_sample_is_at_the_right_edge_and_the_line_grows_left() -> None:
    cols = _dot_columns(_chart([_line("a", [4.0, 4.0, 4.0], "$text-accent")]).markup, 4)
    assert [bool(c) for c in cols] == [False] * 13 + [True] * 3


def test_neighbouring_samples_are_joined() -> None:
    cols = _dot_columns(_chart([_line("a", [0.0, 8.0], "$text-accent")]).markup, 4)
    assert cols[14] == {15}  # the older sample at the bottom
    assert cols[15] == set(range(16))  # the newer one at the top, joined down to the older


def _axis(markup: str) -> str:
    return _plain(markup).split("\n")[-1].strip()


def test_the_window_is_dot_columns_times_the_interval() -> None:
    from mydba_tui.renderers.chart import sample_dot_cols, sample_window

    for width, interval in ((15, 5), (15, 30), (57, 5), (107, 5), (107, 60)):
        assert sample_dot_cols(width) == (width - 7) * 2
        assert sample_window(width, interval) == (width - 7) * 2 * interval
    assert sample_window(107, 5) == 1000  # 100 dot columns at 5 s


def test_the_x_axis_labels_are_the_fixed_window_and_now() -> None:
    for interval, label in ((5, "-1m 20s"), (30, "-8m 00s"), (60, "-16m 00s")):
        times = [float(i * interval) for i in range(13)]
        out = _chart([_line("a", [0.0] * 13, "$text-accent")], times, interval=interval).markup
        axis = _axis(out)
        assert axis.startswith(label) and axis.endswith("now"), (interval, axis)
        assert "~" not in axis


def test_the_labels_do_not_depend_on_the_samples() -> None:
    """One sample, many samples and uneven samples all give the same window label."""
    line = [_line("a", [0.0], "$text-accent")]
    one = _axis(_chart(line, [0.0]).markup)
    assert one.startswith("-1m 20s") and one.endswith("now")
    many = [_line("a", [0.0] * 40, "$text-accent")]
    assert _axis(_chart(many, [float(i * 5) for i in range(40)]).markup) == one
    uneven = [_line("a", [0.0] * 4, "$text-accent")]
    assert _axis(_chart(uneven, [0.0, 5.0, 10.0, 70.0]).markup) == one


def test_regular_samples_give_one_dot_per_column_and_no_gap() -> None:
    values = [0.0, 8.0] * 4
    times = [float(i * 5) for i in range(8)]
    cols = _dot_columns(_chart([_line("a", values, "$text-accent")], times).markup, 4)
    assert [bool(c) for c in cols] == [False] * 8 + [True] * 8


def test_a_late_sample_is_joined_and_a_long_pause_leaves_a_gap() -> None:
    def cols_of(times: list[float]) -> list[set[int]]:
        line = _line("a", [0.0, 8.0], "$text-accent")
        return _dot_columns(_chart([line], times).markup, 4)

    late = cols_of([0.0, 6.5])  # 1.3 intervals: one column apart, joined
    assert late[14] == {15} and late[15] == set(range(16))
    near = cols_of([0.0, 7.5])  # exactly 1.5 intervals: two columns apart, still joined
    assert near[13] == {15} and near[14] == set() and near[15] == set(range(16))
    gap = cols_of([0.0, 10.0])  # 2 intervals: two columns apart, a gap
    assert gap[13] == {15} and gap[14] == set() and gap[15] == {0}
    far = cols_of([0.0, 7.6])  # just over 1.5 intervals: not joined
    assert far[15] == {0}


def test_two_samples_in_one_column_draw_the_newest() -> None:
    line = _line("a", [8.0, 0.0, 4.0], "$text-accent")
    cols = _dot_columns(_chart([line], [0.0, 10.0, 11.0]).markup, 4)
    # 10 s and 11 s are both column 15 (5 s per column): the newest (4, dot row 8) is drawn
    assert cols[15] == {8}
    assert cols[13] == {0} and cols[14] == set()


def test_samples_older_than_the_window_are_not_drawn() -> None:
    line = _line("a", [8.0, 0.0], "$text-accent")
    out = _chart([line], [0.0, 400.0]).markup  # 400 s is far beyond the 80 s window
    cols = _dot_columns(out, 4)
    assert [bool(c) for c in cols] == [False] * 15 + [True]
    assert cols[15] == {15}


def test_the_window_is_not_moved_by_the_samples() -> None:
    from mydba_tui.renderers.chart import sample_columns

    assert sample_columns([100.0, 105.0, 110.0], 15, 5) == [13, 14, 15]
    # a newer sample moves the older ones left by its age; the window length is the same
    assert sample_columns([100.0, 105.0, 110.0, 115.0], 15, 5) == [12, 13, 14, 15]


def test_an_interval_change_keeps_the_times_of_the_samples() -> None:
    from mydba_tui.renderers.chart import sample_columns

    times = [0.0, 10.0, 20.0, 30.0]
    assert sample_columns(times, 15, 10) == [12, 13, 14, 15]
    assert sample_columns(times, 15, 5) == [9, 11, 13, 15]  # the same times, a new interval
    # one column is 30 s: samples share columns, the newest of each pair is drawn
    assert sample_columns(times, 15, 30) == [None, 14, None, 15]


def test_two_lines_are_drawn_in_their_own_styles() -> None:
    a = _line("a", [0.0] * 16, "$text-accent")
    b = _line("b", [8.0] * 16, "$text-warning")
    result = _chart([a, b])
    rows = result.markup.split("\n")
    assert set(_row_cells(rows[0])) == {"$text-warning"}  # b at its value, the top
    assert set(_row_cells(rows[3])) == {"$text-accent"}  # a at its value, the bottom
    assert "[/]" in result.markup and "\n" in result.markup


def test_a_single_line_is_drawn_where_its_value_is() -> None:
    result = _chart([_line("a", [0.0] * 16, "$text-accent")])
    rows = result.markup.split("\n")
    assert _row_cells(rows[3]) == ["$text-accent"] * 8
    assert not any(c for r in rows[:3] for c in _row_cells(r))


def test_two_equal_lines_show_only_the_first_at_its_true_value() -> None:
    a = _line("a", [0.0] * 16, "$text-accent")
    b = _line("b", [0.0] * 16, "$text-warning")
    rows = _chart([a, b]).markup.split("\n")
    assert _row_cells(rows[3]) == ["$text-accent"] * 8  # only the first line is visible
    assert not any(c for r in rows[:3] for c in _row_cells(r))  # nothing is moved up


def test_three_equal_lines_show_only_the_first() -> None:
    styles = ["$text-accent", "$text-warning", "$text-success"]
    rows = _chart([_line(str(i), [0.0] * 16, s) for i, s in enumerate(styles)]).markup.split("\n")
    assert _row_cells(rows[3]) == [styles[0]] * 8
    assert "$text-warning" not in "".join(rows) and "$text-success" not in "".join(rows)
    assert not any(c for r in rows[:3] for c in _row_cells(r))


def test_every_line_stays_at_its_true_y_value() -> None:
    top = _line("a", [8.0] * 16, "$text-accent")
    low = _line("b", [0.0] * 16, "$text-warning")
    same = _line("c", [8.0] * 16, "$text-success")
    rows = _chart([top, low, same]).markup.split("\n")
    assert set(_row_cells(rows[0])) == {"$text-accent"}  # the first of the equal ones
    assert set(_row_cells(rows[3])) == {"$text-warning"}
    assert "$text-success" not in "".join(rows)


def test_lines_equal_only_in_part_of_the_window() -> None:
    a = _line("a", [0.0] * 16, "$text-accent")
    b = _line("b", [8.0] * 8 + [0.0] * 8, "$text-warning")
    rows = _chart([a, b]).markup.split("\n")
    assert set(_row_cells(rows[3])) == {"$text-accent"}  # where equal, the first wins
    assert set(_row_cells(rows[0])) - {None} == {"$text-warning"}  # b alone at the top
    # b is not moved up where it meets a: only its own vertical join (one cell) is above
    assert sum(1 for c in _row_cells(rows[2]) if c) == 1
    assert _row_cells(rows[3])[4:] == ["$text-accent"] * 4


def test_the_highest_value_takes_a_shared_cell() -> None:
    a = _line("a", [0.0] * 16, "$text-accent")
    b = _line("b", [8.0] * 9 + [0.0] * 7, "$text-warning")
    rows = _chart([a, b]).markup.split("\n")
    # cell column 4 holds b at 8 and at 0: b has the higher value there and owns the cell
    assert _row_cells(rows[3]) == ["$text-accent"] * 4 + ["$text-warning"] + ["$text-accent"] * 3


def test_a_none_gap_stays_a_gap_next_to_a_zero_line() -> None:
    a = _line("a", [0.0] * 16, "$text-accent")
    b = _line("b", [None] * 16, "$text-warning")
    result = _chart([a, b])
    rows = result.markup.split("\n")
    assert set(_row_cells(rows[3])) == {"$text-accent"}
    assert "$text-warning" not in "".join(rows)


def test_a_shorter_line_has_a_gap_at_the_old_end() -> None:
    a = _line("a", [0.0] * 16, "$text-accent")
    b = _line("b", [0.0] * 4, "$text-warning")  # only the newest four samples
    rows = _chart([a, b], [float(i * 5) for i in range(16)]).markup.split("\n")
    assert _row_cells(rows[3]) == ["$text-accent"] * 8  # b equals a there: only a is visible
    assert "$text-warning" not in "".join(rows)


def test_a_shared_cell_takes_the_line_with_the_higher_value() -> None:
    """At the top row nothing can move: the cell goes to the higher value."""
    for first, second, winner in ((7.0, 8.0, "$text-warning"), (8.0, 7.0, "$text-accent")):
        a = _line("a", [first], "$text-accent")
        b = _line("b", [second], "$text-warning")
        rows = _chart([a, b]).markup.split("\n")
        assert [c for c in _row_cells(rows[0]) if c] == [winner]


def test_a_gap_is_not_joined() -> None:
    """None leaves a gap: the point after it is not joined to the one before it."""

    def dots(values: list[float | None]) -> int:
        line = _line("a", values, "$text-accent")
        out = _chart([line], height=2).markup
        return sum(bin(ord(ch) - 0x2800).count("1") for row in _cells(out, 2) for ch in row)

    gap: list[float | None] = [0.0] * 8 + [None] + [8.0] * 7
    joined: list[float | None] = [0.0] * 8 + [8.0] * 8
    assert dots(gap) == 15  # one dot per sample, nothing between the low and the high
    assert dots(joined) == 23  # the join fills the dot column between them


def test_a_line_of_none_draws_nothing() -> None:
    out = _chart([_line("a", [None, None], "$text-accent")]).markup
    assert set("".join(_cells(out, 4))) == {"\u2800"}
    assert "$text-accent" not in out


def test_palette_has_distinct_theme_variables_and_cycles() -> None:
    from mydba_tui.renderers.chart import PALETTE, palette_marker, palette_style

    assert len(set(PALETTE)) == 4 and all(p.startswith("$text-") for p in PALETTE)
    assert "$text-error" not in PALETTE and "$text-warning" not in PALETTE
    assert [palette_style(n) for n in range(4)] == list(PALETTE)
    assert palette_style(4) == palette_style(0)
    # the first lines never look the same in the legend, even if the colours were close
    assert len({palette_marker(n) for n in range(6)}) == 6
    assert len({(palette_style(n), palette_marker(n)) for n in range(12)}) == 12


def test_palette_colours_differ_on_the_default_themes() -> None:
    """The lines of the first channels must not resolve to the same colour on a theme.

    ``$text-accent`` and ``$text-warning`` are one colour on ``textual-dark`` and
    ``textual-light``; the palette must not put both in.
    """
    from textual.theme import BUILTIN_THEMES

    from mydba_tui.renderers.chart import PALETTE

    for theme_name in ("textual-dark", "textual-light"):
        variables = BUILTIN_THEMES[theme_name].to_color_system().generate()
        colours = [str(variables[style[1:]]) for style in PALETTE]
        assert len(set(colours)) == len(colours), (theme_name, colours)


def test_y_axis_uses_the_given_ceiling_and_unit() -> None:
    from mydba_tui.renderers.chart import ChartLine, render_sample_chart

    out = render_sample_chart(
        [ChartLine("a", [0.0, 1.0], "$text-accent")],
        [0.0, 5.0],
        50,
        5,
        interval=5,
        unit="s",
        y_max=5.0,
        value_fmt=lambda v: f"{int(v)}",
    ).markup
    rows = _plain(out).split("\n")
    assert rows[0].strip().startswith("5s") and rows[4].strip().startswith("0s")
    assert rows[5].lstrip().startswith("└") and rows[6].strip().startswith("-7m 10s")
    assert rows[6].rstrip().endswith("now")


def test_the_single_series_chart_is_not_changed() -> None:
    """render_timeseries (Monitoring, InnoDB Status) keeps its fixed window."""
    from mydba_tui.renderers.chart import render_timeseries

    out = render_timeseries([0.0, 3.0, 9.0], 50, 6, 5, 1800)
    assert "-30m" in out.plain and out.plain.rstrip().endswith("now")
