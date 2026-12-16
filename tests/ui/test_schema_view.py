"""The schema page: markup, copy text and the shared grants table."""

from datetime import datetime

from rich.text import Text

from mydba_tui.renderers.copy_text import markup_to_plain
from mydba_tui.services.errors import classify
from mydba_tui.services.schema_details import (
    AutoIncUsage,
    EngineUsage,
    LargeTable,
    SchemaDetails,
    SchemaDetailsCache,
    SchemaGrant,
)
from mydba_tui.ui.schema_view import (
    display_privileges,
    grants_table_markup,
    render_schema,
    schema_copy_text,
    split_privileges,
    state_text,
    wrap_privileges,
)

GB = 1024**3


def _entry(**over: object) -> SchemaDetails:
    base = SchemaDetails(
        name="shop",
        character_set="utf8mb4",
        collation="utf8mb4_0900_ai_ci",
        encryption="NO",
        read_only=False,
        tables=12,
        views=1,
        triggers=3,
        partitioned=1,
        rows=1_234_567,
        data_size=8 * GB,
        index_size=2 * GB,
        data_free=GB // 10,
        collation_differs=2,
        fragmented=1,
        no_primary_key=2,
        oldest_create=datetime(2026, 1, 2, 3, 4, 5),
        newest_create=datetime(2026, 5, 6, 7, 8, 9),
        engines=[EngineUsage("InnoDB", 11, 10 * GB), EngineUsage("MyISAM", 1, 1024)],
        largest=[LargeTable("orders", "InnoDB", 1_000_000, 7 * GB, GB)],
        other_collation=[
            LargeTable("legacy_log", "InnoDB", 10, GB, 0, collation="latin1_swedish_ci"),
            LargeTable("tags", "InnoDB", 10, 1024, 0, collation="utf8mb3_general_ci"),
        ],
        without_pk=[
            LargeTable("scratch", "InnoDB", 7, 40, 0),
            LargeTable("tmp_import", "MyISAM", 3, 10, 0),
        ],
        fragmented_tables=[LargeTable("events", "InnoDB", 99, GB, 0, data_free=GB)],
        autoinc=[
            AutoIncUsage("orders", "id", "int unsigned", 4_200_000_000, 4_294_967_295),
            AutoIncUsage("items", "id", "smallint", 27_000, 32_767),
        ],
    )
    for key, value in over.items():
        setattr(base, key, value)
    return base


def _cache(entry: SchemaDetails | None = None, **over: object) -> SchemaDetailsCache:
    entry = entry or _entry()
    cache = SchemaDetailsCache(
        schemas={entry.name: entry, "other": SchemaDetails(name="other", data_size=10 * GB)},
        read_at=datetime(2026, 12, 16, 14, 2, 11),
        grants=[
            SchemaGrant("root", "localhost", "GLOBAL", "", "", "SELECT,INSERT"),
            SchemaGrant("app", "%", "SCHEMA", "shop", "", "SELECT"),
            SchemaGrant("rep", "%", "SCHEMA", "sh%", "", "select"),
            SchemaGrant("rpt", "%", "TABLE", "shop", "orders", "Select"),
            SchemaGrant("rpt", "%", "COLUMN", "shop", "orders", "Select (id, total)"),
            SchemaGrant("rpt", "%", "TABLE", "other", "t", "Select"),
            SchemaGrant("run", "%", "PROCEDURE", "shop", "refresh_totals", "Execute"),
            SchemaGrant("run", "%", "FUNCTION", "shop", "calc_tax", "Execute,Alter Routine"),
        ],
    )
    for key, value in over.items():
        setattr(cache, key, value)
    return cache


def test_page_has_every_section_in_order() -> None:
    plain = markup_to_plain(render_schema(_entry(), _cache()))
    positions = [
        plain.index(section)
        for section in (
            "Schema\n",
            "Size",
            "Objects",
            "Storage engines",
            "Largest tables",
            "Facts to look at",
            "Grants",
        )
    ]
    assert positions == sorted(positions)
    assert "read 14:02:11" in plain
    assert "utf8mb4_0900_ai_ci" in plain
    assert "Default encryption: NO" in plain
    assert "Share of server:" in plain


