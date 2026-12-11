"""
A grid of display strings in a ``DataTable``, drawn like every other grid.

The Administration grids (Process List, Performance, ...) and the tables inside
detail views (the Performance breakdowns) must look the same: numbers right-aligned
(header included), number-shaped values coloured (``12.5 ms``, ``0 ps``, ``1,234``,
``42%``), the usual cursor and scrolling. This is the one place that fills such a
table. The text that is *copied* from a table follows the ``result_format`` setting
instead (``renderers.table.table_text``).
"""

from __future__ import annotations

from collections.abc import Sequence

from rich.text import Text
from textual.widgets import DataTable

from mydba_tui.renderers.table import (
    align_cell,
    align_header,
    numeric_columns,
    styled_display_cell,
)


def grid_cell(value: str, max_chars: int | None = None) -> Text:
    """One cell as a coloured ``Text`` (cut with an ellipsis past ``max_chars``)."""
    if max_chars is not None and len(value) > max_chars:
        value = value[:max_chars] + "…"
    return styled_display_cell(value)


def fill_grid(
    table: DataTable[Text],
    columns: Sequence[str],
    rows: Sequence[Sequence[str]],
    max_chars: int | None = None,
) -> None:
    """Replace the table's columns and rows with ``columns`` and ``rows``.

    Numeric columns (see ``numeric_columns``) are right-aligned with their header,
    and every cell is coloured by what it holds.
    """
    cells = [[grid_cell(value, max_chars) for value in row] for row in rows]
    numeric = numeric_columns([[c.plain for c in row] for row in cells], parse_strings=True)
    numeric = (list(numeric) + [False] * len(columns))[: len(columns)]
    table.clear(columns=True)
    for label, right in zip(columns, numeric, strict=True):
        table.add_column(align_header(label, right))
    for row in cells:
        table.add_row(*[align_cell(cell, right) for cell, right in zip(row, numeric, strict=False)])
