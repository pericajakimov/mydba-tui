"""Tests for numeric alignment in the SQL Workspace result table."""

from decimal import Decimal

from mydba_tui.ui.screens.workspace import _build_table_text


def _lines(fmt: str) -> list[str]:
    rows = [(1, "alpha", Decimal("2.50")), (1000, "b", None)]
    return _build_table_text(["id", "name", "price"], rows, fmt).plain.split("\n")


def test_mysql_format_right_aligns_numbers_and_header() -> None:
    lines = _lines("mysql")
    assert lines[1] == "|   id | name  | price |"
    assert lines[3] == "|    1 | alpha |  2.50 |"
    assert lines[4] == "| 1000 | b     |  NULL |"


def test_simple_format_right_aligns_numbers_and_header() -> None:
    lines = _lines("simple")
    assert lines[0] == "  id  name   price"
    assert lines[2] == "   1  alpha   2.50"
    assert lines[3] == "1000  b       NULL"


def test_text_columns_stay_left_aligned() -> None:
    rows = [("10", "x"), ("2", "y")]
    lines = _build_table_text(["a", "b"], rows, "mysql").plain.split("\n")
    assert lines[3] == "| 10 | x |"
    assert lines[4] == "| 2  | y |"