def test_sizes_counts_and_marks() -> None:
    plain = markup_to_plain(render_schema(_entry(), _cache()))
    assert "10.0 GB" in plain  # total size
    assert "Rows (approx): 1,234,567" in plain
    assert "Partitioned tables: 1" in plain
    assert "97.8% critical" in plain  # 4.2e9 / 4.29e9
    assert "82.4% warning" in plain
    assert "Tables with another collation than the schema (utf8mb4_0900_ai_ci) (2)" in plain
    assert "Fragmented tables (over 100.0 MB free and over 30% of the table size) (1)" in plain
    assert "Oldest table created: 2026-01-02 03:04:05" in plain
    assert "Latest table update" not in plain  # empty, left out


def test_size_block_shows_free_of_file_next_to_fragmentation() -> None:
    entry = _entry(data_size=GB, index_size=0, data_free=GB)  # half of the file is free
    plain = markup_to_plain(render_schema(entry, _cache(entry)))
    assert "Free of file: 50.0%" in plain
    assert "Fragmentation: 100.0%" in plain
    assert "Free of file: 50.0%" in schema_copy_text(entry, _cache(entry))
    assert "[$text-warning]50.0%[/]" in render_schema(entry, _cache(entry))


def test_marks_use_styles_and_words() -> None:
    markup = render_schema(_entry(), _cache())
    assert "[bold $text-error]" in markup and "[$text-warning]" in markup
    assert "[$text-warning]GLOBAL" in markup and "[$text-primary]SCHEMA" in markup
    assert "[$text-secondary]PROCEDURE" in markup
    assert "[$text-success]TABLE" in markup and "[$text-accent]COLUMN" in markup


def test_every_block_has_a_rule_and_a_coloured_title() -> None:
    markup = render_schema(_entry(), _cache())
    for title in ("Schema", "Size", "Objects", "Storage engines", "Largest tables", "Grants"):
        assert f"■ {title}[/]" in markup
    assert markup.count("─" * 72) == 7  # one rule above each of the seven blocks


def test_facts_title_is_a_warning_with_findings_and_a_success_without() -> None:
    assert "[bold $text-warning]■ Facts to look at[/]" in render_schema(_entry(), _cache())
    clean = _entry(collation_differs=0, fragmented=0, no_primary_key=0, autoinc=[])
    markup = render_schema(clean, _cache(clean))
    assert "[bold $text-success]■ Facts to look at[/]" in markup
    assert "nothing to report" in markup_to_plain(markup)


def test_findings_name_the_tables_and_show_the_difference() -> None:
    plain = markup_to_plain(render_schema(_entry(), _cache()))
    assert "legacy_log" in plain and "latin1_swedish_ci" in plain
    assert "tags" in plain and "utf8mb3_general_ci" in plain
    # the schema default is shown next to each differing collation
    assert plain.count("utf8mb4_0900_ai_ci") >= 3
    assert (
        "events" in plain and "50.0%" in plain
    )  # the fragmented table and its free share of the file
    assert "orders" in plain and "int unsigned" in plain  # the auto increment column


def test_tables_without_a_primary_key_are_listed_first() -> None:
    plain = markup_to_plain(render_schema(_entry(), _cache()))
    assert "Tables without a primary key (2)" in plain
    assert "scratch" in plain and "tmp_import" in plain and "MyISAM" in plain
    assert plain.index("without a primary key") < plain.index("another collation")
    assert "4 to look at" in plain  # four findings: no pk, collation, fragmented, auto increment


def test_findings_list_is_cut_with_a_more_line() -> None:
    entry = _entry(collation_differs=35)
    plain = markup_to_plain(render_schema(entry, _cache(entry)))
    assert "33 more tables not listed." in plain


