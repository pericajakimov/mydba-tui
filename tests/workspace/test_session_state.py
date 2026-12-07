"""Tests for the Workspace's current-database classifier."""

import pytest

from mydba_tui.workspace.session_state import UNCHANGED, UNKNOWN, database_effect, set_to


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT 1",
        "select * from t",
        "  -- a comment\nSELECT 1",
        "/* note */ SELECT 1",
        "# note\nSHOW TABLES",
        "(SELECT 1) UNION (SELECT 2)",
        "WITH x AS (SELECT 1) SELECT * FROM x",
        "INSERT INTO t VALUES (1)",
        "UPDATE t SET a = 1",
        "DELETE FROM t",
        "REPLACE INTO t VALUES (1)",
        "SHOW GLOBAL STATUS",
        "EXPLAIN SELECT 1",
        "DESCRIBE t",
        "DESC t",
        "SET @a = 1",
        "CALL p()",
        "CREATE TABLE t (a INT)",
        "CREATE DATABASE other",
        "ALTER TABLE t ADD c INT",
        "DROP TABLE t",
        "DROP VIEW v",
        "TRUNCATE t",
        "GRANT SELECT ON *.* TO u",
        "BEGIN",
        "COMMIT",
        "START TRANSACTION",
        "LOCK TABLES t READ",
        "KILL 7",
    ],
)
def test_unchanged(statement: str) -> None:
    assert database_effect(statement) == UNCHANGED


@pytest.mark.parametrize(
    "statement",
    [
        "DROP DATABASE shop",
        "drop schema shop",
        "RENAME TABLE a TO b",
        "/*!50000 USE shop */",
        "",
        "   ",
        "FOOBAR",
        "USE",
        "USE a b",
    ],
)
def test_unknown(statement: str) -> None:
    assert database_effect(statement) == UNKNOWN


@pytest.mark.parametrize(
    ("statement", "name"),
    [
        ("USE shop", "shop"),
        ("use Shop;", "Shop"),
        ("USE `my db`", "my db"),
        ("USE `a``b`", "a`b"),
        ("-- go\nUSE shop", "shop"),
    ],
)
def test_use(statement: str, name: str) -> None:
    assert database_effect(statement) == set_to(name)


def test_lower_case_table_names() -> None:
    assert database_effect("USE Shop", lower_case_names=1) == set_to("shop")
    assert database_effect("USE Shop", lower_case_names=0) == set_to("Shop")
    assert database_effect("USE Shop", lower_case_names=2) == UNKNOWN
