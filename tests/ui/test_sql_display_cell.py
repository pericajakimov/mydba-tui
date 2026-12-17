"""Tests for the highlighted SQL cell of the Performance grids."""

from mydba_tui.renderers.table import styled_display_cell
from mydba_tui.services.performance import GridData
from mydba_tui.ui.mysql_highlight import sql_display_cell
from mydba_tui.ui.screens.administration import PerfGridView, TopQueriesView

LIMIT = 60


def _spans(cell: object) -> list[tuple[int, int, str]]:
    return [(s.start, s.end, str(s.style)) for s in cell.spans]  # type: ignore[attr-defined]


def test_collapses_whitespace_and_keeps_the_text() -> None:
    """Line breaks and tabs become single spaces; keywords carry a style."""
    cell = sql_display_cell("SELECT  a,\n\tb\nFROM   t", LIMIT)
    assert cell.plain == "SELECT a, b FROM t"
    assert any(start == 0 and end == 6 for start, end, _ in _spans(cell))


def test_cuts_like_the_grid_and_adds_the_ellipsis() -> None:
    """More than the limit is cut and gets ``…``; exactly the limit is kept whole."""
    long_sql = "SELECT " + "x" * 93
    assert len(long_sql) == 100
    cell = sql_display_cell(long_sql, LIMIT)
    assert cell.plain == long_sql[:LIMIT] + "…"
    exact = "SELECT " + "x" * (LIMIT - 7)
    assert sql_display_cell(exact, LIMIT).plain == exact


def test_cut_inside_a_string_or_comment_does_not_fail() -> None:
    """A statement cut inside a string, a comment or a quoted name still renders."""
    for sql in (
        "SELECT 'abc def ghi jkl mno",
        "SELECT 1 /* a long comment that is cut",
        "SELECT `quoted name",
    ):
        cell = sql_display_cell(sql, 14)
        assert cell.plain.endswith("…")
        assert cell.plain == " ".join(sql.split())[:14] + "…"


def test_empty_and_null_are_unchanged() -> None:
    """Empty and NULL values look exactly like the other grid cells."""
    for value in ("", "NULL"):
        cell = sql_display_cell(value, LIMIT)
        expected = styled_display_cell(value)
        assert cell.plain == expected.plain
        assert _spans(cell) == _spans(expected)
        assert str(cell.style) == str(expected.style)


def test_only_the_sql_column_is_highlighted() -> None:
    """The query cell has SQL spans; other cells and views without sql_columns are as before."""
    row = ["SELECT a FROM t", "shop", "12"]
    view = TopQueriesView()
    view._grid = GridData(columns=["query", "db", "exec_count"], rows=[row])

    cells = view._row_cells(row)
    assert [c.plain for c in cells] == row
    assert cells[0].spans  # keyword and name styles
    assert _spans(cells[2]) == _spans(styled_display_cell("12"))
    assert _spans(cells[1]) == _spans(styled_display_cell("shop"))

    plain_view = PerfGridView()
    plain_view._grid = GridData(columns=["query", "db", "exec_count"], rows=[row])
    for got, value in zip(plain_view._row_cells(row), row, strict=True):
        assert _spans(got) == _spans(styled_display_cell(value))

    # The raw row still drives the key and the filter.
    assert view._row_key(row) == "\x00".join(row)
    assert view._matches(row, "select a") is True
