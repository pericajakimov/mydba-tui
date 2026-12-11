"""
Copy text: what a view puts on the clipboard.

A view that shows information builds its copy text next to its display text, from
the same data (``docs/09-rendering.md``, Copy Text). Two kinds of text:

* **SQL-focused** views (a session, a lock wait, a DDL): the statements come
  first, closed with ``;``; every other line of text (details, headings) is a
  ``-- `` comment above the statement it belongs to, so the whole text can be
  pasted into the SQL Workspace and run.
* **Information** views (variables, replication, an info tab): plain text, no
  comments; it is not meant to be run.

Pure functions, no Textual import, so they are tested without a screen.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from mydba_tui.utils.sql_tokens import SpanKind, scan_comments


@dataclass(frozen=True)
class CopyDoc:
    """One thing to copy or save."""

    text: str
    """What goes to the clipboard or the file."""
    kind: Literal["sql", "info"]
    """``sql`` is saved as ``.sql``; ``info`` as ``.txt``."""
    label: str
    """What it is, for the message ("Process List session 4217")."""
    complete: bool = True
    """False when a part did not load."""


@dataclass(frozen=True)
class Part:
    """One block of a SQL-focused document: a heading and a statement or a note."""

    heading: str = ""
    sql: str | None = None
    note: str | None = None


def comment_lines(text: str) -> str:
    """Write ``text`` as ``-- `` line comments, one per line (``--`` for a blank line).

    Every line is prefixed, so nothing in the text can leave the comment.
    """
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(f"-- {line}".rstrip() if line.strip() else "--" for line in lines)


def terminate(sql: str) -> str:
    """The statement, closed with ``;`` (kept exactly otherwise).

    Comments, version comments, hints and line breaks are not touched. A statement
    that already ends with ``;`` (comments after it do not matter) is left alone.
    When the last thing is a ``--`` or ``#`` comment, the ``;`` goes on a new line
    so the comment cannot swallow it. A text that is only comments, or empty, is
    returned without a ``;``.
    """
    text = sql.strip()
    if not text:
        return ""
    spans = scan_comments(text)
    code = list(text)
    for span in spans:
        for i in range(span.start, min(span.end, len(code))):
            code[i] = " "
    stripped = "".join(code).rstrip()
    if not stripped:
        return text
    if stripped.endswith(";"):
        return text
    if spans and spans[-1].kind is SpanKind.LINE and spans[-1].end >= len(text):
        return f"{text}\n;"
    return f"{text};"


def sql_document(title: str, details: Iterable[tuple[str, str]], parts: Sequence[Part]) -> str:
    """A SQL-focused copy text: comment header, then the statements.

    Args:
        title: First comment line.
        details: ``(label, value)`` pairs, written as ``-- label: value``.
        parts: Blocks after the header. A block writes its heading as a comment,
            then its statement closed with ``;``, or its note as a comment when
            it has no statement. Blocks are separated by a blank line.
    """
    header = [comment_lines(title)]
    for label, value in details:
        header.append(comment_lines(f"{label}: {value}"))
    blocks = ["\n".join(header)]
    for part in parts:
        lines: list[str] = []
        if part.heading:
            lines.append(comment_lines(part.heading))
        if part.sql is not None and part.sql.strip():
            lines.append(terminate(part.sql))
        elif part.note:
            lines.append(comment_lines(part.note))
        if lines:
            blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def commented_sql(header: str, sql: str) -> str:
    """``header`` as ``-- `` comments, a blank line, then the statement closed with ``;``."""
    statement = terminate(sql)
    block = comment_lines(header)
    return f"{block}\n\n{statement}" if statement else block


def info_document(title: str, body: str) -> str:
    """An information copy text: a title line, a blank line, the text."""
    body = body.rstrip("\n")
    return f"{title}\n\n{body}" if body else title


def markup_to_plain(markup: str) -> str:
    """The text a markup string shows (tags removed, escapes resolved).

    Uses the same parser as ``Static``, so the copy equals what is on screen.
    """
    from textual.content import Content

    return Content.from_markup(markup).plain


def key_value_lines(pairs: Iterable[tuple[str, str]], separator: str = " = ") -> str:
    """``name = value`` lines (or ``Label: value`` with ``separator=": "``).

    Values are written whole, one per line.
    """
    return "\n".join(f"{name}{separator}{value}" for name, value in pairs)
