"""
SQL formatting for the SQL Workspace (``Ctrl+Shift+F``).

sqlglot (MySQL dialect) does the layout. It has two gaps this module closes:

* It does not keep **version comments** (``/*!50100 PARTITION BY ... */``): the
  block is dropped, or turned into a plain comment so its content no longer runs.
* It cannot read **partition clauses** at all.

Optimizer hints (``/*+ ... */``) survive sqlglot and need nothing.

Per statement:

1. No version comment: sqlglot.
2. Version comments at the end (the ``SHOW CREATE TABLE`` partition case): the
   head goes to sqlglot, each block is formatted on its own and put back.
3. Version comments inside the statement (``SELECT /*!40001 SQL_NO_CACHE */ ...``):
   the markers are removed, sqlglot formats the text, and the markers are put
   back around the same tokens by aligning the token lists before and after.
   If sqlglot rewrote tokens so that a block would cover more or less than it
   did, the statement is left as written.

A statement sqlglot cannot read at all is left as written and counted; the
others are still formatted.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from typing import Any

import sqlglot

from mydba_tui.utils.sql_tokens import (
    CommentSpan,
    Kind,
    SpanKind,
    scan_comments,
    significant_words,
    tokenize,
)

_PARTITION_WORDS = frozenset({"PARTITION", "SUBPARTITION"})
_PARTITION_START = ("PARTITION BY", "PARTITIONS", "SUBPARTITION BY", "SUBPARTITIONS")
_STATEMENT_WORDS = frozenset(
    {
        "SET",
        "SELECT",
        "INSERT",
        "UPDATE",
        "DELETE",
        "REPLACE",
        "CREATE",
        "ALTER",
        "DROP",
        "TRUNCATE",
        "USE",
        "CALL",
        "GRANT",
        "REVOKE",
        "WITH",
        "LOCK",
        "UNLOCK",
        "ANALYZE",
        "OPTIMIZE",
    }
)
_CASED_KINDS = frozenset({Kind.KEYWORD, Kind.FLOW, Kind.TYPE, Kind.FUNCTION})
_WHITESPACE = re.compile(r"\s+")


@dataclass(frozen=True, slots=True)
class FormatResult:
    """The formatted text and what could not be formatted.

    Attributes:
        text: The formatted SQL.
        left_as_written: Statements sqlglot could not read; they are in ``text``
            exactly as they were.
        first_reason: Why the first of them failed (one line), or "".
    """

    text: str
    left_as_written: int = 0
    first_reason: str = ""


class _Unformattable(Exception):
    """A statement the formatter cannot lay out; it is kept as written."""


# --- Public entry point ---


def format_sql_text(sql: str, rules: dict[str, Any] | None = None) -> FormatResult:
    """Format SQL text, statement by statement.

    Args:
        sql: The SQL to format (one or more statements).
        rules: ``format_rules`` from the settings (``keyword_case``,
            ``select_star_inline``, ``indent_width``).

    Returns:
        The formatted text, ending in ``;``, and how many statements were left
        as written.
    """
    rules = rules or {}
    parts: list[str] = []
    left = 0
    reason = ""
    for statement in _split_statements(sql.strip()):
        try:
            parts.append(_format_statement(statement, rules))
        except _Unformattable as error:
            parts.append(statement)
            left += 1
            reason = reason or str(error)
    if not parts:
        return FormatResult("")
    result = ";\n\n".join(parts)
    if not result.endswith(";"):
        result += ";"
    return FormatResult(apply_format_rules(result, rules), left, reason)


def apply_format_rules(sql: str, rules: dict[str, Any]) -> str:
    """Apply the configurable post-processing rules to formatted SQL.

    Supported rules:
        select_star_inline (bool): Keep SELECT * on one line. Default: true.
        keyword_case (str): 'upper', 'lower', 'preserve'. Default: 'upper'.
        indent_width (int): Spaces per indent. Default: 2 (sqlglot default).
    """
    if rules.get("select_star_inline", True):
        sql = re.sub(r"SELECT\s*\n\s+\*", "SELECT *", sql, flags=re.IGNORECASE)

    if rules.get("keyword_case", "upper") == "lower":
        from mydba_tui.utils.sql_tokens import _FLOW_KEYWORDS, _KEYWORDS

        for kw in sorted(_KEYWORDS | _FLOW_KEYWORDS, key=len, reverse=True):
            sql = re.sub(rf"\b{kw}\b", kw.lower(), sql, flags=re.IGNORECASE)

    indent_width = rules.get("indent_width", 2)
    if indent_width != 2:
        adjusted = []
        for line in sql.split("\n"):
            stripped = line.lstrip()
            level = (len(line) - len(stripped)) // 2
            adjusted.append(" " * (level * indent_width) + stripped)
        sql = "\n".join(adjusted)
    return sql


# --- Statements ---


def _split_statements(sql: str) -> list[str]:
    """Split at ``;`` outside strings, names and comments. Empty pieces are dropped."""
    covered = [(s.start, s.end) for s in scan_comments(sql)]
    pieces: list[str] = []
    start = 0
    for token in tokenize(sql):
        if token.kind != Kind.OPERATOR or sql[token.start : token.end] != ";":
            continue
        if any(a <= token.start < b for a, b in covered):
            continue
        pieces.append(sql[start : token.start])
        start = token.end
    pieces.append(sql[start:])
    return [p.strip() for p in pieces if p.strip()]


def _format_statement(statement: str, rules: dict[str, Any]) -> str:
    """Format one statement (no trailing ``;``)."""
    spans = [s for s in scan_comments(statement) if s.kind == SpanKind.VERSION]
    if not spans:
        return _sqlglot(statement)

    # Version comments that end the statement are cut off and formatted alone.
    trailing: list[CommentSpan] = []
    end = len(statement.rstrip())
    for span in reversed(spans):
        if span.end != end:
            break
        trailing.insert(0, span)
        end = len(statement[: span.start].rstrip())
    head = statement[:end]
    inner = [s for s in spans if s.start < end]

    pieces: list[str] = []
    if _has_code(head):
        pieces.append(_format_head_with_blocks(head, inner) if inner else _sqlglot(head))
    elif head.strip():
        pieces.append(head.strip())  # comments only
    pieces.extend(_format_block(statement, span, rules) for span in trailing)
    return "\n".join(pieces)


def _has_code(text: str) -> bool:
    """True when ``text`` has anything besides whitespace and comments."""
    return bool(significant_words(text))


def _sqlglot(statement: str) -> str:
    """Format with sqlglot (MySQL), or raise ``_Unformattable`` with a short reason."""
    try:
        formatted = sqlglot.transpile(statement, read="mysql", write="mysql", pretty=True)
    except Exception as error:  # sqlglot raises its own errors, and sometimes others
        first = str(error).strip().splitlines()[0] if str(error).strip() else type(error).__name__
        raise _Unformattable(first[:120]) from error
    return ";\n\n".join(p for p in formatted if p.strip())


# --- Version comments inside a statement ---


def _norm(word: str) -> str:
    """A token as compared before and after formatting: unquoted, upper case."""
    if len(word) >= 2 and word[0] == word[-1] and word[0] in '`"':
        word = word[1:-1]
    return word.upper()


def _format_head_with_blocks(head: str, spans: list[CommentSpan]) -> str:
    """Format a statement with version comments inside it; see the module docstring."""
    # 1. Inline the contents (markers removed) and remember where each one sits.
    inlined: list[str] = []
    length = 0
    position = 0
    ranges: list[tuple[int, int]] = []
    for span in spans:
        before = head[position : span.start] + " "
        inlined.append(before)
        length += len(before)
        content = head[span.marker_end : span.content_end].strip()
        ranges.append((length, length + len(content)))
        inlined.append(content + " ")
        length += len(content) + 1
        position = span.end
    inlined.append(head[position:])
    text = "".join(inlined)

    # 2. Format, then line up the tokens before and after.
    formatted = _sqlglot(text)
    before_words = significant_words(text)
    after_words = significant_words(formatted)
    before_norm = [_norm(text[a:b]) for a, b in before_words]
    after_norm = [_norm(formatted[a:b]) for a, b in after_words]
    opcodes = difflib.SequenceMatcher(None, before_norm, after_norm, autojunk=False).get_opcodes()

    def region(index: int) -> tuple[str, int, int, int, int]:
        for tag, a1, a2, b1, b2 in opcodes:
            if a1 <= index < a2:
                return tag, a1, a2, b1, b2
        raise _Unformattable("formatter could not place a version comment")

    def after_offset(index: int, *, start: bool) -> int:
        """Offset in ``formatted`` of the start (or end) of the token ``index`` maps to."""
        tag, a1, a2, b1, b2 = region(index)
        if tag == "equal":
            word = after_words[b1 + (index - a1)]
            return word[0] if start else word[1]
        # Rewritten tokens: only safe when the block covers the whole rewritten range.
        if start and index == a1:
            return after_words[b1][0] if b1 < len(after_words) else len(formatted)
        if not start and index == a2 - 1:
            return (
                after_words[b2 - 1][1]
                if b2 > b1
                else (after_words[b1][0] if b1 < len(after_words) else len(formatted))
            )
        raise _Unformattable("formatter rewrote part of a version comment")

    # 3. Put the markers back, from the end so earlier offsets stay valid.
    inserts: list[tuple[int, int, str]] = []  # (offset, order, text)
    for span, (low, high) in zip(spans, ranges, strict=True):
        first = next((i for i, (a, _) in enumerate(before_words) if a >= low), None)
        last_exclusive = next(
            (i for i, (a, _) in enumerate(before_words) if a >= high), len(before_words)
        )
        if first is None or first >= last_exclusive:
            raise _Unformattable("empty version comment")
        opening = head[span.start : span.marker_end] + " "
        inserts.append((after_offset(first, start=True), 1, opening))
        inserts.append((after_offset(last_exclusive - 1, start=False), 0, " */"))
    result = formatted
    for offset, _order, piece in sorted(inserts, key=lambda x: (x[0], x[1]), reverse=True):
        result = result[:offset] + piece + result[offset:]
    return result


# --- Version comments at the end of a statement ---


def _format_block(text: str, span: CommentSpan, rules: dict[str, Any]) -> str:
    """Format one version comment: marker, formatted content, ``*/``."""
    marker = text[span.start : span.marker_end]
    content = text[span.marker_end : span.content_end].strip()
    if not content:
        return text[span.start : span.end]
    lines = _format_content(content, rules)
    lines[0] = f"{marker} {lines[0]}"
    lines[-1] = f"{lines[-1]} */"
    return "\n".join(lines)


def _format_content(content: str, rules: dict[str, Any]) -> list[str]:
    """Lines for the content of a version comment (never contains ``*/``)."""
    first = content.split(None, 1)[0].upper()
    upper = " ".join(content.upper().split())
    lines: list[str] | None = None
    if upper.startswith(_PARTITION_START):
        lines = _partition_layout(_generic(content, rules), 0)
    elif first in _STATEMENT_WORDS:
        try:
            lines = _sqlglot(content).split("\n")
        except _Unformattable:
            lines = None
    if lines is None or any("*/" in line for line in lines):
        lines = [_generic(content, rules)]
    return lines


def _generic(content: str, rules: dict[str, Any]) -> str:
    """Single spaces between tokens and keyword case; nothing else changes."""
    upper = rules.get("keyword_case", "upper") == "upper"
    out: list[str] = []
    for token in tokenize(content):
        piece = content[token.start : token.end]
        if token.kind == Kind.PLAIN:
            piece = _WHITESPACE.sub(" ", piece)
        elif token.kind in _CASED_KINDS and upper:
            piece = piece.upper()
        out.append(piece)
    return "".join(out).strip()


def _top_level_groups(text: str) -> list[tuple[int, int]]:
    """Offsets ``(open, close)`` of the parenthesis groups that are not inside another."""
    groups: list[tuple[int, int]] = []
    depth = 0
    opened = 0
    for token in tokenize(text):
        if token.kind != Kind.OPERATOR:
            continue
        piece = text[token.start : token.end]
        if piece == "(":
            if depth == 0:
                opened = token.start
            depth += 1
        elif piece == ")" and depth > 0:
            depth -= 1
            if depth == 0:
                groups.append((opened, token.end - 1))
    return groups


def _split_commas(text: str) -> list[str]:
    """Split at commas that are not inside parentheses, strings or names."""
    pieces: list[str] = []
    depth = 0
    start = 0
    for token in tokenize(text):
        if token.kind != Kind.OPERATOR:
            continue
        piece = text[token.start : token.end]
        if piece == "(":
            depth += 1
        elif piece == ")":
            depth = max(0, depth - 1)
        elif piece == "," and depth == 0:
            pieces.append(text[start : token.start].strip())
            start = token.end
    pieces.append(text[start:].strip())
    return pieces


def _partition_layout(text: str, depth: int) -> list[str]:
    """Lay out ``PARTITION BY ... (PARTITION p0 ..., PARTITION p1 ...)``, one partition per line.

    Sub-partition lists nest one column further in. Text with no partition list
    comes back as one line.
    """
    indent = " " * depth
    group = None
    for opened, closed in _top_level_groups(text):
        inside = text[opened + 1 : closed].split(None, 1)
        if inside and inside[0].upper() in _PARTITION_WORDS:
            group = (opened, closed)  # the last one wins
    if group is None:
        return [indent + text]
    opened, closed = group
    head = text[:opened].strip()
    tail = text[closed + 1 :].strip()
    items = _split_commas(text[opened + 1 : closed])
    lines = [indent + head] if head else []
    for number, item in enumerate(items):
        item_lines = _partition_layout(item, depth + 1)
        prefix = "(" if number == 0 else " "
        item_lines[0] = indent + prefix + item_lines[0][depth + 1 :]
        if number < len(items) - 1:
            item_lines[-1] += ","
        lines.extend(item_lines)
    lines[-1] += ")"
    if tail:
        lines[-1] += " " + tail
    return lines
