"""
Shared table cell rendering helpers.

Provides type-aware cell formatting and coloring used to present database
values consistently across the SQL Workspace results and the Administration
lists. Cell values are colored by their Python type, and JSON strings are
syntax-highlighted.
"""

import re
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from rich.style import Style
from rich.text import Text

# --- Cell coloring palette ---

S_NULL = Style(color="#666666", italic=True)  # Gray — NULL
S_NUMBER = Style(color="#b5cea8")  # Light green — integers
S_DECIMAL = Style(color="#d7ba7d")  # Warm gold — decimals/floats
S_STRING = Style(color="#ce9178")  # Orange — strings (same as SQL editor)
S_DATE = Style(color="#4ec9b0")  # Teal — dates/times
S_BINARY = Style(color="#c586c0")  # Purple — binary/hex
S_BORDER = Style(color="#555555")  # Dark gray — table borders
S_HEADER = Style(bold=True)  # Bold — column headers
S_JSON_KEY = Style(color="#569cd6")  # Blue — JSON keys
S_JSON_STRING = Style(color="#ce9178")  # Orange — JSON strings
S_JSON_NUMBER = Style(color="#b5cea8")  # Light green — JSON numbers
S_JSON_BOOL = Style(color="#7daf9c")  # Muted teal — JSON booleans/null
S_JSON_BRACE = Style(color="#cccccc")  # Light gray — braces/brackets


def format_cell(val: Any) -> str:
    """Format a cell value for display.

    - Binary → always hex
    - Text → full content (no truncation)
    - NULL → literal "NULL" string
    """
    if val is None:
        return "NULL"
    if isinstance(val, (bytes, bytearray)):
        return "0x" + val.hex().upper()
    return str(val)


def looks_like_datetime(s: str) -> bool:
    """Quick check if a string looks like a date/datetime."""
    if len(s) >= 10 and s[4:5] == "-" and s[7:8] == "-":
        return True  # YYYY-MM-DD...
    if len(s) == 8 and s[2:3] == ":" and s[5:6] == ":":
        return True  # HH:MM:SS
    return False


def cell_style(val: Any) -> Style:
    """Determine the display style for a cell value based on its Python type."""
    if val is None:
        return S_NULL
    if isinstance(val, (bytes, bytearray)):
        return S_BINARY
    if isinstance(val, int):
        return S_NUMBER
    if isinstance(val, (float, Decimal)):
        return S_DECIMAL
    if isinstance(val, (datetime, date, time, timedelta)):
        return S_DATE
    s = str(val)
    if looks_like_datetime(s):
        return S_DATE
    return S_STRING


def is_json(s: str) -> bool:
    """Quick check if a string looks like JSON."""
    stripped = s.strip()
    if not stripped:
        return False
    if (stripped[0] == "{" and stripped[-1] == "}") or (stripped[0] == "[" and stripped[-1] == "]"):
        import json

        try:
            json.loads(stripped)
            return True
        except (json.JSONDecodeError, ValueError):
            return False
    return False


_JSON_TOKEN_RE = re.compile(
    r"""
    (?P<string>"(?:[^"\\]|\\.)*")  |
    (?P<number>-?\d+\.?\d*(?:[eE][+-]?\d+)?)  |
    (?P<bool>true|false|null)  |
    (?P<brace>[{}\[\]])  |
    (?P<punct>[,:])  |
    (?P<ws>\s+)  |
    (?P<other>.)
    """,
    re.VERBOSE,
)


def highlight_json(s: str) -> Text:
    """Highlight a JSON string with colors."""
    text = Text()
    tokens = list(_JSON_TOKEN_RE.finditer(s))
    for idx, match in enumerate(tokens):
        token = match.group()
        kind = match.lastgroup

        if kind == "string":
            # Check if this string is a key (followed by :)
            is_key = False
            for lookahead in tokens[idx + 1 :]:
                if lookahead.lastgroup == "ws":
                    continue
                if lookahead.group() == ":":
                    is_key = True
                break
            if is_key:
                text.append(token, style=S_JSON_KEY)
            else:
                text.append(token, style=S_JSON_STRING)
        elif kind == "number":
            text.append(token, style=S_JSON_NUMBER)
        elif kind == "bool":
            text.append(token, style=S_JSON_BOOL)
        elif kind == "brace":
            text.append(token, style=S_JSON_BRACE)
        elif kind == "punct":
            text.append(token, style=S_JSON_BRACE)
        else:
            text.append(token)
    return text


# --- Number alignment ---

# Placeholders that mean "no value": they never decide whether a column is numeric.
_BLANK_STRINGS = frozenset({"", "NULL", "-", "—"})

# A formatted number: sign, digits (optional thousands separators), fraction,
# exponent, then an optional unit from a fixed set (so identifiers that start
# with digits are not mistaken for numbers).
_NUMBER_RE = re.compile(
    r"""^[+-]?
    (?:\d{1,3}(?:,\d{3})+|\d+)
    (?:\.\d+)?
    (?:[eE][+-]?\d+)?
    (?:\ ?(?:
        %|ps|ns|us|µs|ms|s|min|h|d|bytes?
        |B|KB|MB|GB|TB|PB|EB|K|M|G|T|P|E
        |KiB|MiB|GiB|TiB|PiB|EiB
    ))?
    $""",
    re.VERBOSE,
)


