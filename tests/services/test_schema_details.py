"""Tests for the schema details service."""

from datetime import datetime
from decimal import Decimal
from typing import Any

import pytest

from mydba_tui.services.schema_details import (
    AutoIncUsage,
    Features,
    SchemaDetails,
    SchemaDetailsCache,
    SchemaGrant,
    load_schema_details,
    pattern_matches,
)
from mydba_tui.services.sql_loader import load_sql

_FILES = [
    "browser/schema_details.sql",
    "browser/schema_details_legacy.sql",
    "browser/schema_engines.sql",
    "browser/schema_table_lists.sql",
    "browser/schema_autoinc.sql",
    "browser/schema_grants.sql",
]


class _Err(Exception):
    """A driver error with an errno."""

    def __init__(self, errno: int, msg: str = "boom") -> None:
        super().__init__(msg)
        self.errno = errno


def _header(name: str, **over: Any) -> tuple[Any, ...]:
    row: dict[str, Any] = {
        "charset": "utf8mb4",
        "collation": "utf8mb4_0900_ai_ci",
        "encryption": "NO",
        "options": "",
        "tables": Decimal(2),
        "views": Decimal(1),
        "partitioned": Decimal(0),
        "rows": Decimal(100),
        "data": Decimal(1000),
        "index": Decimal(500),
        "free": Decimal(0),
        "differs": Decimal(1),
        "fragmented": Decimal(0),
        "oldest": datetime(2026, 1, 1),
        "newest": datetime(2026, 2, 1),
        "update": None,
        "procs": Decimal(0),
        "funcs": Decimal(0),
        "events": 0,
        "triggers": 3,
        "nopk": Decimal(1),
    }
    row.update(over)
    return (name, *row.values())


class _Cursor:
    def __init__(self, conn: "_Conn") -> None:
        self._conn = conn
        self._rows: list[Any] = []

    def execute(self, sql: str) -> None:
        self._conn.sent.append(sql)
        for marker, result in self._conn.script:
            if marker in sql:
                if isinstance(result, Exception):
                    raise result
                self._rows = list(result)
                return
        self._rows = []

    def fetchall(self) -> list[Any]:
        return self._rows

    def close(self) -> None:
        pass


class _Conn:
    """A fake connection: the first script entry whose marker is in the SQL answers."""

    def __init__(self, script: list[tuple[str, Any]]) -> None:
        self.script = script
        self.sent: list[str] = []

    def cursor(self, buffered: bool = False) -> _Cursor:
        return _Cursor(self)


# Markers that tell the statements apart.
_HEADER = "schemata_extensions"
_LEGACY = "NULL AS default_encryption"
_ENGINES = "GROUP BY\n    table_schema,\n    engine"
_TOP = "ROW_NUMBER()"
_AUTOINC = "auto_increment"
_GRANTS = "mysql.user"


def _script(**over: Any) -> list[tuple[str, Any]]:
    base: dict[str, Any] = {
        _LEGACY: [],
        _HEADER: [_header("shop"), _header("empty", tables=0, data=0, index=0, rows=0)],
        _ENGINES: [("shop", "InnoDB", Decimal(2), Decimal(1500))],
        _TOP: [
            ("large", "shop", "orders", "InnoDB", 90, Decimal(800), Decimal(400), 0, "c1", 1),
            ("collation", "shop", "legacy", "InnoDB", 5, Decimal(80), Decimal(20), 0, "latin1", 1),
            ("fragmented", "shop", "logs", "InnoDB", 5, Decimal(9), Decimal(1), 5, "c1", 1),
            ("nopk", "shop", "scratch", "InnoDB", 7, Decimal(40), Decimal(0), 0, "c1", 1),
            ("large", "gone", "x", "InnoDB", 1, 1, 1, 0, "c1", 1),
        ],
        _GRANTS: [
            ("root", "localhost", "GLOBAL", None, None, "SELECT,INSERT"),
            ("app", "%", "SCHEMA", "shop", None, "SELECT"),
            ("rpt", "%", "TABLE", "shop", "orders", "Select"),
            ("rpt", "%", "COLUMN", "shop", "orders", "Select (id, total)"),
        ],
        _AUTOINC: [
            ("shop", "orders", "id", "int unsigned", Decimal(3900000000), Decimal(4294967295))
        ],
    }
    base.update(over)
    return list(base.items())


@pytest.mark.parametrize("path", _FILES)
def test_sql_files_load_without_placeholders(path: str) -> None:
    """Every statement loads, is tagged, and has no placeholder left."""
    sql = load_sql(path)
    assert sql.startswith("/* mydba */")
    assert "{" not in sql
    assert "SELECT" in sql


