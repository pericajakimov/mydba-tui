"""Tests for the shared numeric-column alignment rule."""

from decimal import Decimal

import pytest
from rich.text import Text

from mydba_tui.renderers.table import (
    align_cell,
    align_header,
    is_numeric_value,
    numeric_columns,
)


@pytest.mark.parametrize(
    "value",
    [
        "5",
        "-3",
        "+7",
        "1,234",
        "12.5",
        "1e5",
        "12.5 ms",
        "42%",
        "1.5G",
        "3 MB",
        "90s",
        "1,234,567 KB",
        "0 ps",
        "3.5 ns",
        "0 bytes",
        "1 byte",
        "2.00 PiB",
    ],
)
def test_numeric_strings_are_numbers(value: str) -> None:
    assert is_numeric_value(value, parse_strings=True)


@pytest.mark.parametrize(
    "value",
    ["", "abc", "2024-01-01", "10.0.0.1", "0x1F", "12abc", "1,23", "12:30:00", "5 rows", "1.5.2"],
)
def test_other_strings_are_not_numbers(value: str) -> None:
    assert not is_numeric_value(value, parse_strings=True)


def test_typed_numbers_count_and_bool_does_not() -> None:
    assert is_numeric_value(1, parse_strings=False)
    assert is_numeric_value(1.5, parse_strings=False)
    assert is_numeric_value(Decimal("2.5"), parse_strings=False)
    assert not is_numeric_value(True, parse_strings=False)
    assert not is_numeric_value(None, parse_strings=False)


def test_strings_are_text_when_parsing_is_off() -> None:
    assert not is_numeric_value("123", parse_strings=False)


def test_column_with_numbers_and_blanks_is_numeric() -> None:
    rows = [["1", "a"], ["NULL", "b"], ["", "c"], ["—", "d"], ["2,000", "e"]]
    assert numeric_columns(rows, parse_strings=True) == [True, False]


def test_column_with_one_text_value_is_not_numeric() -> None:
    assert numeric_columns([["1"], ["n/a"], ["3"]], parse_strings=True) == [False]


def test_all_blank_column_is_not_numeric() -> None:
    assert numeric_columns([[None], ["NULL"], [""]], parse_strings=True) == [False]


def test_typed_columns_ignore_numeric_looking_text() -> None:
    rows = [(1, "10"), (None, "20"), (3, "30")]
    assert numeric_columns(rows, parse_strings=False) == [True, False]


def test_no_rows_gives_no_columns() -> None:
    assert numeric_columns([], parse_strings=True) == []


def test_align_cell_returns_a_right_aligned_copy() -> None:
    cell = Text("5")
    aligned = align_cell(cell, True)
    assert aligned.justify == "right"
    assert cell.justify is None
    assert align_cell(cell, False) is cell


def test_align_header() -> None:
    assert align_header("Count", True).justify == "right"
    assert align_header("Name", False).justify == "left"


def test_display_strings_get_number_colours() -> None:
    from mydba_tui.renderers.table import S_DECIMAL, S_NUMBER, S_STRING, styled_display_cell

    assert styled_display_cell("1,234").spans[0].style == S_NUMBER
    assert styled_display_cell("12.5 ms").spans[0].style == S_DECIMAL
    assert styled_display_cell("42%").spans[0].style == S_DECIMAL
    assert styled_display_cell("alpha").spans[0].style == S_STRING
