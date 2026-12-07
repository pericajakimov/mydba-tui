"""
What a SQL Workspace statement does to the session's current database.

After a run the Workspace needs the session's current database (status bar,
autocomplete). Asking the server costs a round trip per run
(``SELECT DATABASE()``), and almost no statement changes it. So the client
classifies each statement that ran without error:

- ``UNCHANGED``: the statement cannot change the current database (``SELECT``,
  DML, ``SHOW``, ``SET``, ``CALL``, most DDL, ...).
- ``set_to(name)``: ``USE name``; the new database is known without asking.
- ``UNKNOWN``: anything else, or anything the classifier cannot read; the
  Workspace then asks the server once at the end of the batch.

Only the first keyword is read, after leading comments. Nothing here runs SQL.
See ``docs/16-coding-standards.md`` (SQL Round Trips).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Statements that cannot change the session's current database. A stored
# program cannot run USE, and the server restores the database when it returns.
_UNCHANGED_KEYWORDS = frozenset(
    {
        "alter",
        "analyze",
        "begin",
        "call",
        "check",
        "checksum",
        "commit",
        "create",
        "deallocate",
        "delete",
        "desc",
        "describe",
        "do",
        "execute",
        "explain",
        "flush",
        "grant",
        "handler",
        "insert",
        "kill",
        "load",
        "lock",
        "optimize",
        "prepare",
        "release",
        "repair",
        "replace",
        "revoke",
        "rollback",
        "savepoint",
        "select",
        "set",
        "show",
        "start",
        "table",
        "truncate",
        "unlock",
        "update",
        "values",
        "with",
        "xa",
    }
)

_LEADING_NOISE = re.compile(
    r"""\A(?:\s+|--[^\n]*(?:\n|\Z)|\#[^\n]*(?:\n|\Z)|/\*(?![!+]).*?\*/)""",
    re.DOTALL,
)
_WORD = re.compile(r"\A[A-Za-z_]+")
_USE_NAME = re.compile(
    r"""\A\s+(?:`((?:[^`]|``)+)`|([A-Za-z0-9_$\u0080-\uffff]+))\s*;?\s*\Z""",
    re.DOTALL,
)


@dataclass(frozen=True, slots=True)
class DatabaseEffect:
    """The effect of one statement on the current database.

    Attributes:
        kind: ``unchanged``, ``set``, or ``unknown``.
        database: The new database when ``kind`` is ``set``.
    """

    kind: str
    database: str = ""


UNCHANGED = DatabaseEffect("unchanged")
UNKNOWN = DatabaseEffect("unknown")


def set_to(name: str) -> DatabaseEffect:
    """The effect of ``USE name``."""
    return DatabaseEffect("set", name)


def _strip_leading_comments(statement: str) -> str:
    text = statement
    while True:
        match = _LEADING_NOISE.match(text)
        if match is None or match.end() == 0:
            return text
        text = text[match.end() :]


def database_effect(statement: str, lower_case_names: int = 0) -> DatabaseEffect:
    """Classify what a successful statement does to the current database.

    Args:
        statement: One statement as the Workspace sent it.
        lower_case_names: The server's ``lower_case_table_names``. With 1 the
            server stores names in lower case, so ``USE Name`` gives ``name``.
            With 2 the reported case depends on how the database was created,
            so ``USE`` is ``UNKNOWN`` (the server is asked).

    Returns:
        ``UNCHANGED``, ``set_to(name)``, or ``UNKNOWN``.
    """
    text = _strip_leading_comments(statement or "")
    if text.startswith("("):
        return UNCHANGED  # (SELECT ...) UNION ...
    match = _WORD.match(text)
    if match is None:
        return UNKNOWN  # empty, an executable comment (/*! ... */), or unreadable
    keyword = match.group(0).lower()
    rest = text[match.end() :]

    if keyword == "use":
        name_match = _USE_NAME.match(rest)
        if name_match is None or lower_case_names == 2:
            return UNKNOWN
        quoted, plain = name_match.group(1), name_match.group(2)
        name = quoted.replace("``", "`") if quoted is not None else plain
        return set_to(name.lower() if lower_case_names == 1 else name)

    if keyword == "drop":
        # DROP DATABASE of the current database leaves no current database.
        second = _WORD.match(rest.lstrip())
        if second is not None and second.group(0).lower() in ("database", "schema"):
            return UNKNOWN
        return UNCHANGED

    if keyword in _UNCHANGED_KEYWORDS:
        return UNCHANGED
    return UNKNOWN
