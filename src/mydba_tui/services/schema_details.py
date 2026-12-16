"""
Schema details service.

Reads the details of every schema on the server with a few aggregate statements
(sizes, character set and collation, object counts, storage engines, the largest
tables, auto increment usage, grants) and keeps them in a plain data object, the
*schema details cache*. The Object Browser reads it once after connecting and
again on ``R``; selecting a schema draws from the cache and sends nothing.

All SQL is in ``sql/browser/schema_*.sql`` and is logged to the SQL log. The first
statement (the schema header) is the only one whose failure fails the load; the
others fail on their own and only affect their section.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from mydba_tui.logging import log_sql
from mydba_tui.services.errors import DbError, classify
from mydba_tui.services.sql_loader import load_sql

_log = logging.getLogger("mydba.schema_details")

LARGEST_TABLES = 10
"""How many large tables the statement keeps per schema (the statement has the same number)."""

FINDINGS_LISTED = 20
"""How many tables of one finding the statement keeps per schema (same number in the statement)."""

OBJECT_LEVELS = ("TABLE", "COLUMN", "PROCEDURE", "FUNCTION")
"""Grant levels that belong to a single object of a schema."""

OBJECT_GRANTS_LISTED = 50
"""How many table and column grants the page lists for one schema."""

FRAGMENT_FREE_BYTES = 100 * 1024 * 1024
"""Free space from which a table counts as fragmented (the header statement has the same number)."""

FRAGMENT_SHARE = 0.30
"""Share of free space in a table from which it counts as fragmented (same in the statement)."""

AUTOINC_WARNING = 0.80
"""Auto increment usage from which a column is listed (the statement has the same number)."""

AUTOINC_CRITICAL = 0.95
"""Auto increment usage from which a column is marked critical."""

# errno of a server that lacks a column or a table (MySQL 5.7, MariaDB) and of a
# statement the server cannot parse (window functions before MySQL 8.0).
_ERR_UNKNOWN_COLUMN = 1054
_ERR_NO_SUCH_TABLE = 1146
_ERR_SYNTAX = 1064


@dataclass(slots=True)
class Features:
    """What the server cannot do, learned from a failed statement.

    Held by the screen for one connection set and passed to every load, so a
    server that lacks a feature is asked once (``R`` does not ask again).

    Attributes:
        legacy_details: The header statement needs the form without the MySQL 8.0 columns.
        no_window_functions: The largest tables statement is not supported.
    """

    legacy_details: bool = False
    no_window_functions: bool = False


@dataclass(slots=True)
class EngineUsage:
    """One storage engine in a schema.

    Attributes:
        engine: Engine name (``InnoDB``).
        tables: Number of base tables.
        total_size: Data plus index size in bytes.
    """

    engine: str = ""
    tables: int = 0
    total_size: int = 0


@dataclass(slots=True)
class LargeTable:
    """A table named on the schema page: one of the largest, or one behind a finding.

    Attributes:
        name: Table name.
        engine: Storage engine.
        rows: Approximate row count.
        data_size: Data size in bytes.
        index_size: Index size in bytes.
        data_free: Free space in bytes.
        collation: The table's collation.
    """

    name: str = ""
    engine: str = ""
    rows: int = 0
    data_size: int = 0
    index_size: int = 0
    data_free: int = 0
    collation: str = ""

    @property
    def total_size(self) -> int:
        """Data plus index size in bytes."""
        return self.data_size + self.index_size

    @property
    def free_pct(self) -> float:
        """Free space as a percentage of the table file (data plus index plus free)."""
        whole = self.total_size + self.data_free
        return self.data_free / whole * 100 if whole > 0 else 0.0


@dataclass(slots=True)
class AutoIncUsage:
    """An auto increment column that used much of its range.

    Attributes:
        table: Table name.
        column: Column name.
        column_type: Column type (``int unsigned``).
        next_value: The value the next insert gets.
        max_value: The largest value the type holds.
    """

    table: str = ""
    column: str = ""
    column_type: str = ""
    next_value: int = 0
    max_value: int = 1

    @property
    def usage(self) -> float:
        """Used part of the range, 0 to 1 (can pass 1 on a column that is full)."""
        return self.next_value / self.max_value if self.max_value else 0.0

    @property
    def level(self) -> str:
        """``critical`` from 95 %, ``warning`` from 80 %, else an empty string."""
        if self.usage >= AUTOINC_CRITICAL:
            return "critical"
        if self.usage >= AUTOINC_WARNING:
            return "warning"
        return ""


@dataclass(slots=True)
class SchemaGrant:
    """One privilege row at the GLOBAL or the SCHEMA level.

    Attributes:
        user: MySQL user name.
        host: Host pattern.
        level: ``GLOBAL`` or ``SCHEMA``.
        pattern: The ``db`` value of a SCHEMA or object row (a SCHEMA row can be a
            pattern), else an empty string.
        object: The table or routine name of an object row, else an empty string.
        privileges: Comma-separated privilege list (a COLUMN row names its columns).
    """

    user: str = ""
    host: str = ""
    level: str = ""
    pattern: str = ""
    object: str = ""
    privileges: str = ""


@dataclass(slots=True)
class SchemaDetails:
    """Everything the schema page shows for one schema.

    Attributes:
        name: Schema name.
        character_set: Default character set.
        collation: Default collation.
        encryption: Default encryption (``YES``/``NO``), or None when the server has no such column.
        read_only: True for a read-only schema, False when not, None when not known.
        tables: Number of base tables.
        views: Number of views.
        procedures: Number of stored procedures.
        functions: Number of stored functions.
        events: Number of events.
        triggers: Number of triggers.
        partitioned: Number of partitioned tables.
        rows: Approximate rows over all base tables.
        data_size: Data size in bytes.
        index_size: Index size in bytes.
        data_free: Free space in bytes.
        collation_differs: Tables whose collation differs from the schema default.
        fragmented: Tables with over 100 MB free and over 30 % of their size free.
        no_primary_key: Base tables with no PRIMARY KEY constraint (system schemas not counted).
        oldest_create: Oldest table creation time.
        newest_create: Newest table creation time.
        latest_update: Latest table update time.
        engines: Storage engines, largest first.
        largest: The largest tables, or None when the server cannot list them.
        other_collation: Tables whose collation differs from the schema default, biggest
            first (at most ``FINDINGS_LISTED``), or None when the server cannot list them.
        fragmented_tables: Fragmented tables, most free space first (at most
            ``FINDINGS_LISTED``), or None when the server cannot list them.
        without_pk: Tables with no primary key, biggest first (at most
            ``FINDINGS_LISTED``), or None when the server cannot list them.
        autoinc: Auto increment columns at 80 % or more, highest first.
    """

    name: str = ""
    character_set: str = ""
    collation: str = ""
    encryption: str | None = None
    read_only: bool | None = None
    tables: int = 0
    views: int = 0
    procedures: int = 0
    functions: int = 0
    events: int = 0
    triggers: int = 0
    partitioned: int = 0
    rows: int = 0
    data_size: int = 0
    index_size: int = 0
    data_free: int = 0
    collation_differs: int = 0
    fragmented: int = 0
    no_primary_key: int = 0
    oldest_create: datetime | None = None
    newest_create: datetime | None = None
    latest_update: datetime | None = None
    engines: list[EngineUsage] = field(default_factory=list)
    largest: list[LargeTable] | None = None
    other_collation: list[LargeTable] | None = None
    fragmented_tables: list[LargeTable] | None = None
    without_pk: list[LargeTable] | None = None
    autoinc: list[AutoIncUsage] = field(default_factory=list)

    @property
    def total_size(self) -> int:
        """Data plus index size in bytes."""
        return self.data_size + self.index_size

    @property
    def free_of_file_pct(self) -> float:
        """Free space as a percentage of the table files (data plus index plus free)."""
        whole = self.total_size + self.data_free
        return self.data_free / whole * 100 if whole > 0 else 0.0

    @property
    def fragmentation_pct(self) -> float:
        """Free space as a percentage of data plus index (as the table General tab)."""
        total = self.total_size
        return self.data_free / total * 100 if total > 0 else 0.0


@dataclass(slots=True)
class SchemaDetailsCache:
    """The details of all schemas, read at one time.

    Attributes:
        schemas: Details by schema name.
        read_at: When the read ended.
        grants: Global and schema grants as read (use :meth:`grants_for`).
        grants_error: Why the grants could not be read, or None.
        engines_error: Why the engines could not be read, or None.
        autoinc_error: Why the auto increment usage could not be read, or None.
        largest_error: Why the largest tables could not be read, or None (not set
            when the server simply has no window functions).
        lower_case_names: The server's ``lower_case_table_names`` (0, 1 or 2), for
            matching grant patterns.
    """

    schemas: dict[str, SchemaDetails] = field(default_factory=dict)
    read_at: datetime = field(default_factory=datetime.now)
    grants: list[SchemaGrant] = field(default_factory=list)
    grants_error: DbError | None = None
    engines_error: DbError | None = None
    autoinc_error: DbError | None = None
    largest_error: DbError | None = None
    lower_case_names: int = 0

    @property
    def server_size(self) -> int:
        """Data plus index size of all schemas, in bytes."""
        return sum(s.total_size for s in self.schemas.values())

    def grants_for(self, schema: str) -> list[SchemaGrant]:
        """The grants that apply to a schema: every GLOBAL row, then the matching SCHEMA rows.

        A SCHEMA row matches when its ``db`` value equals the schema name or is a grant
        pattern that matches it (see :func:`pattern_matches`). Each group is in the
        order it was read (by user and host).
        """
        glob = [g for g in self.grants if g.level == "GLOBAL"]
        own = [
            g
            for g in self.grants
            if g.level == "SCHEMA" and pattern_matches(g.pattern, schema, self.lower_case_names)
        ]
        return glob + own

    def object_grants_for(self, schema: str) -> list[SchemaGrant]:
        """The grants on single objects of the schema.

        Tables and views, columns, procedures and functions.
        The ``db`` value of these rows is exact (no pattern).
        """
        fold = self.lower_case_names in (1, 2)
        wanted = schema.lower() if fold else schema
        return [
            g
            for g in self.grants
            if g.level in OBJECT_LEVELS and (g.pattern.lower() if fold else g.pattern) == wanted
        ]


def pattern_matches(pattern: str, schema: str, lower_case_names: int = 0) -> bool:
    """True when a ``mysql.db`` ``db`` value covers the schema.

    ``\\_`` and ``\\%`` are the characters themselves; an unescaped ``%`` is any run of
    characters and an unescaped ``_`` is any one character. With
    ``lower_case_table_names`` 1 or 2 the comparison ignores case.

    Args:
        pattern: The ``db`` value of a grant.
        schema: Schema name.
        lower_case_names: The server's ``lower_case_table_names``.
    """
    if not pattern:
        return False
    if lower_case_names in (1, 2):
        pattern = pattern.lower()
        schema = schema.lower()
    if pattern == schema:
        return True
    if "%" not in pattern and "_" not in pattern and "\\" not in pattern:
        return False
    parts: list[str] = []
    i = 0
    while i < len(pattern):
        ch = pattern[i]
        if ch == "\\" and i + 1 < len(pattern):
            parts.append(re.escape(pattern[i + 1]))
            i += 2
            continue
        if ch == "%":
            parts.append(".*")
        elif ch == "_":
            parts.append(".")
        else:
            parts.append(re.escape(ch))
        i += 1
    return re.fullmatch("".join(parts), schema, flags=re.DOTALL) is not None


def _int(value: Any) -> int:
    """An integer from a driver value (``Decimal``, int, None)."""
    if value is None:
        return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _text(value: Any) -> str:
    """A string from a driver value (``bytes``, str, None)."""
    if value is None:
        return ""
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode("utf-8", errors="replace")
    return str(value)


def _when(value: Any) -> datetime | None:
    """A datetime from a driver value, or None."""
    return value if isinstance(value, datetime) else None


def _errno(exc: BaseException) -> int | None:
    """The MySQL errno of an exception, or None."""
    raw = getattr(exc, "errno", None)
    return raw if isinstance(raw, int) and raw > 0 else None


def _run(connection: Any, sql_file: str, source: str) -> list[Any]:
    """Run one statement and return its rows; the statement is logged either way."""
    sql = load_sql(sql_file)
    start = time.perf_counter()
    cursor = connection.cursor(buffered=True)
    try:
        cursor.execute(sql)
        return list(cursor.fetchall())
    finally:
        log_sql(sql, time.perf_counter() - start, source)
        cursor.close()


def _header(row: Any) -> SchemaDetails:
    """A schema from a row of ``schema_details.sql`` (read by position)."""
    options = _text(row[4]).upper()
    encryption = None if row[3] is None else _text(row[3])
    return SchemaDetails(
        name=_text(row[0]),
        character_set=_text(row[1]),
        collation=_text(row[2]),
        encryption=encryption,
        read_only=("READ ONLY=1" in options) if row[3] is not None else None,
        tables=_int(row[5]),
        views=_int(row[6]),
        partitioned=_int(row[7]),
        rows=_int(row[8]),
        data_size=_int(row[9]),
        index_size=_int(row[10]),
        data_free=_int(row[11]),
        collation_differs=_int(row[12]),
        fragmented=_int(row[13]),
        oldest_create=_when(row[14]),
        newest_create=_when(row[15]),
        latest_update=_when(row[16]),
        procedures=_int(row[17]),
        functions=_int(row[18]),
        events=_int(row[19]),
        triggers=_int(row[20]),
        no_primary_key=_int(row[21]),
    )


def _read_headers(connection: Any, features: Features) -> list[Any]:
    """Run the header statement, falling back to the legacy form once."""
    if not features.legacy_details:
        try:
            return _run(connection, "browser/schema_details.sql", "browser.schema_details")
        except Exception as exc:
            if _errno(exc) not in (_ERR_UNKNOWN_COLUMN, _ERR_NO_SUCH_TABLE):
                raise
            features.legacy_details = True
            _log.info("Schema details: server has no MySQL 8.0 columns, using the legacy form")
    return _run(connection, "browser/schema_details_legacy.sql", "browser.schema_details")


def load_schema_details(
    connection: Any,
    features: Features | None = None,
    *,
    checkpoint: Callable[[], None] | None = None,
    lower_case_names: int = 0,
) -> SchemaDetailsCache:
    """Read the details of all schemas (runs on a worker thread).

    Args:
        connection: The guarded connection.
        features: What the server lacks, kept between loads; updated here.
        checkpoint: Called between statements; raises to stop a replaced load.
        lower_case_names: The server's ``lower_case_table_names`` (for grant patterns).

    Returns:
        The cache. Only a failure of the header statement raises; the other statements
        record their error in the cache and the page shows it in their section.
    """
    features = features if features is not None else Features()
    stop = checkpoint if checkpoint is not None else (lambda: None)

    stop()
    schemas: dict[str, SchemaDetails] = {}
    for row in _read_headers(connection, features):
        entry = _header(row)
        schemas[entry.name] = entry
    cache = SchemaDetailsCache(schemas=schemas, lower_case_names=lower_case_names)

    stop()
    try:
        for row in _run(connection, "browser/schema_engines.sql", "browser.schema_engines"):
            found = schemas.get(_text(row[0]))
            if found is not None:
                found.engines.append(
                    EngineUsage(engine=_text(row[1]), tables=_int(row[2]), total_size=_int(row[3]))
                )
    except Exception as exc:
        cache.engines_error = classify(exc, "browser.schema_engines")

    stop()
    if not features.no_window_functions:
        for entry in schemas.values():
            entry.largest = []
            entry.other_collation = []
            entry.fragmented_tables = []
            entry.without_pk = []
        try:
            for row in _run(connection, "browser/schema_table_lists.sql", "browser.schema_tables"):
                found = schemas.get(_text(row[1]))
                if found is None:
                    continue
                table = LargeTable(
                    name=_text(row[2]),
                    engine=_text(row[3]),
                    rows=_int(row[4]),
                    data_size=_int(row[5]),
                    index_size=_int(row[6]),
                    data_free=_int(row[7]),
                    collation=_text(row[8]),
                )
                kind = _text(row[0])
                target = {
                    "large": found.largest,
                    "collation": found.other_collation,
                    "fragmented": found.fragmented_tables,
                    "nopk": found.without_pk,
                }.get(kind)
                if target is not None:
                    target.append(table)
        except Exception as exc:
            for entry in schemas.values():
                entry.largest = None
                entry.other_collation = None
                entry.fragmented_tables = None
                entry.without_pk = None
            if _errno(exc) == _ERR_SYNTAX:
                features.no_window_functions = True
            else:
                cache.largest_error = classify(exc, "browser.schema_tables")
                _log.warning("Schema details: table lists not read: %s", exc)

    stop()
    try:
        for row in _run(connection, "browser/schema_autoinc.sql", "browser.schema_autoinc"):
            found = schemas.get(_text(row[0]))
            max_value = _int(row[5])
            if found is not None and max_value > 0:
                found.autoinc.append(
                    AutoIncUsage(
                        table=_text(row[1]),
                        column=_text(row[2]),
                        column_type=_text(row[3]),
                        next_value=_int(row[4]),
                        max_value=max_value,
                    )
                )
    except Exception as exc:
        cache.autoinc_error = classify(exc, "browser.schema_autoinc")

    stop()
    try:
        for row in _run(connection, "browser/schema_grants.sql", "browser.schema_grants"):
            cache.grants.append(
                SchemaGrant(
                    user=_text(row[0]),
                    host=_text(row[1]),
                    level=_text(row[2]),
                    pattern=_text(row[3]),
                    object=_text(row[4]),
                    privileges=_text(row[5]),
                )
            )
    except Exception as exc:
        cache.grants_error = classify(exc, "browser.schema_grants")

    cache.read_at = datetime.now()
    return cache
