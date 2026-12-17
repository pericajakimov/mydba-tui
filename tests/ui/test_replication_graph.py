"""The lag graphs of the Replication tab: samples, the General graph and a channel graph."""

from __future__ import annotations

import re

from mydba_tui.ui import replication_graph as g


def _history(*rows: dict[str, int | None], spacing: float = 5.0) -> list[g.Sample]:
    return [g.Sample(i * spacing, row) for i, row in enumerate(rows)]


def _plain(markup: str) -> list[str]:
    return re.sub(r"\[[^\]]*\]", "", markup).split("\n")


def test_constants_of_the_amendment() -> None:
    assert (g.GRAPH_HEIGHT, g.Y_STEP, g.HISTORY_CAP) == (10, 40, 1000)
    for old in ("GENERAL_HEIGHT", "CHANNEL_HEIGHT", "Y_FLOOR", "WINDOW_SECONDS", "CHART_HEIGHT"):
        assert not hasattr(g, old)


def test_the_general_graph_has_a_line_per_channel_and_is_10_rows_high() -> None:
    history = _history({"a": 0, "b": 4}, {"a": 0, "b": 6})
    chart = g.lag_chart(history, {}, 60, 5)
    rows = _plain(chart.markup)
    assert len(rows) == 10 + 2
    assert rows[0].strip().startswith("40s")  # the round top, not the highest value
    assert "$text-primary" in chart.markup and "$text-accent" in chart.markup


def test_equal_lines_show_the_first() -> None:
    history = _history(*[{"a": 0, "b": 0}] * 5)
    chart = g.lag_chart(history, {}, 60, 5)
    assert _plain(chart.markup)[0].strip().startswith("40s")
    assert "$text-primary" in chart.markup and "$text-accent" not in chart.markup  # only the first


def test_a_channel_graph_is_as_high_as_the_general_one_with_one_line_in_its_colour() -> None:
    history = _history({"a": 0, "b": 0}, {"a": 0, "b": 0}, {"a": 0, "b": 0})
    palette: dict[str, int] = {}
    chart = g.channel_chart(history, "b", palette, 60, 5)
    rows = _plain(chart.markup)
    assert len(rows) == 10 + 2 and rows[0].strip().startswith("40s")
    assert len(rows) == len(_plain(g.lag_chart(history, {}, 60, 5).markup))
    assert "$text-accent" in chart.markup and "$text-primary" not in chart.markup  # the 2nd colour
    assert palette == {"a": 0, "b": 1}  # the colour is the one of the legend


def test_the_y_top_is_a_multiple_of_40() -> None:
    for peak, top in ((0, 40), (1, 40), (40, 40), (41, 80), (80, 80), (120, 120), (121, 160)):
        assert g.y_top(peak) == top, peak
        history = _history({"a": peak}, {"a": peak})
        assert _plain(g.lag_chart(history, {}, 60, 5).markup)[0].strip().startswith(f"{top}s")
        assert (
            _plain(g.channel_chart(history, "a", {}, 60, 5).markup)[0].strip().startswith(f"{top}s")
        )


def test_the_y_top_shrinks_when_the_high_value_leaves_the_window() -> None:
    # width 60: 53 chart cells, 106 dot columns; at 5 s the window is 530 s
    history = [g.Sample(0.0, {"a": 100}), *[g.Sample(1000.0 + 5 * i, {"a": 3}) for i in range(5)]]
    assert _plain(g.lag_chart(history, {}, 60, 5).markup)[0].strip().startswith("40s")
    inside = [g.Sample(960.0, {"a": 100}), *history[1:]]
    assert _plain(g.lag_chart(inside, {}, 60, 5).markup)[0].strip().startswith("120s")


def test_a_channel_graph_has_its_own_scale() -> None:
    history = _history({"a": 2, "b": 90}, {"a": 1, "b": 80})
    assert _plain(g.channel_chart(history, "a", {}, 60, 5).markup)[0].strip().startswith("40s")
    assert _plain(g.channel_chart(history, "b", {}, 60, 5).markup)[0].strip().startswith("120s")


def test_a_channel_without_a_value_has_no_graph() -> None:
    history = _history({"a": None, "b": 1}, {"a": None, "b": 1})
    assert g.channel_chart(history, "a", {}, 60, 5) == ("",)
    assert g.lag_chart(_history({"a": None}), {}, 60, 5) == ("",)
    assert not g.has_lag_value(history, "a") and g.has_lag_value(history, "b")


def test_the_graphs_have_a_fixed_window_whatever_the_samples() -> None:
    from mydba_tui.utils.format import format_age

    window = (60 - 7) * 2 * 5
    label = f"-{format_age(window)}"
    for history in (
        _history({"a": 0}),
        _history({"a": 0}, {"a": 0}, {"a": 0}, spacing=30.0),
        [g.Sample(t, {"a": 0}) for t in (0.0, 5.0, 10.0, 200.0)],
    ):
        axis = _plain(g.lag_chart(history, {}, 60, 5).markup)[-1].strip()
        assert axis.startswith(label) and axis.endswith("now") and "~" not in axis
    assert (
        _plain(g.lag_chart(_history({"a": 0}), {}, 60, 10).markup)[-1]
        .strip()
        .startswith(f"-{format_age(window * 2)}")
    )


def test_the_legend_and_the_trends_read_the_samples() -> None:
    history = _history({"a": 1, "b": None}, {"a": 4, "b": 7})
    palette: dict[str, int] = {}
    items = g.legend_items(history, palette)
    assert [(i.name, i.value) for i in items] == [("a", "4s"), ("b", "7s")]
    assert g.series_of(history, "b") == [None, 7]
    assert set(g.trends(history)) == {"a", "b"}