def test_reader_reads_all_schemas_with_five_statements() -> None:
    """One result carries several schemas; the normal read sends five statements."""
    conn = _Conn(_script())
    cache = load_schema_details(conn)
    assert len(conn.sent) == 5
    assert list(cache.schemas) == ["shop", "empty"]
    shop = cache.schemas["shop"]
    assert (shop.tables, shop.views, shop.triggers) == (2, 1, 3)
    assert shop.total_size == 1500
    assert shop.encryption == "NO"
    assert shop.read_only is False
    assert shop.engines[0].engine == "InnoDB"
    assert shop.largest is not None and shop.largest[0].name == "orders"
    assert shop.largest[0].total_size == 1200
    assert [t.name for t in shop.other_collation or []] == ["legacy"]
    assert shop.other_collation[0].collation == "latin1"  # type: ignore[index]
    fragmented = (shop.fragmented_tables or [])[0]
    assert (fragmented.name, fragmented.data_free) == ("logs", 5)
    assert fragmented.free_pct == pytest.approx(5 / 15 * 100)
    assert shop.no_primary_key == 1
    assert [t.name for t in shop.without_pk or []] == ["scratch"]
    assert shop.autoinc[0].usage == pytest.approx(0.908, abs=0.001)
    assert shop.autoinc[0].level == "warning"
    assert cache.server_size == 1500


def test_empty_schema_has_no_tables_and_no_extra_rows() -> None:
    """A schema with no tables has zero sizes and empty lists."""
    cache = load_schema_details(_Conn(_script()))
    empty = cache.schemas["empty"]
    assert empty.tables == 0
    assert empty.total_size == 0
    assert empty.engines == []
    assert empty.largest == []
    assert empty.other_collation == []
    assert empty.fragmented_tables == []
    assert empty.without_pk == []
    assert empty.fragmentation_pct == 0.0


def test_read_only_flag_from_options() -> None:
    """``READ ONLY=1`` in the extension options marks a read-only schema."""
    script = _script(**{_HEADER: [_header("ro", options="READ ONLY=1")]})
    cache = load_schema_details(_Conn(script))
    assert cache.schemas["ro"].read_only is True


def test_missing_80_columns_falls_back_and_is_remembered() -> None:
    """errno 1054 or 1146 runs the legacy statement once and remembers it."""
    legacy = _header("old", encryption=None, options=None)
    script = [
        (_LEGACY, [legacy]),
        (_HEADER, _Err(1054, "Unknown column")),
        *[item for item in _script() if item[0] not in (_LEGACY, _HEADER)],
    ]
    features = Features()
    conn = _Conn(script)
    cache = load_schema_details(conn, features)
    assert features.legacy_details is True
    assert len(conn.sent) == 6  # the failed one, the legacy one, four more
    old = cache.schemas["old"]
    assert old.encryption is None
    assert old.read_only is None
    # a second load does not send the failing statement again
    conn2 = _Conn(script)
    load_schema_details(conn2, features)
    assert len(conn2.sent) == 5


def test_header_failure_raises() -> None:
    """Another error of the header statement fails the load."""
    script = [(_HEADER, _Err(1142, "denied")), (_LEGACY, [])]
    with pytest.raises(_Err):
        load_schema_details(_Conn(script))


def test_no_window_functions_leaves_largest_out() -> None:
    """errno 1064 on the largest tables statement sets the flag, no error section."""
    features = Features()
    cache = load_schema_details(_Conn(_script(**{_TOP: _Err(1064, "syntax")})), features)
    assert features.no_window_functions is True
    assert cache.largest_error is None
    assert cache.schemas["shop"].largest is None
    assert cache.schemas["shop"].other_collation is None
    assert cache.schemas["shop"].fragmented_tables is None
    assert cache.schemas["shop"].without_pk is None
    # the next load does not send it
    conn = _Conn(_script())
    load_schema_details(conn, features)
    assert len(conn.sent) == 4


def test_other_error_in_largest_tables_is_recorded() -> None:
    """Another error keeps the section out and records why."""
    cache = load_schema_details(_Conn(_script(**{_TOP: _Err(1205, "lock wait")})))
    assert cache.largest_error is not None
    assert cache.schemas["shop"].largest is None


def test_soft_failures_are_kept_per_section() -> None:
    """Engines, auto increment and grants fail alone; the rest is read."""
    script = _script(
        **{
            _ENGINES: _Err(1205),
            _AUTOINC: _Err(1142),
            _GRANTS: _Err(1142, "no select on mysql.user"),
        }
    )
    cache = load_schema_details(_Conn(script))
    assert cache.engines_error is not None
    assert cache.autoinc_error is not None
    assert cache.grants_error is not None
    assert cache.grants == []
    assert cache.schemas["shop"].tables == 2


