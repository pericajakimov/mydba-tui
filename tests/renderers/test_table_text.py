"""The shared text tables (SQL Workspace results, detail views, copy text)."""

from __future__ import annotations

from mydba_tui.renderers.table import table_lines, table_rich, table_text

_COLS = ["id", "name"]
_ROWS = [(1, "alpha"), (1000, None), (7, b"\x01\xff")]


def test_mysql_format_is_bordered_with_numbers_right_aligned() -> None:
    assert table_lines(_COLS, _ROWS, "mysql") == [
        "+------+--------+",
        "| id   | name   |",
        "+------+--------+",
        "| 1    | alpha  |",
        "| 1000 | NULL   |",
        "| 7    | 0x01FF |",
        "+------+--------+",
    ]


def test_simple_format_has_a_dashed_rule_only() -> None:
    assert table_lines(_COLS, _ROWS, "simple") == [
        "id    name  ",
        "----  ------",
        "1     alpha ",
        "1000  NULL  ",
        "7     0x01FF",
    ]


def test_table_text_is_the_lines_joined() -> None:
    assert table_text(_COLS, _ROWS, "mysql") == "\n".join(table_lines(_COLS, _ROWS, "mysql"))


def test_rich_and_plain_tables_show_the_same_text_apart_from_numeric_alignment() -> None:
    rows = [("a", "b"), ("cc", "dd")]
    for fmt in ("mysql", "simple"):
        rich_lines = [
            line.rstrip()
            for line in table_rich(["x", "y"], rows, fmt).plain.rstrip("\n").split("\n")
        ]
        plain = [line.rstrip() for line in table_lines(["x", "y"], rows, fmt)]
        assert rich_lines == plain


def test_numeric_columns_are_right_aligned_in_the_rich_table() -> None:
    lines = table_rich(["n"], [(1,), (1000,)], "mysql").plain.split("\n")
    assert lines[3] == "|    1 |"
    assert lines[4] == "| 1000 |"


def test_no_rows_still_draws_the_header() -> None:
    assert table_lines(["a"], [], "mysql") == ["+---+", "| a |", "+---+", "+---+"]