def test_findings_without_table_names_fall_back_to_the_count() -> None:
    entry = _entry(other_collation=None, fragmented_tables=None, without_pk=None)
    plain = markup_to_plain(render_schema(entry, _cache(entry)))
    assert "(2)" in plain and "need MySQL 8.0" in plain


def test_sections_left_out_when_the_server_lacks_them() -> None:
    entry = _entry(encryption=None, read_only=None, largest=None, engines=[], autoinc=[])
    entry.collation_differs = 0
    entry.fragmented = 0
    entry.no_primary_key = 0
    plain = markup_to_plain(render_schema(entry, _cache(entry)))
    assert "nothing to report" in plain
    assert "Default encryption" not in plain
    assert "Read only" not in plain
    assert "Largest tables" not in plain
    assert "Storage engines" not in plain


def test_failed_soft_sections_say_why() -> None:
    err = classify(Exception("boom"), "x")
    entry = _entry(largest=None)
    cache = _cache(entry, engines_error=err, autoinc_error=err, largest_error=err, grants_error=err)
    plain = markup_to_plain(render_schema(entry, cache))
    assert plain.count("Press R to read again") == 3
    assert "boom" in plain


def test_schema_without_tables() -> None:
    entry = _entry(tables=0, data_size=0, index_size=0, data_free=0, engines=[], largest=[])
    entry.autoinc = []
    entry.collation_differs = entry.fragmented = 0
    plain = markup_to_plain(render_schema(entry, _cache(entry)))
    assert "No tables." in plain
    assert "Data size" not in plain
    assert "Largest tables" not in plain


def test_more_tables_line() -> None:
    plain = markup_to_plain(render_schema(_entry(tables=25), _cache()))
    assert "24 more tables not listed." in plain


def test_grants_global_first_then_matching_schema_rows_with_pattern_note() -> None:
    plain = markup_to_plain(render_schema(_entry(), _cache()))
    assert plain.index("root@localhost") < plain.index("app@%") < plain.index("rep@%")
    assert "(pattern sh%)" in plain
    assert "(pattern shop)" not in plain
    assert "SELECT" in plain  # privileges are upper case


def test_grants_on_tables_and_columns_of_the_schema_are_listed() -> None:
    plain = markup_to_plain(render_schema(_entry(), _cache()))
    assert "Grants on objects of this schema" in plain and "(4)" in plain
    assert "rpt@%" in plain
    assert "orders" in plain
    assert "SELECT (id, total)" in plain
    assert plain.count("rpt@%") == 2  # the grant on the other schema is not listed
    assert "run@%" in plain and "PROCEDURE" in plain and "FUNCTION" in plain
    assert "EXECUTE, ALTER ROUTINE" in plain  # keywords upper case, names as written
    assert "refresh_totals" in plain and "calc_tax" in plain


def test_object_grants_are_cut_after_fifty() -> None:
    cache = _cache()
    cache.grants = [SchemaGrant("u", "%", "TABLE", "shop", f"t{i}", "Select") for i in range(60)]
    plain = markup_to_plain(render_schema(_entry(), cache))
    assert "10 more grants not listed." in plain
    assert "No grants at the global or schema level." in plain


def test_only_object_grants_is_not_no_grants() -> None:
    cache = _cache()
    cache.grants = [SchemaGrant("u", "%", "TABLE", "shop", "orders", "Select")]
    plain = markup_to_plain(render_schema(_entry(), cache))
    assert "No grants." not in plain
    assert "u@%" in plain


def test_account_is_drawn_in_three_colours_in_both_grant_tables() -> None:
    markup = render_schema(_entry(), _cache())
    assert "[bold]root[/][dim]@[/][$text-accent]localhost[/]" in markup
    assert "[bold]app[/][dim]@[/][bold $text-error]%[/]" in markup  # any host is bold red
    assert markup.count("[bold]rpt[/][dim]@[/][bold $text-error]%[/]") == 2  # the object table too
    plain = markup_to_plain(markup)
    assert "root@localhost" in plain and "rpt@%" in plain