def test_checkpoint_stops_the_load() -> None:
    """A checkpoint that raises stops the read before the next statement."""

    class Stop(Exception):
        pass

    calls: list[int] = []

    def checkpoint() -> None:
        calls.append(1)
        if len(calls) == 3:
            raise Stop

    conn = _Conn(_script())
    with pytest.raises(Stop):
        load_schema_details(conn, checkpoint=checkpoint)
    assert len(conn.sent) == 2


def test_autoinc_rows_of_unknown_schema_are_ignored() -> None:
    """Rows for a schema that is not in the header are dropped."""
    script = _script(**{_AUTOINC: [("gone", "t", "id", "int", 9, 10)]})
    cache = load_schema_details(_Conn(script))
    assert all(not s.autoinc for s in cache.schemas.values())


@pytest.mark.parametrize(
    ("next_value", "max_value", "level"),
    [
        (79, 100, ""),
        (80, 100, "warning"),
        (94, 100, "warning"),
        (95, 100, "critical"),
        (100, 100, "critical"),
        (127, 127, "critical"),
    ],
)
def test_autoinc_levels(next_value: int, max_value: int, level: str) -> None:
    """The marks start at 80 and 95 percent."""
    assert AutoIncUsage(next_value=next_value, max_value=max_value).level == level


def test_autoinc_usage_with_unsigned_bigint_limit() -> None:
    """The unsigned bigint limit does not overflow."""
    usage = AutoIncUsage(next_value=2**63, max_value=2**64 - 1)
    assert usage.usage == pytest.approx(0.5)


def test_fragmentation_pct() -> None:
    """Fragmentation is free space over data plus index."""
    entry = SchemaDetails(data_size=800, index_size=200, data_free=100)
    assert entry.fragmentation_pct == pytest.approx(10.0)


# --- grant patterns ---------------------------------------------------------


@pytest.mark.parametrize(
    ("pattern", "schema", "lower", "expected"),
    [
        ("shop", "shop", 0, True),
        ("shop", "shop2", 0, False),
        ("shop", "Shop", 0, False),
        ("shop", "Shop", 1, True),
        ("%", "anything", 0, True),
        ("app%", "app_one", 0, True),
        ("app%", "other", 0, False),
        ("app_one", "appXone", 0, True),
        ("app\\_one", "appXone", 0, False),
        ("app\\_one", "app_one", 0, True),
        ("app\\%", "app%", 0, True),
        ("app\\%", "appx", 0, False),
        ("", "shop", 0, False),
        ("a.b", "aXb", 0, False),
    ],
)
def test_pattern_matches(pattern: str, schema: str, lower: int, expected: bool) -> None:
    """MySQL grant patterns: % and _ are wildcards, a backslash makes them literal."""
    assert pattern_matches(pattern, schema, lower) is expected


def test_object_grants_for_lists_table_and_column_grants_of_the_schema() -> None:
    """TABLE and COLUMN rows belong to the schema named in their db value."""
    cache = SchemaDetailsCache(
        grants=[
            SchemaGrant("root", "localhost", "GLOBAL", "", "", "ALL"),
            SchemaGrant("rpt", "%", "TABLE", "shop", "orders", "Select"),
            SchemaGrant("rpt", "%", "COLUMN", "shop", "orders", "Select (id)"),
            SchemaGrant("rpt", "%", "TABLE", "other", "t", "Select"),
            SchemaGrant("run", "%", "PROCEDURE", "shop", "p", "Execute"),
            SchemaGrant("run", "%", "FUNCTION", "shop", "f", "Execute"),
        ]
    )
    rows = cache.object_grants_for("shop")
    assert [(g.level, g.object) for g in rows] == [
        ("TABLE", "orders"),
        ("COLUMN", "orders"),
        ("PROCEDURE", "p"),
        ("FUNCTION", "f"),
    ]
    assert cache.object_grants_for("SHOP") == []
    cache.lower_case_names = 1
    assert len(cache.object_grants_for("SHOP")) == 4
    # object rows are not part of the schema level list
    assert [g.level for g in cache.grants_for("shop")] == ["GLOBAL"]


def test_grants_for_lists_global_once_then_matching_schema_rows() -> None:
    """GLOBAL rows come first and once; only matching SCHEMA rows follow."""
    cache = SchemaDetailsCache(
        grants=[
            SchemaGrant("app", "%", "SCHEMA", "shop", "", "SELECT"),
            SchemaGrant("root", "localhost", "GLOBAL", "", "", "ALL"),
            SchemaGrant("rep", "%", "SCHEMA", "sh%", "", "SELECT"),
            SchemaGrant("other", "%", "SCHEMA", "reporting", "", "SELECT"),
        ]
    )
    rows = cache.grants_for("shop")
    assert [(g.user, g.level) for g in rows] == [
        ("root", "GLOBAL"),
        ("app", "SCHEMA"),
        ("rep", "SCHEMA"),
    ]
