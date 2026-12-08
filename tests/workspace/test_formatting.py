"""Tests for the SQL formatter: version comments, hints and partition clauses."""

import re

import pytest

from mydba_tui.utils.sql_tokens import SpanKind, scan_comments
from mydba_tui.workspace.formatting import format_sql_text


def _blocks(sql: str) -> list[tuple[str, str, str]]:
    """(kind, marker, content without whitespace and case) of every version comment and hint."""
    found = []
    for span in scan_comments(sql):
        if span.kind not in (SpanKind.VERSION, SpanKind.HINT):
            continue
        marker = sql[span.start : span.marker_end]
        content = re.sub(r"\s+", "", sql[span.marker_end : span.content_end]).upper()
        found.append((span.kind.value, marker, content))
    return found


PARTITION_SHOW_CREATE = (
    "CREATE TABLE `t` (`id` int NOT NULL, PRIMARY KEY (`id`)) ENGINE=InnoDB\n"
    "/*!50100 PARTITION BY RANGE (`id`)\n"
    "(PARTITION p0 VALUES LESS THAN (10) ENGINE = InnoDB,\n"
    " PARTITION p1 VALUES LESS THAN MAXVALUE ENGINE = InnoDB) */"
)


def test_plain_sql_formats_as_before() -> None:
    result = format_sql_text("select a,b from t where x=1")
    assert result.text == "SELECT\n  a,\n  b\nFROM t\nWHERE\n  x = 1;"
    assert result.left_as_written == 0


def test_hint_is_kept_after_its_keyword() -> None:
    result = format_sql_text("select /*+ INDEX(t i) MAX_EXECUTION_TIME(1000) */ a from t")
    assert result.text.startswith("SELECT /*+ INDEX(t i) MAX_EXECUTION_TIME(1000) */")


def test_trailing_partition_clause_is_kept_and_laid_out() -> None:
    result = format_sql_text(PARTITION_SHOW_CREATE).text
    assert "/*!50100 PARTITION BY RANGE (`id`)" in result
    assert "(PARTITION p0 VALUES LESS THAN (10) ENGINE = InnoDB," in result
    assert "\n PARTITION p1 VALUES LESS THAN MAXVALUE ENGINE = InnoDB) */;" in result
    assert _blocks(result) == _blocks(PARTITION_SHOW_CREATE)


def test_partition_keywords_follow_keyword_case() -> None:
    sql = "create table t (id int) /*!50100 partition by hash (id) partitions 4 */"
    assert "/*!50100 PARTITION BY HASH (id) PARTITIONS 4 */" in format_sql_text(sql).text


def test_subpartitions_nest() -> None:
    sql = (
        "CREATE TABLE t (id int) /*!50100 PARTITION BY RANGE (id) SUBPARTITION BY HASH (id) "
        "SUBPARTITIONS 2 (PARTITION p0 VALUES LESS THAN (10) "
        "(SUBPARTITION s0 ENGINE=InnoDB, SUBPARTITION s1 ENGINE=InnoDB), "
        "PARTITION p1 VALUES LESS THAN MAXVALUE (SUBPARTITION s2, SUBPARTITION s3)) */"
    )
    result = format_sql_text(sql).text
    assert "(PARTITION p0 VALUES LESS THAN (10)\n (SUBPARTITION s0 ENGINE=InnoDB," in result
    assert "\n  SUBPARTITION s1 ENGINE=InnoDB)," in result
    assert "\n PARTITION p1 VALUES LESS THAN MAXVALUE\n (SUBPARTITION s2," in result


def test_partition_commas_in_strings_do_not_split() -> None:
    sql = (
        "CREATE TABLE t (id int) /*!50100 PARTITION BY LIST (id) "
        "(PARTITION p0 VALUES IN (1,2) COMMENT = 'a, b', PARTITION p1 VALUES IN (3)) */"
    )
    result = format_sql_text(sql).text
    assert "COMMENT = 'a, b'," in result
    assert "\n PARTITION p1 VALUES IN (3)) */" in result


def test_statement_that_is_only_a_version_comment_is_formatted_inside() -> None:
    result = format_sql_text("/*!40101 SET @OLD=@@SQL_MODE */").text
    assert result == "/*!40101 SET @OLD = @@SQL_MODE */;"


def test_version_comment_is_not_turned_into_a_plain_comment() -> None:
    result = format_sql_text("/*!40101 SET @x=1 */; select 1").text
    assert "/* !40101" not in result
    assert "/*!40101 SET @x = 1 */" in result


@pytest.mark.parametrize(
    "sql",
    [
        "select /*!40001 SQL_NO_CACHE */ a, b from t where x=1",
        "insert /*!40000 IGNORE */ into t (a) values (1)",
        "select a, /*!80000 b, */ c from t",
        "CREATE /*!50013 DEFINER=`u`@`h` SQL SECURITY DEFINER */ VIEW v AS select a from t",
        "select /*+ INDEX(t i) */ /*!40001 SQL_NO_CACHE */ a from t",
        "select /*M!100100 a, */ b from t",
    ],
)
def test_version_comment_inside_a_statement_stays_around_the_same_tokens(sql: str) -> None:
    result = format_sql_text(sql)
    assert result.left_as_written == 0
    assert len(_blocks(result.text)) == len(_blocks(sql))
    # same markers and version numbers
    assert [(k, m) for k, m, _ in _blocks(result.text)] == [(k, m) for k, m, _ in _blocks(sql)]
    # nothing turned into a plain comment
    assert "/* !" not in result.text and "/* M!" not in result.text


def test_version_comment_in_the_middle_is_formatted_like_the_rest() -> None:
    result = format_sql_text("select /*!40001 SQL_NO_CACHE */ a, b from t where x=1").text
    assert result == "SELECT\n  /*!40001 SQL_NO_CACHE */\n  a,\n  b\nFROM t\nWHERE\n  x = 1;"


def test_block_covers_the_same_tokens_after_formatting() -> None:
    result = format_sql_text("select a, /*!80000 b, */ c from t").text
    assert "/*!80000 b, */" in result


def test_unreadable_statement_is_left_as_written_and_the_rest_formatted() -> None:
    result = format_sql_text("select 1; this is not sql (((; select 2")
    assert result.left_as_written == 1
    assert result.first_reason
    assert "this is not sql (((" in result.text
    assert "SELECT\n  1" in result.text
    assert "SELECT\n  2" in result.text


def test_semicolon_inside_a_version_comment_does_not_split() -> None:
    result = format_sql_text("select 1 /*!50100 ; */")
    assert result.left_as_written == 0 or "/*!50100 ; */" in result.text


def test_semicolon_in_a_string_does_not_split() -> None:
    assert "'a;b'" in format_sql_text("select 'a;b' from t").text


def test_empty_input() -> None:
    assert format_sql_text("  ").text == ""


def test_safety_blocks_are_never_dropped() -> None:
    samples = [
        PARTITION_SHOW_CREATE,
        "/*!40101 SET @x=1 */; /*!40101 SET @y=2 */",
        "select /*+ A(1) */ /*!40001 B */ c from t",
        "create table t (a int) /*!50100 PARTITION BY HASH (a) PARTITIONS 2 */"
        " /*!80000 COMMENT='x' */",
    ]
    for sql in samples:
        result = format_sql_text(sql)
        assert sorted(_blocks(result.text)) == sorted(_blocks(sql)), sql