def test_styled_cells_keep_the_columns_aligned() -> None:
    plain = markup_to_plain(render_schema(_entry(), _cache()))
    lines = [ln for ln in plain.splitlines() if "rpt@%" in ln]
    assert len({ln.index("TABLE") if "TABLE" in ln else ln.index("COLUMN") for ln in lines}) == 1


def test_no_grants() -> None:
    cache = _cache()
    cache.grants = []
    assert "No grants." in markup_to_plain(render_schema(_entry(), cache))


def test_copy_text_is_plain_and_carries_byte_counts() -> None:
    text = schema_copy_text(_entry(), _cache())
    assert text.startswith("schema shop\n\n")
    assert "[dim]" not in text and "[bold" not in text
    assert f"({10 * GB})" in text  # total size with bytes
    assert f"({7 * GB})" in text  # the largest table's data size
    assert "Details read 2026-12-16 14:02:11" in text
    assert "| orders" in text  # bordered table (result_format mysql)


def test_copy_text_follows_result_format() -> None:
    text = schema_copy_text(_entry(), _cache(), fmt="simple")
    assert "| orders" not in text
    assert "orders" in text


def test_copy_equals_the_screen_text_for_the_facts() -> None:
    entry = _entry()
    screen = markup_to_plain(render_schema(entry, _cache()))
    copy = schema_copy_text(entry, _cache())
    for line in ("Character set: utf8mb4", "Collation: utf8mb4_0900_ai_ci", "Tables: 12"):
        assert line in screen
        assert line in copy


def test_long_names_do_not_break_the_page() -> None:
    long = "t" * 80
    entry = _entry(largest=[LargeTable(long, "InnoDB", 1, 1, 1)])
    assert long in markup_to_plain(render_schema(entry, _cache(entry)))


def test_markup_special_characters_in_names_are_escaped() -> None:
    entry = _entry(name="we[ird]", largest=[LargeTable("a[b]", "InnoDB", 1, 1, 1)])
    plain = markup_to_plain(render_schema(entry, _cache(entry)))
    assert "we[ird]" in plain
    assert "a[b]" in plain


def test_grants_table_markup_layout() -> None:
    assert grants_table_markup([]) == ""
    rows = [
        ("root", "localhost", "GLOBAL", "ALL", ""),
        ("a", "%", "SCHEMA", "SELECT", "(pattern x%)"),
    ]
    markup = grants_table_markup(rows)
    plain = markup_to_plain(markup)
    lines = plain.splitlines()
    assert lines[0].split() == ["User", "Level", "Privileges"]
    assert set(lines[1]) <= {"─", " "}
    assert lines[2].startswith("root@localhost")
    assert "(pattern x%)" in lines[3]
    # user column is at least 20 wide plus the level column of 8
    assert lines[2].index("GLOBAL") == 20


def test_state_texts() -> None:
    assert "Press R" in state_text("idle")
    assert "Not in the schema details" in state_text("missing")
    err = classify(Exception("down"), "x")
    assert "down" in markup_to_plain(state_text("error", err))
    assert isinstance(Text(state_text("idle")), Text)


_SCHEMA_ALL = (
    "SELECT,INSERT,UPDATE,DELETE,CREATE,DROP,REFERENCES,INDEX,ALTER,CREATE TEMPORARY TABLES,"
    "LOCK TABLES,CREATE VIEW,SHOW VIEW,CREATE ROUTINE,ALTER ROUTINE,EXECUTE,EVENT,TRIGGER"
)
_GLOBAL_EXTRA = ",PROCESS,RELOAD,FILE,SUPER,SHUTDOWN"


