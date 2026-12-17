"""
Shared page builder of the information views.

Pure helpers, no widgets: ``InfoPage`` collects a page twice, as markup for the screen
and as plain text for the copy, so the copy equals the screen. The schema page
(``ui/schema_view.py``) and the replication page (``ui/replication_page.py``) use it, and
the object tabs will. The look: every block has a coloured title and a thin rule above it;
colours are theme variables (``$text-primary`` ...), so they follow the light and dark theme.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import NamedTuple

from mydba_tui.renderers.copy_text import key_value_lines
from mydba_tui.renderers.table import table_text

_BRACKET = re.compile(r"(\\*)\[")


def escape(text: str) -> str:
    """Markup-safe text: every ``[`` is escaped.

    ``rich.markup.escape`` leaves ``[LOGICAL_CLOCK]`` alone (it only knows tags that start
    with a lower case letter), but the markup parser of ``Static`` reads it as a tag and
    drops it. Backslashes before a bracket are doubled, as Rich does.
    """
    return _BRACKET.sub(lambda m: m.group(1) * 2 + "\\[", text)


RULE = "─" * 72
"""The thin line above every block."""


class Styled(NamedTuple):
    """A table cell with its own markup (several colours in one cell)."""

    text: str
    """The plain text (width, alignment, copy)."""
    markup: str
    """The same text as markup (already escaped)."""


Cell = str | tuple[str, str] | Styled
"""A table cell: the text, the text with a markup style (``bold red``), or a ``Styled`` cell."""


def padded(text: str, width: int, right: bool) -> str:
    return f"{text:>{width}}" if right else f"{text:<{width}}"


class InfoPage:
    """Collects the page twice: as markup for the screen and as plain text for the copy."""

    def __init__(self, label_width: int = 24) -> None:
        self.label_width = label_width
        """Width of the right-aligned label column of ``facts``."""
        self.markup: list[str] = []
        self.plain: list[str] = []

    def blank(self) -> None:
        """An empty line (not twice in a row, not at the start)."""
        if self.plain and self.plain[-1] != "":
            self.markup.append("")
            self.plain.append("")

    def heading(self, text: str, style: str, note: str = "") -> None:
        """A block title: a blank line, a rule, the coloured title with an optional dim note."""
        self.blank()
        tail = f" [dim]{escape(note)}[/dim]" if note else ""
        self.markup.append(f"[dim]{RULE}[/dim]")
        self.markup.append(f"[bold {style}]■ {escape(text)}[/]{tail}")
        self.plain.append(f"{text} {note}".rstrip())
        self.plain.append("-" * len(self.plain[-1]))

    def subheading(self, text: str, style: str, count: int | None = None) -> None:
        """A coloured line that names one finding or part of a block."""
        tail = f" [dim]({count:,})[/dim]" if count is not None else ""
        self.blank()
        self.markup.append(f"[bold {style}]{escape(text)}[/]{tail}")
        self.plain.append(f"{text} ({count:,})" if count is not None else text)

    def facts(self, pairs: Sequence[tuple[str, str, str]]) -> None:
        """Label and value lines: ``(label, value, markup of the value or "")``."""
        for label, value, styled in pairs:
            shown = styled or escape(value)
            self.markup.append(f"[dim]{label:>{self.label_width}}:[/dim] {shown}")
        self.plain.append(key_value_lines([(label, value) for label, value, _ in pairs], ": "))

    def note(self, text: str, markup: str = "") -> None:
        """One line of text (dim by default)."""
        self.markup.append(markup or f"[dim]{escape(text)}[/dim]")
        self.plain.append(text)

    def table(
        self,
        headers: Sequence[str],
        rows: Sequence[Sequence[Cell]],
        right: Sequence[int] = (),
        *,
        copy_rows: Sequence[Sequence[str]] | None = None,
        fmt: str = "mysql",
    ) -> None:
        """A table: aligned markup on screen, ``table_text`` in the copy.

        Args:
            headers: Column titles.
            rows: Cells; a cell can carry a markup style.
            right: Indexes of the columns that are right-aligned (numbers, sizes).
            copy_rows: The cells for the copy when they differ (byte counts added).
            fmt: ``result_format`` setting for the copy.
        """
        # a plain str, a (text, style) pair and a Styled cell all start with the plain text;
        # a cell can hold several lines (wrapped privileges), the copy joins them again
        texts = [[c if isinstance(c, str) else c[0] for c in row] for row in rows]
        plain_rows = [[t.replace("\n", " ") for t in row] for row in texts]
        widths = [len(h) for h in headers]
        for row_texts in texts:
            for i, text in enumerate(row_texts):
                widths[i] = max(widths[i], *(len(line) for line in text.split("\n")))
        right_set = set(right)
        head = "  ".join(padded(h, widths[i], i in right_set) for i, h in enumerate(headers))
        self.markup.append(f"  [bold]{escape(head)}[/bold]")
        self.markup.append("  " + "  ".join("─" * w for w in widths))
        for row, row_texts in zip(rows, texts, strict=True):
            height = max(len(t.split("\n")) for t in row_texts)
            for k in range(height):
                cells: list[str] = []
                for i, cell in enumerate(row):
                    lines = row_texts[i].split("\n")
                    if isinstance(cell, Styled):
                        fill = " " * (widths[i] - len(cell.text)) if k == 0 else " " * widths[i]
                        body = cell.markup if k == 0 else ""
                        cells.append(fill + body if i in right_set else body + fill)
                        continue
                    style = "" if isinstance(cell, str) else cell[1]
                    line = lines[k] if k < len(lines) else ""
                    shown = escape(padded(line, widths[i], i in right_set))
                    cells.append(f"[{style}]{shown}[/]" if style and line else shown)
                self.markup.append("  " + "  ".join(cells))
        self.plain.append(table_text(list(headers), copy_rows or plain_rows, fmt))