def _is_blank(val: Any) -> bool:
    """True for ``None`` and the placeholder strings that stand for "no value"."""
    return val is None or (isinstance(val, str) and val.strip() in _BLANK_STRINGS)


def is_numeric_value(val: Any, *, parse_strings: bool) -> bool:
    """True if ``val`` is a number: a typed number, or (optionally) a numeric string.

    Args:
        val: The cell value.
        parse_strings: Also accept strings shaped like a number with an optional
            unit (``1,234``, ``12.5 ms``, ``42%``). Use it for grids whose cells
            are already display strings; leave it off when real types are known.
    """
    if isinstance(val, bool):
        return False
    if isinstance(val, (int, float, Decimal)):
        return True
    if parse_strings and isinstance(val, str):
        return _NUMBER_RE.match(val.strip()) is not None
    return False


def numeric_columns(rows: Sequence[Sequence[Any]], *, parse_strings: bool) -> list[bool]:
    """Decide per column whether it is numeric.

    A column is numeric when it has at least one number and every other value
    is blank. A column of only blanks, or with any text, is not numeric.
    """
    width = max((len(r) for r in rows), default=0)
    seen = [False] * width
    ok = [True] * width
    for row in rows:
        for i, val in enumerate(row):
            if not ok[i] or _is_blank(val):
                continue
            if is_numeric_value(val, parse_strings=parse_strings):
                seen[i] = True
            else:
                ok[i] = False
    return [s and o for s, o in zip(seen, ok, strict=True)]


def align_cell(cell: Text, right: bool) -> Text:
    """Return a copy of ``cell`` right-justified when ``right`` is true."""
    if not right:
        return cell
    aligned = cell.copy()
    aligned.justify = "right"
    return aligned


def align_header(label: str, right: bool) -> Text:
    """A column header label, right-justified for numeric columns."""
    return Text(label, justify="right" if right else "left")


def styled_display_cell(text: str) -> Text:
    """Style a cell whose value is already a display string.

    Like ``styled_cell``, but a string shaped like a number (``1,234``, ``12.5 ms``,
    ``42%``) gets the number colours: integers light green, anything with a
    fraction, exponent or unit gold. Used by grids that only have display strings,
    such as the Performance tab.
    """
    stripped = text.strip()
    if not is_numeric_value(stripped, parse_strings=True):
        return styled_cell(text)
    plain_int = stripped.lstrip("+-").replace(",", "").isdigit()
    t = Text(text)
    t.stylize(S_NUMBER if plain_int else S_DECIMAL)
    return t


def styled_cell(val: Any) -> Text:
    """Create a styled Text for a single cell value."""
    s = format_cell(val)
    style = cell_style(val)

    # If it's a string value and looks like JSON, highlight it
    if style == S_STRING and isinstance(val, str) and is_json(val):
        return highlight_json(val)

    t = Text(s)
    t.stylize(style)
    return t


# --- Lock mode / type explanations ---

# InnoDB row-lock mode components (from performance_schema data_locks /
# sys.innodb_lock_waits). A mode is a comma-separated combination, e.g.
# "X,REC_NOT_GAP" or "S,GAP".
_INNODB_LOCK_COMPONENTS = {
    "X": "Exclusive",
    "S": "Shared",
    "IX": "Intention Exclusive",
    "IS": "Intention Shared",
    "GAP": "gap lock",
    "REC_NOT_GAP": "record only (no gap)",
    "INSERT_INTENTION": "insert intention",
    "AUTO_INC": "auto-increment",
    "UNKNOWN": "unknown",
}

# Metadata (table) lock types from the MDL subsystem.
_MDL_LOCK_TYPES = {
    "INTENTION_EXCLUSIVE": "Intention Exclusive",
    "SHARED": "Shared",
    "SHARED_HIGH_PRIO": "Shared (high priority)",
    "SHARED_READ": "Shared Read",
    "SHARED_WRITE": "Shared Write",
    "SHARED_UPGRADABLE": "Shared Upgradable",
    "SHARED_NO_WRITE": "Shared, No Write",
    "SHARED_NO_READ_WRITE": "Shared, No Read/Write",
    "EXCLUSIVE": "Exclusive",
}


def explain_lock_mode(mode: str) -> str:
    """Return a human-readable explanation of a lock mode/type, or "" if empty.

    Handles InnoDB row-lock modes (comma-separated components such as
    "X,REC_NOT_GAP") and MDL lock types (single words such as "SHARED_READ").
    Unknown tokens are passed through unchanged so nothing is hidden.
    """
    mode = (mode or "").strip()
    if not mode:
        return ""

    # MDL single-word type.
    if mode in _MDL_LOCK_TYPES:
        return _MDL_LOCK_TYPES[mode]

    # InnoDB comma-separated components.
    parts = [p.strip() for p in mode.split(",") if p.strip()]
    explained = [_INNODB_LOCK_COMPONENTS.get(p, p) for p in parts]
    return ", ".join(explained)