def test_split_privileges_keeps_column_lists_together() -> None:
    assert split_privileges("SELECT,UPDATE (a, b),INSERT") == ["SELECT", "UPDATE (a, b)", "INSERT"]
    assert split_privileges("") == []


def test_a_full_set_is_shown_as_all_privileges() -> None:
    assert display_privileges(_SCHEMA_ALL, "SCHEMA") == "ALL PRIVILEGES"
    assert (
        display_privileges(_SCHEMA_ALL + ",GRANT", "SCHEMA") == "ALL PRIVILEGES WITH GRANT OPTION"
    )
    assert display_privileges(_SCHEMA_ALL + _GLOBAL_EXTRA + ",GRANT", "GLOBAL") == (
        "ALL PRIVILEGES WITH GRANT OPTION"
    )
    # a global grant without the administration privileges is not "all"
    assert display_privileges(_SCHEMA_ALL, "GLOBAL").startswith("SELECT, INSERT")
    # one missing privilege is not "all"; keywords are upper case, column names are kept
    assert display_privileges(_SCHEMA_ALL.replace("DROP,", ""), "SCHEMA").startswith("SELECT")
    assert display_privileges("select (Id)", "COLUMN") == "SELECT (Id)"


def test_long_privilege_lists_wrap_at_commas_and_join_back() -> None:
    text = ", ".join(split_privileges(_SCHEMA_ALL.replace("DROP,", "")))
    lines = wrap_privileges(text, 40)
    assert len(lines) > 1
    assert all(len(line) <= 40 for line in lines)
    assert all(line.endswith(",") for line in lines[:-1])
    assert " ".join(lines) == text
    assert wrap_privileges("SELECT", 40) == ["SELECT"]
    assert wrap_privileges("SELECT (a, b, c, d, e, f, g, h, i, j, k, l)", 10) == [
        "SELECT (a, b, c, d, e, f, g, h, i, j, k, l)"
    ]


def test_wrapped_privileges_continue_under_their_column() -> None:
    cache = _cache()
    long = _SCHEMA_ALL.replace("DROP,", "")
    cache.grants = [
        SchemaGrant("app", "%", "SCHEMA", "shop", "", long),
        SchemaGrant("dba", "%", "SCHEMA", "shop", "", _SCHEMA_ALL + ",GRANT"),
        SchemaGrant("rpt", "%", "TABLE", "shop", "orders", long),
    ]
    plain = markup_to_plain(render_schema(_entry(), cache))
    lines = plain.splitlines()
    first = next(i for i, ln in enumerate(lines) if ln.startswith("app@%"))
    column = lines[first].index("SELECT")
    assert lines[first + 1].startswith(" " * column)  # hangs under Privileges
    assert lines[first + 1].lstrip().startswith("LOCK") or lines[first + 1].strip()
    assert "ALL PRIVILEGES WITH GRANT OPTION" in plain
    # the object table wraps in its own Privileges column and keeps the other columns blank
    obj = next(i for i, ln in enumerate(lines) if "rpt@%" in ln)
    col2 = lines[obj].index("SELECT")
    assert lines[obj + 1].startswith(" " * col2) and lines[obj + 1].strip()
    # the copy has each privilege list on one line
    copy = schema_copy_text(_entry(), cache)
    assert ", ".join(split_privileges(long)) in copy


def test_every_comma_in_a_privilege_list_is_followed_by_a_space() -> None:
    assert display_privileges("Select,Insert,Update", "TABLE") == "SELECT, INSERT, UPDATE"
    assert display_privileges("Select,Update (a, b)", "COLUMN") == "SELECT, UPDATE (a, b)"
    plain = markup_to_plain(render_schema(_entry(), _cache()))
    assert "SELECT,INSERT" not in plain and "SELECT, INSERT" in plain
    assert "SELECT,INSERT" not in schema_copy_text(_entry(), _cache())
    assert "SELECT, INSERT" in markup_to_plain(
        grants_table_markup([("a", "h", "GLOBAL", "SELECT, INSERT", "")])
    )
