"""
The schema page of the Object Browser.

Pure functions, no widgets: they turn one schema's cached details
(``services.schema_details``) into the markup the content panel shows and into the
plain text that ``G`` copies and ``F`` saves. Both come from one list of blocks
(``_Page``), so the copy equals the screen, as in the other copy texts.

Look (the concept the object tabs will use too): every block has a coloured title
and a thin rule above it; the "Facts to look at" block turns warning-coloured when
it has findings and success-coloured when it has none; findings name the tables,
columns and users concerned, not only how many there are; grant levels have one
colour each. Colours are theme variables (``$primary``, ``$warning`` ...), so they
follow the light and the dark theme.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import NamedTuple

from rich.markup import escape

from mydba_tui.renderers.copy_text import info_document, key_value_lines
from mydba_tui.renderers.table import table_text
from mydba_tui.services.errors import DbError
from mydba_tui.services.schema_details import (
    FRAGMENT_FREE_BYTES,
    FRAGMENT_SHARE,
    OBJECT_GRANTS_LISTED,
    SchemaDetails,
    SchemaDetailsCache,
)
from mydba_tui.ui.errors import error_markup, error_text
from mydba_tui.utils.format import format_bytes

_LABEL_WIDTH = 24
"""Width of the right-aligned label column (the longest label is 'Latest table update')."""

_RULE = "─" * 72
"""The thin line above every block."""


class Styled(NamedTuple):
    """A table cell with its own markup (several colours in one cell)."""

    text: str
    """The plain text (width, alignment, copy)."""
    markup: str
    """The same text as markup (already escaped)."""


_Cell = str | tuple[str, str] | Styled
"""A table cell: the text, the text with a markup style (``bold red``), or a ``Styled`` cell."""

_SECTION_STYLE = {
    "Schema": "$text-primary",
    "Size": "$text-accent",
    "Objects": "$text-secondary",
    "Storage engines": "$text-secondary",
    "Largest tables": "$text-accent",
    "Grants": "$text-primary",
}
"""Title colour of each block (theme variables)."""

LEVEL_STYLE = {
    "GLOBAL": "$text-warning",
    "SCHEMA": "$text-primary",
    "TABLE": "$text-success",
    "COLUMN": "$text-accent",
    "PROCEDURE": "$text-secondary",
    "FUNCTION": "$text-secondary",
}
"""One colour per grant level, in every grants table."""

_FINDING = "$text-warning"
_CLEAR = "$text-success"
_CRITICAL = "bold $text-error"


PRIVILEGES_WIDTH = 56
"""Width at which a privilege list wraps (the next line starts under the Privileges column)."""

_ALL_SCHEMA = frozenset(
    {
        "SELECT", "INSERT", "UPDATE", "DELETE", "CREATE", "DROP", "REFERENCES", "INDEX", "ALTER",
        "CREATE TEMPORARY TABLES", "LOCK TABLES", "CREATE VIEW", "SHOW VIEW", "CREATE ROUTINE",
        "ALTER ROUTINE", "EXECUTE", "EVENT", "TRIGGER",
    }
)  # fmt: skip
"""The privileges of a schema grant, without ``GRANT`` (the grant option)."""

_ALL_GLOBAL = _ALL_SCHEMA | {"PROCESS", "RELOAD", "FILE", "SUPER", "SHUTDOWN"}
"""The privileges of a global grant that the grants statement reads, without ``GRANT``."""


def split_privileges(text: str) -> list[str]:
    """The items of a privilege list; commas inside ``( )`` (column names) do not split."""
    items: list[str] = []
    depth = 0
    current = ""
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            items.append(current.strip())
            current = ""
        else:
            current += ch
    if current.strip():
        items.append(current.strip())
    return items


def display_privileges(text: str, level: str) -> str:
    """The privilege text of a grant: keywords upper case, and ``ALL PRIVILEGES`` for a full set.

    A GLOBAL or SCHEMA grant that has every privilege we read (the grant option aside)
    is shown as ``ALL PRIVILEGES``, with ``WITH GRANT OPTION`` when it has ``GRANT``.
    """
    upper = _privileges(text)
    full = _ALL_GLOBAL if level == "GLOBAL" else _ALL_SCHEMA if level == "SCHEMA" else None
    if full is not None:
        have = set(split_privileges(upper))
        if full <= have <= full | {"GRANT"}:
            return "ALL PRIVILEGES" + (" WITH GRANT OPTION" if "GRANT" in have else "")
    return upper


def wrap_privileges(text: str, width: int = PRIVILEGES_WIDTH) -> list[str]:
    """A privilege list cut into lines of at most ``width`` characters, at its commas.

    Every line but the last ends with the comma, so joining the lines with a space gives
    the text again.
    """
    items = split_privileges(text)
    if len(text) <= width or len(items) < 2:
        return [text]
    lines: list[str] = []
    line = ""
    for n, item in enumerate(items):
        piece = item + ("," if n < len(items) - 1 else "")
        if line and len(line) + 1 + len(piece) > width:
            lines.append(line)
            line = ""
        line = f"{line} {piece}" if line else piece
    lines.append(line)
    return lines


_USER = "bold"
_AT = "dim"
_HOST = "$text-accent"
_ANY_HOST = "bold $text-error"


def account(user: str, host: str) -> Styled:
    """``user@host`` in three colours: the name bold, the ``@`` dim, the host accent.

    A host that matches many machines (``%`` in it) is bold red: it is the part of an
    account a DBA checks first.
    """
    host_style = _ANY_HOST if "%" in host else _HOST
    markup = f"[{_USER}]{escape(user)}[/][{_AT}]@[/][{host_style}]{escape(host)}[/]"
    return Styled(f"{user}@{host}", markup)


def grants_table_markup(rows: Sequence[tuple[str, str, str, str, str]]) -> str:
    """The grants table of the table Grants tab and of the schema page.

    Args:
        rows: ``(user, host, level, privileges, note)`` per grant; the account is
            drawn in three colours (see ``account``), the note dim after the privileges
            (empty for none).

    Returns:
        Markup: a bold header, a rule, one line per grant, the level coloured.
        Empty input gives an empty string (the caller says ``No grants.``).
    """
    if not rows:
        return ""
    user_w = max(max(len(r[0]) + 1 + len(r[1]) for r in rows) + 2, 20)
    level_w = 8
    lines = [
        f"[bold]{'User':<{user_w}}{'Level':<{level_w}}Privileges[/bold]",
        f"{'─' * (user_w - 1)} {'─' * (level_w - 1)} {'─' * 40}",
    ]
    for user, host, level, privileges, note in rows:
        tail = f" [dim]{escape(note)}[/dim]" if note else ""
        style = LEVEL_STYLE.get(level, "")
        shown = f"[{style}]{level:<{level_w}}[/]" if style else f"{level:<{level_w}}"
        who = account(user, host)
        pad = " " * (user_w - len(who.text))
        parts = wrap_privileges(privileges)
        last = len(parts) - 1
        lines.append(f"{who.markup}{pad}{shown}{escape(parts[0])}{tail if last == 0 else ''}")
        for n, part in enumerate(parts[1:], start=1):
            hang = " " * (user_w + level_w)
            lines.append(f"{hang}{escape(part)}{tail if n == last else ''}")
    return "\n".join(lines)


def _privileges(text: str) -> str:
    """Privilege keywords in upper case, one space after each comma.

    The column names of a column grant stay as they are.
    """
    items = []
    for item in split_privileges(text):
        head, sep, tail = item.partition(" (")
        items.append(head.upper() + sep + tail)
    return ", ".join(items)


def _padded(text: str, width: int, right: bool) -> str:
    return f"{text:>{width}}" if right else f"{text:<{width}}"


class _Page:
    """Collects the page twice: as markup for the screen and as plain text for the copy."""

    def __init__(self) -> None:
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
        self.markup.append(f"[dim]{_RULE}[/dim]")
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
            self.markup.append(f"[dim]{label:>{_LABEL_WIDTH}}:[/dim] {shown}")
        self.plain.append(key_value_lines([(label, value) for label, value, _ in pairs], ": "))

    def note(self, text: str, markup: str = "") -> None:
        """One line of text (dim by default)."""
        self.markup.append(markup or f"[dim]{escape(text)}[/dim]")
        self.plain.append(text)

    def table(
        self,
        headers: Sequence[str],
        rows: Sequence[Sequence[_Cell]],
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
        head = "  ".join(_padded(h, widths[i], i in right_set) for i, h in enumerate(headers))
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
                    shown = escape(_padded(line, widths[i], i in right_set))
                    cells.append(f"[{style}]{shown}[/]" if style and line else shown)
                self.markup.append("  " + "  ".join(cells))
        self.plain.append(table_text(list(headers), copy_rows or plain_rows, fmt))


def _stamp(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S") if value else ""


def _percent(part: int, whole: int) -> str:
    return f"{part / whole * 100:.1f}%" if whole > 0 else ""


def _size(value: int) -> str:
    return format_bytes(value)


def _with_bytes(value: int) -> str:
    """A size with its exact byte count, for the copy."""
    return f"{format_bytes(value)} ({value})"


def _more(page: _Page, count: int, listed: int, what: str) -> None:
    """The line that says how many of a list are not shown."""
    if count > listed:
        page.note(f"  {count - listed:,} more {what} not listed.")


def _findings(page: _Page, entry: SchemaDetails, cache: SchemaDetailsCache, fmt: str) -> None:
    """The "Facts to look at" block: each finding names what it is about."""
    collation_listed = entry.other_collation or []
    fragmented_listed = entry.fragmented_tables or []
    counts = [
        entry.no_primary_key,
        entry.collation_differs,
        entry.fragmented,
        len(entry.autoinc),
    ]
    found = sum(1 for n in counts if n)
    if found:
        page.heading("Facts to look at", _FINDING, f"⚠ {found} to look at")
    else:
        page.heading("Facts to look at", _CLEAR, "✔ nothing to report")

    if entry.no_primary_key:
        page.subheading("⚠ Tables without a primary key", _FINDING, entry.no_primary_key)
        if entry.without_pk is None:
            page.note("The table names need MySQL 8.0 (window functions).")
        else:
            nopk = entry.without_pk
            page.table(
                ["Table", "Engine", "Rows (approx)", "Size"],
                [[t.name, t.engine or "-", f"{t.rows:,}", _size(t.total_size)] for t in nopk],
                right=(2, 3),
                copy_rows=[
                    [t.name, t.engine or "-", f"{t.rows:,}", _with_bytes(t.total_size)]
                    for t in nopk
                ],
                fmt=fmt,
            )
            _more(page, entry.no_primary_key, len(nopk), "tables")

    if entry.collation_differs:
        page.subheading(
            f"⚠ Tables with another collation than the schema ({entry.collation})",
            _FINDING,
            entry.collation_differs,
        )
        if entry.other_collation is None:
            page.note("The table names need MySQL 8.0 (window functions).")
        else:
            page.table(
                ["Table", "Table collation", "Schema default", "Size"],
                [
                    [t.name, (t.collation, _FINDING), entry.collation, _size(t.total_size)]
                    for t in collation_listed
                ],
                right=(3,),
                copy_rows=[
                    [t.name, t.collation, entry.collation, _with_bytes(t.total_size)]
                    for t in collation_listed
                ],
                fmt=fmt,
            )
            _more(page, entry.collation_differs, len(collation_listed), "tables")

    if entry.fragmented:
        page.subheading(
            f"⚠ Fragmented tables (over {format_bytes(FRAGMENT_FREE_BYTES)} free and over "
            f"{FRAGMENT_SHARE * 100:.0f}% of the table size)",
            _FINDING,
            entry.fragmented,
        )
        if entry.fragmented_tables is None:
            page.note("The table names need MySQL 8.0 (window functions).")
        else:
            page.table(
                ["Table", "Size", "Free space", "Free of file"],
                [
                    [
                        t.name,
                        _size(t.total_size),
                        _size(t.data_free),
                        (f"{t.free_pct:.1f}%", _CRITICAL if t.free_pct >= 50 else _FINDING),
                    ]
                    for t in fragmented_listed
                ],
                right=(1, 2, 3),
                copy_rows=[
                    [
                        t.name,
                        _with_bytes(t.total_size),
                        _with_bytes(t.data_free),
                        f"{t.free_pct:.1f}%",
                    ]
                    for t in fragmented_listed
                ],
                fmt=fmt,
            )
            _more(page, entry.fragmented, len(fragmented_listed), "tables")

    if cache.autoinc_error is not None:
        page.subheading("Auto increment columns", _FINDING)
        page.note(
            f"Not read: {error_text(cache.autoinc_error)}. Press R to read again.",
        )
    elif entry.autoinc:
        page.subheading(
            "⚠ Auto increment columns at 80% or more of their range", _FINDING, len(entry.autoinc)
        )
        cells: list[list[_Cell]] = []
        for a in entry.autoinc:
            style = _CRITICAL if a.level == "critical" else _FINDING
            cells.append(
                [
                    a.table,
                    a.column,
                    a.column_type,
                    f"{a.next_value:,}",
                    f"{a.max_value:,}",
                    (f"{a.usage * 100:.1f}% {a.level}", style),
                ]
            )
        page.table(
            ["Table", "Column", "Type", "Next value", "Maximum", "Usage"],
            cells,
            right=(3, 4, 5),
            fmt=fmt,
        )

    dates = [
        ("Oldest table created", _stamp(entry.oldest_create), ""),
        ("Newest table created", _stamp(entry.newest_create), ""),
        ("Latest table update", _stamp(entry.latest_update), ""),
    ]
    dates = [d for d in dates if d[1]]
    if dates:
        page.blank()
        page.facts(dates)


def _grants(
    page: _Page, entry: SchemaDetails, cache: SchemaDetailsCache, fmt: str, reconnect: str
) -> None:
    """The grants block: schema level rows, then the grants on tables and columns."""
    page.heading("Grants", _SECTION_STYLE["Grants"])
    if cache.grants_error is not None:
        page.markup.append(error_markup(cache.grants_error, reconnect=reconnect))
        page.plain.append(error_text(cache.grants_error))
        return
    grants = cache.grants_for(entry.name)
    objects = cache.object_grants_for(entry.name)
    if not grants and not objects:
        page.note("No grants.")
        return
    if grants:
        rows = [
            (
                g.user,
                g.host,
                g.level,
                display_privileges(g.privileges, g.level),
                f"(pattern {g.pattern})" if g.level == "SCHEMA" and g.pattern != entry.name else "",
            )
            for g in grants
        ]
        page.markup.append(grants_table_markup(rows))
        page.plain.append(
            table_text(
                ["User", "Level", "Privileges"],
                [[f"{u}@{h}", lv, p + (f" {n}" if n else "")] for u, h, lv, p, n in rows],
                fmt,
            )
        )
    else:
        page.note("No grants at the global or schema level.")
    if objects:
        shown = objects[:OBJECT_GRANTS_LISTED]
        page.subheading(
            "Grants on objects of this schema (tables, views, columns, procedures, functions)",
            LEVEL_STYLE["TABLE"],
            len(objects),
        )
        page.table(
            ["User", "Level", "Object", "Privileges"],
            [
                [
                    account(g.user, g.host),
                    (g.level, LEVEL_STYLE.get(g.level, "")),
                    g.object,
                    "\n".join(wrap_privileges(_privileges(g.privileges))),
                ]
                for g in shown
            ],
            fmt=fmt,
        )
        _more(page, len(objects), len(shown), "grants")


def _build(entry: SchemaDetails, cache: SchemaDetailsCache, fmt: str, reconnect: str) -> _Page:
    page = _Page()
    total = entry.total_size
    read = cache.read_at.strftime("%H:%M:%S")
    page.markup.append(
        f"[bold $text-primary]{escape(entry.name)}[/] [dim](schema)  read {read}[/dim]"
    )
    page.plain.append(f"Details read {cache.read_at:%Y-%m-%d %H:%M:%S}")

    # --- Schema ---
    page.heading("Schema", _SECTION_STYLE["Schema"])
    pairs = [
        ("Character set", entry.character_set, ""),
        ("Collation", entry.collation, ""),
    ]
    if entry.encryption is not None:
        on = entry.encryption.upper() in ("YES", "Y")
        pairs.append(
            (
                "Default encryption",
                entry.encryption,
                f"[{_CLEAR if on else 'dim'}]{entry.encryption}[/]",
            )
        )
    if entry.read_only is not None:
        word = "yes" if entry.read_only else "no"
        pairs.append(("Read only", word, f"[{_FINDING}]{word}[/]" if entry.read_only else ""))
    page.facts(pairs)

    # --- Size ---
    page.heading("Size", _SECTION_STYLE["Size"], "(estimates from the table statistics)")
    if entry.tables == 0:
        page.note("No tables.")
    else:
        sized = [
            ("Data size", _size(entry.data_size), _with_bytes(entry.data_size)),
            ("Index size", _size(entry.index_size), _with_bytes(entry.index_size)),
            ("Total size", _size(total), _with_bytes(total)),
            ("Free space", _size(entry.data_free), _with_bytes(entry.data_free)),
        ]
        width = max(len(s[1]) for s in sized)
        for label, value, _ in sized:
            bold = "[bold]" if label == "Total size" else ""
            end = "[/]" if bold else ""
            page.markup.append(f"[dim]{label:>{_LABEL_WIDTH}}:[/dim] {bold}{value:>{width}}{end}")
        page.plain.append(key_value_lines([(label, copy) for label, _, copy in sized], ": "))
        frag = f"{entry.fragmentation_pct:.1f}%"
        more = [
            (
                "Fragmentation",
                frag,
                f"[{_FINDING}]{frag}[/]" if entry.fragmentation_pct >= FRAGMENT_SHARE * 100 else "",
            ),
            (
                "Free of file",
                f"{entry.free_of_file_pct:.1f}%",
                f"[{_FINDING}]{entry.free_of_file_pct:.1f}%[/]"
                if entry.fragmentation_pct >= FRAGMENT_SHARE * 100
                else "",
            ),
            ("Rows (approx)", f"{entry.rows:,}", ""),
        ]
        share = _percent(total, cache.server_size)
        if share:
            more.append(("Share of server", share, ""))
        page.facts(more)

    # --- Objects ---
    page.heading("Objects", _SECTION_STYLE["Objects"])
    counts = [
        ("Tables", entry.tables),
        ("Views", entry.views),
        ("Procedures", entry.procedures),
        ("Functions", entry.functions),
        ("Events", entry.events),
        ("Triggers", entry.triggers),
    ]
    if entry.partitioned:
        counts.append(("Partitioned tables", entry.partitioned))
    page.facts(
        [(label, f"{value:,}", f"[bold]{value:,}[/]" if value else "") for label, value in counts]
    )

    # --- Storage engines ---
    if cache.engines_error is not None:
        page.heading("Storage engines", _SECTION_STYLE["Storage engines"])
        page.note(f"Not read: {error_text(cache.engines_error)}. Press R to read again.")
    elif entry.engines:
        page.heading("Storage engines", _SECTION_STYLE["Storage engines"])
        page.table(
            ["Engine", "Tables", "Total size"],
            [[e.engine or "-", f"{e.tables:,}", _size(e.total_size)] for e in entry.engines],
            right=(1, 2),
            copy_rows=[
                [e.engine or "-", f"{e.tables:,}", _with_bytes(e.total_size)] for e in entry.engines
            ],
            fmt=fmt,
        )

    # --- Largest tables ---
    if entry.largest:
        page.heading("Largest tables", _SECTION_STYLE["Largest tables"])
        listed = entry.largest
        page.table(
            ["Table", "Engine", "Rows (approx)", "Data", "Index", "Total", "Share"],
            [
                [
                    t.name,
                    t.engine or "-",
                    f"{t.rows:,}",
                    _size(t.data_size),
                    _size(t.index_size),
                    _size(t.total_size),
                    _percent(t.total_size, total) or "-",
                ]
                for t in listed
            ],
            right=(2, 3, 4, 5, 6),
            copy_rows=[
                [
                    t.name,
                    t.engine or "-",
                    f"{t.rows:,}",
                    _with_bytes(t.data_size),
                    _with_bytes(t.index_size),
                    _with_bytes(t.total_size),
                    _percent(t.total_size, total) or "-",
                ]
                for t in listed
            ],
            fmt=fmt,
        )
        _more(page, entry.tables, len(listed), "tables")
    elif entry.largest is None and cache.largest_error is not None:
        page.heading("Largest tables", _SECTION_STYLE["Largest tables"])
        page.note(f"Not read: {error_text(cache.largest_error)}. Press R to read again.")

    _findings(page, entry, cache, fmt)
    _grants(page, entry, cache, fmt, reconnect)
    return page


def render_schema(
    entry: SchemaDetails, cache: SchemaDetailsCache, *, fmt: str = "mysql", reconnect: str = ""
) -> str:
    """The page of one schema as markup for the content panel."""
    return "\n".join(_build(entry, cache, fmt, reconnect).markup)


def schema_copy_text(entry: SchemaDetails, cache: SchemaDetailsCache, *, fmt: str = "mysql") -> str:
    """The plain text of the page, as ``G`` copies and ``F`` saves it."""
    page = _build(entry, cache, fmt, "")
    return info_document(f"schema {entry.name}", "\n".join(page.plain))


def state_text(kind: str, error: DbError | None = None, reconnect: str = "") -> str:
    """The text of a schema page that has no data yet.

    Args:
        kind: ``idle`` (not read), ``error`` (the read failed) or ``missing``
            (the schema is not in the cache).
        error: The error of a failed read.
        reconnect: The reconnect hint for an error text.
    """
    if kind == "error" and error is not None:
        return error_markup(error, reconnect=reconnect)
    if kind == "missing":
        return "[dim]Not in the schema details. Press R to read them again.[/dim]"
    return "[dim]Schema details are not read yet. Press R to read them.[/dim]"
