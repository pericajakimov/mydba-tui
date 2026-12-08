"""Tests for the shared SQL tokenizer, the Rich highlighter and the comment scanner."""

from mydba_tui.ui.mysql_highlight import highlight_mysql
from mydba_tui.utils.sql_tokens import (
    STYLES,
    Kind,
    SpanKind,
    scan_comments,
    significant_words,
    tokenize,
)


def _kinds(sql: str) -> list[tuple[str, str]]:
    """(text, kind) of every token that is not plain."""
    return [(sql[t.start : t.end], t.kind.value) for t in tokenize(sql) if t.kind != Kind.PLAIN]


PARTITION_DDL = (
    "CREATE TABLE t (id int) ENGINE=InnoDB "
    "/*!50100 PARTITION BY RANGE (id) (PARTITION p0 VALUES LESS THAN (10)) */"
)


class TestScanComments:
    def test_kinds(self) -> None:
        sql = "SELECT /*+ INDEX(t i) */ a /* note */ /*!80000 b */ -- x\n# y"
        kinds = [s.kind for s in scan_comments(sql)]
        assert kinds == [
            SpanKind.HINT,
            SpanKind.COMMENT,
            SpanKind.VERSION,
            SpanKind.LINE,
            SpanKind.LINE,
        ]

    def test_version_number_and_marker(self) -> None:
        sql = "x /*!80000 a */"
        span = scan_comments(sql)[0]
        assert span.version == "80000"
        assert sql[span.start : span.marker_end] == "/*!80000"
        assert sql[span.marker_end : span.content_end].strip() == "a"

    def test_version_without_number(self) -> None:
        span = scan_comments("/*! a */")[0]
        assert span.kind == SpanKind.VERSION
        assert span.version == ""

    def test_mariadb_marker(self) -> None:
        span = scan_comments("/*M!100100 a */")[0]
        assert span.kind == SpanKind.VERSION
        assert span.version == "100100"

    def test_unterminated_block_is_open(self) -> None:
        span = scan_comments("select /*+ INDEX(t")[0]
        assert span.kind == SpanKind.HINT
        assert not span.closed

    def test_comment_markers_inside_strings_and_names_are_not_comments(self) -> None:
        assert scan_comments("select '/* x */', \"/*+ y */\", `/*! z */`") == []

    def test_double_dash_needs_whitespace(self) -> None:
        assert scan_comments("select 1--1") == []
        assert len(scan_comments("select 1 -- one")) == 1
        assert len(scan_comments("select 1 --\nfrom t")) == 1

    def test_comment_nested_in_version_comment_is_part_of_it(self) -> None:
        spans = scan_comments("/*!50100 a /* n */ b */")
        assert len(spans) == 1  # MySQL does not nest: the first */ ends the block


class TestTokenize:
    def test_tokens_cover_the_text(self) -> None:
        sql = PARTITION_DDL + ";\nselect /*+ X(1) */ 1 -- c\n# h\n/* n */ '/*' /*! open"
        tokens = tokenize(sql)
        assert "".join(sql[t.start : t.end] for t in tokens) == sql
        for before, after in zip(tokens, tokens[1:], strict=False):
            assert before.end == after.start

    def test_old_kinds_are_unchanged(self) -> None:
        got = _kinds("SELECT `a`, 'x', 1, @v, @@g, NULL, COUNT(*) FROM t")
        assert ("SELECT", "keyword") in got
        assert ("`a`", "identifier") in got
        assert ("'x'", "string") in got
        assert ("1", "number") in got
        assert ("@v", "uservar") in got
        assert ("@@g", "sysvar") in got
        assert ("NULL", "constant") in got
        assert ("COUNT", "function") in got

    def test_plain_comment_is_a_comment(self) -> None:
        assert _kinds("/* note */") == [("/* note */", "comment")]
        assert _kinds("-- note") == [("-- note", "comment")]
        assert _kinds("# note") == [("# note", "comment")]

    def test_double_dash_without_space_is_not_a_comment(self) -> None:
        kinds = [k for _, k in _kinds("select 1--1")]
        assert "comment" not in kinds

    def test_version_comment_markers_and_content(self) -> None:
        got = _kinds("/*!50100 PARTITION BY RANGE (id) */")
        assert got[0] == ("/*!50100", "version_mark")
        assert got[-1] == ("*/", "version_mark")
        assert ("PARTITION", "keyword") in got
        assert all(kind != "comment" for _, kind in got)

    def test_version_comment_content_is_code_not_comment(self) -> None:
        kinds = {k for _, k in _kinds(PARTITION_DDL)}
        assert "version_mark" in kinds
        assert "comment" not in kinds

    def test_comment_inside_version_comment_stays_a_comment(self) -> None:
        got = _kinds("/*!50100 a -- note\n b */")
        assert ("-- note", "comment") in got

    def test_hint_marker_and_names(self) -> None:
        got = _kinds("select /*+ INDEX(t idx) MAX_EXECUTION_TIME(1000) */ a from t")
        assert ("/*+ ", "hint_mark") in got
        assert ("INDEX", "hint_name") in got
        assert ("MAX_EXECUTION_TIME", "hint_name") in got
        # arguments and the closing marker are hint marks, not names
        names = [text for text, kind in got if kind == "hint_name"]
        assert names == ["INDEX", "MAX_EXECUTION_TIME"]
        marks = [text for text, kind in got if kind == "hint_mark"]
        assert marks[-1].endswith("*/")

    def test_mariadb_version_comment(self) -> None:
        assert _kinds("/*M!100100 a */")[0] == ("/*M!100100", "version_mark")

    def test_every_kind_has_a_style_except_plain(self) -> None:
        assert set(STYLES) == set(Kind) - {Kind.PLAIN}


class TestHighlightMysql:
    def test_text_is_unchanged(self) -> None:
        sql = PARTITION_DDL + ";\nselect /*+ X(1) */ 1 -- c\n"
        assert highlight_mysql(sql).plain == sql

    def test_styles_differ_for_version_comment_hint_and_comment(self) -> None:
        text = highlight_mysql("/*!80000 a */ /*+ X */ /* c */")
        styles = {str(span.style) for span in text.spans}
        assert str(STYLES[Kind.VERSION_MARK]) in styles
        assert str(STYLES[Kind.HINT_MARK]) in styles
        assert str(STYLES[Kind.COMMENT]) in styles
        assert STYLES[Kind.VERSION_MARK] != STYLES[Kind.COMMENT]
        assert STYLES[Kind.HINT_MARK] != STYLES[Kind.COMMENT]
        assert STYLES[Kind.VERSION_MARK] != STYLES[Kind.HINT_MARK]


def test_significant_words_skip_whitespace_and_comments() -> None:
    sql = "select /* c */ a, b -- x\nfrom t"
    assert [sql[a:b] for a, b in significant_words(sql)] == [
        "select",
        "a",
        ",",
        "b",
        "from",
        "t",
    ]
