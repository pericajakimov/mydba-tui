"""Copy text builders: comments, closed statements, documents, markup."""

from __future__ import annotations

from mydba_tui.renderers.copy_text import (
    CopyDoc,
    Part,
    comment_lines,
    info_document,
    key_value_lines,
    markup_to_plain,
    sql_document,
    terminate,
)


def test_comment_lines_prefix_every_line_and_keep_blank_lines_as_dashes() -> None:
    assert comment_lines("a\n\nb") == "-- a\n--\n-- b"


def test_comment_lines_cannot_be_left_by_a_value_with_a_newline() -> None:
    text = comment_lines("Info: x\nDROP TABLE t;")
    assert all(line.startswith("--") for line in text.split("\n"))


def test_terminate_adds_a_semicolon() -> None:
    assert terminate("SELECT 1") == "SELECT 1;"


def test_terminate_leaves_a_closed_statement_alone() -> None:
    assert terminate("SELECT 1;") == "SELECT 1;"
    assert terminate("SELECT 1; -- done") == "SELECT 1; -- done"


def test_terminate_puts_the_semicolon_on_a_new_line_after_a_line_comment() -> None:
    assert terminate("SELECT 1 -- note") == "SELECT 1 -- note\n;"
    assert terminate("SELECT 1 # note") == "SELECT 1 # note\n;"


def test_terminate_after_a_version_comment_or_hint_is_inline() -> None:
    assert terminate("CREATE TABLE t (a int) /*!50100 PARTITION BY HASH (a) */") == (
        "CREATE TABLE t (a int) /*!50100 PARTITION BY HASH (a) */;"
    )
    assert terminate("SELECT /*+ NO_ICP(t) */ 1") == "SELECT /*+ NO_ICP(t) */ 1;"


def test_terminate_ignores_a_semicolon_inside_a_string_or_comment() -> None:
    assert terminate("SELECT ';'") == "SELECT ';';"
    assert terminate("SELECT 1 /* a; */") == "SELECT 1 /* a; */;"


def test_terminate_of_nothing_or_only_comments_adds_nothing() -> None:
    assert terminate("") == ""
    assert terminate("   \n") == ""
    assert terminate("-- just a note") == "-- just a note"


def test_terminate_keeps_line_breaks() -> None:
    assert terminate("SELECT a,\n       b\nFROM t") == "SELECT a,\n       b\nFROM t;"


def test_sql_document_has_a_comment_header_then_the_statement() -> None:
    text = sql_document(
        "Process List: session 7",
        [("Connection Id", "7"), ("User", "app")],
        [Part(sql="SELECT 1")],
    )
    assert text == ("-- Process List: session 7\n-- Connection Id: 7\n-- User: app\n\nSELECT 1;")


def test_sql_document_parts_have_headings_and_notes() -> None:
    text = sql_document(
        "Lock wait",
        [],
        [
            Part("Waiting: session 1", sql="UPDATE t SET a = 1"),
            Part("Blocking: session 2", note="None (idle in transaction)."),
        ],
    )
    assert text == (
        "-- Lock wait\n\n"
        "-- Waiting: session 1\nUPDATE t SET a = 1;\n\n"
        "-- Blocking: session 2\n-- None (idle in transaction)."
    )


def test_sql_document_minus_its_comment_lines_is_only_statements() -> None:
    """Paste and run: nothing but statements is left when the comments go."""
    text = sql_document(
        "Title\nsecond line",
        [("Info", "multi\nline value")],
        [Part("one", sql="SELECT 1"), Part("two", sql="SELECT 2 -- c"), Part("n", note="x")],
    )
    code = [ln for ln in text.split("\n") if ln.strip() and not ln.startswith("--")]
    assert code == ["SELECT 1;", "SELECT 2 -- c", ";"]


def test_info_document_is_a_title_a_blank_line_and_the_text() -> None:
    assert info_document("shop.orders: Columns", "a\nb\n") == "shop.orders: Columns\n\na\nb"
    assert info_document("only a title", "") == "only a title"


def test_markup_to_plain_strips_tags_and_resolves_escapes() -> None:
    assert markup_to_plain("[dim]Engine:[/dim] InnoDB \\[x] [bold green]PRI[/bold green]") == (
        "Engine: InnoDB [x] PRI"
    )


def test_key_value_lines() -> None:
    assert key_value_lines([("max_connections", "500"), ("a", "b")]) == (
        "max_connections = 500\na = b"
    )
    assert key_value_lines([("User", "app")], ": ") == "User: app"


def test_copy_doc_defaults_to_complete() -> None:
    assert CopyDoc("x", "info", "label").complete is True