# --- Text tables (SQL Workspace results, Administration detail views, copy text) ---


def table_rich(col_names: Sequence[str], rows: Sequence[Sequence[Any]], fmt: str) -> Text:
    """Build a coloured Rich Text table (``fmt``: ``mysql`` bordered or ``simple``)."""
    # Calculate widths and format cells
    col_widths = [len(name) for name in col_names]
    cell_strings: list[list[str]] = []
    for row in rows:
        str_row = []
        for i, val in enumerate(row):
            s = format_cell(val)
            str_row.append(s)
            if i < len(col_widths):
                col_widths[i] = max(col_widths[i], len(s))
        cell_strings.append(str_row)

    # Numeric columns are right-aligned: header and cells pad on the left.
    numeric = numeric_columns(rows, parse_strings=False)
    numeric = (numeric + [False] * len(col_widths))[: len(col_widths)]

    def pad(i: int, cell_len: int) -> str:
        """Padding that fills a cell to its column width (none past the last name)."""
        return " " * (col_widths[i] - cell_len) if i < len(col_widths) else ""

    def lead(i: int, cell_len: int) -> str:
        """Left padding for a numeric column's cell (empty otherwise)."""
        return pad(i, cell_len) if i < len(numeric) and numeric[i] else ""

    def trail(i: int, cell_len: int) -> str:
        """Right padding for a text column's cell (empty for numeric ones)."""
        return "" if i < len(numeric) and numeric[i] else pad(i, cell_len)

    def head(i: int, name: str) -> str:
        """A header padded to the column width, aligned like its cells."""
        if numeric[i]:
            return f"{name:>{col_widths[i]}}"
        return f"{name:<{col_widths[i]}}"

    text = Text()

    if fmt == "mysql":
        border = "+" + "+".join("-" * (w + 2) for w in col_widths) + "+"
        text.append(border + "\n", style=S_BORDER)

        # Header
        text.append("|", style=S_BORDER)
        for i, name in enumerate(col_names):
            text.append(f" {head(i, name)} ", style=S_HEADER)
            text.append("|", style=S_BORDER)
        text.append("\n")
        text.append(border + "\n", style=S_BORDER)

        # Data rows
        for row_idx, row in enumerate(rows):
            text.append("|", style=S_BORDER)
            for i, val in enumerate(row):
                n = len(cell_strings[row_idx][i])
                text.append(" ")
                text.append(lead(i, n))
                text.append_text(styled_cell(val))
                text.append(trail(i, n))
                text.append(" ", style=S_BORDER)
                text.append("|", style=S_BORDER)
            text.append("\n")
        text.append(border, style=S_BORDER)
    else:
        # Simple format
        hdr = "  ".join(head(i, name) for i, name in enumerate(col_names))
        text.append(hdr + "\n", style=S_HEADER)
        sep = "  ".join("-" * w for w in col_widths)
        text.append(sep + "\n", style=S_BORDER)

        for row_idx, row in enumerate(rows):
            for i, val in enumerate(row):
                n = len(cell_strings[row_idx][i])
                text.append(lead(i, n))
                text.append_text(styled_cell(val))
                text.append(trail(i, n))
                if i < len(row) - 1:
                    text.append("  ")
            text.append("\n")

    return text


def table_lines(col_names: Sequence[str], rows: Sequence[Sequence[Any]], fmt: str) -> list[str]:
    """Build the same table as plain lines (log file, copy text; no colours)."""
    col_widths = [len(name) for name in col_names]
    str_rows: list[list[str]] = []
    for row in rows:
        str_row = [format_cell(val) for val in row]
        for i, s in enumerate(str_row):
            if i < len(col_widths):
                col_widths[i] = max(col_widths[i], len(s))
        str_rows.append(str_row)

    lines: list[str] = []
    if fmt == "mysql":
        border = "+" + "+".join("-" * (w + 2) for w in col_widths) + "+"
        hdr = "|" + "|".join(f" {name:<{col_widths[i]}} " for i, name in enumerate(col_names)) + "|"
        lines.append(border)
        lines.append(hdr)
        lines.append(border)
        for str_row in str_rows:
            row_line = (
                "|"
                + "|".join(
                    f" {val:<{col_widths[i]}} " if i < len(col_widths) else f" {val} "
                    for i, val in enumerate(str_row)
                )
                + "|"
            )
            lines.append(row_line)
        lines.append(border)
    else:
        hdr = "  ".join(f"{name:<{col_widths[i]}}" for i, name in enumerate(col_names))
        sep = "  ".join("-" * w for w in col_widths)
        lines.append(hdr)
        lines.append(sep)
        for str_row in str_rows:
            row_line = "  ".join(
                f"{val:<{col_widths[i]}}" if i < len(col_widths) else val
                for i, val in enumerate(str_row)
            )
            lines.append(row_line)
    return lines


def table_text(col_names: Sequence[str], rows: Sequence[Sequence[Any]], fmt: str) -> str:
    """The plain table as one string (no trailing newline)."""
    return "\n".join(table_lines(col_names, rows, fmt))
