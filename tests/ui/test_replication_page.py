"""The replication page: summary, blocks, GTID lines, clients, copy text and colours."""

from __future__ import annotations

import re
from typing import Any

from mydba_tui.renderers.copy_text import markup_to_plain
from mydba_tui.services.replication import (
    ClusterInfo,
    FilterRule,
    GtidInfo,
    PrimaryInfo,
    ReplicaChannel,
    ReplicationClient,
    ReplicationInfo,
    Transaction,
    WorkerStatus,
)
from mydba_tui.services.replication_findings import HealthVerdict
from mydba_tui.ui.replication_page import (
    CIPHER_MIN_WIDTH,
    GtidEntry,
    LegendItem,
    banner_markup,
    gtid_entries,
    legend_markup,
    render_channel,
    render_general,
    render_replication,
    replication_copy_text,
    wrap_ranges,
)

U1 = "11111111-1111-1111-1111-111111111111"
U2 = "22222222-2222-2222-2222-222222222222"


def _channel(**overrides: Any) -> ReplicaChannel:
    base: dict[str, Any] = {
        "channel": "a",
        "io_running": "Yes",
        "sql_running": "Yes",
        "seconds_behind": 0,
        "source_host": "source-a.example",
        "source_port": "3306",
        "source_log_file": "bin.000123",
        "read_source_log_pos": "456",
        "relay_source_log_file": "bin.000123",
        "exec_source_log_pos": "456",
        "relay_log_file": "relay.000045",
        "relay_log_pos": "789",
        "relay_log_space": 0,
        "retrieved_gtid_set": "",
        "executed_gtid_set": "",
        "auto_position": True,
        "parallel_workers": 0,
        "parallel_type": "",
        "busy_workers": 0,
        "last_io_error": "",
        "last_sql_error": "",
        "last_io_errno": "0",
        "last_sql_errno": "0",
    }
    base.update(overrides)
    return ReplicaChannel(**base)


def _client(**overrides: Any) -> ReplicationClient:
    base: dict[str, Any] = {
        "connection_id": 7,
        "user": "cdc",
        "host": "10.0.0.9",
        "command": "Binlog Dump GTID",
        "kind": "GTID",
        "state": "Source has sent all binlog to replica; waiting for more updates",
        "seconds_open": 725,
        "encrypted": True,
        "tls_version": "TLSv1.3",
        "cipher": "TLS_AES_256_GCM_SHA384",
        "compressed": True,
        "compression_algorithm": "zstd",
        "bytes_sent": 1503238553,
        "bytes_per_second": 12 * 1024 * 1024,
    }
    base.update(overrides)
    return ReplicationClient(**base)


def _two_channels() -> ReplicationInfo:
    worker = WorkerStatus(
        worker_id="1",
        state="OFF",
        error_number="1062",
        error_message="Duplicate entry '5' for key 'PRIMARY'",
        error_timestamp="2024-01-01 10:00:00",
        last_applied=Transaction(
            gtid=f"{U1}:41",
            original_commit="2024-01-01 09:59:00",
            immediate_commit="2024-01-01 09:59:01",
            start="2024-01-01 09:59:02.000000",
            end="2024-01-01 09:59:04.500000",
        ),
    )
    a = _channel(
        channel="a",
        seconds_behind=4,
        source_user="repl",
        source_uuid=U1,
        ssl_allowed="YES",
        tls_version="TLSv1.3",
        compression_algorithm="zstd",
        heartbeat_interval="30",
        parallel_workers=4,
        parallel_type="LOGICAL_CLOCK",
        workers=[worker],
        workers_total=4,
        workers_busy=1,
        retrieved_gtid_set=f"{U1}:1-100,\n{U2}:1-5",
        last_queued=Transaction(gtid=f"{U1}:100", end="2024-01-01 10:00:00"),
    )
    b = _channel(
        channel="b",
        seconds_behind=3700,
        sql_delay=3600,
        sql_remaining_delay=0,
        source_host="source-b.example",
        sql_running="No",
        last_sql_error="Worker 1 failed executing transaction",
        last_sql_errno="1756",
        replicate_columns={"Replicate_Do_DB": "sales"},
    )
    return ReplicationInfo(channels=[a, b])


def _tags(markup: str) -> list[str]:
    """The style tags of markup (escaped brackets are not tags)."""
    return re.findall(r"(?<!\\)\[([^\]]*)\]", markup)


def test_markup_parses_and_has_every_block() -> None:
    info = _two_channels()
    info.clients = [_client()]
    info.primary = PrimaryInfo(binlog_file="bin.000200", binlog_pos="4", binlog_count=3)
    info.gtid = GtidInfo(enabled=True, executed=f"{U1}:1-9", purged="")
    info.cluster = ClusterInfo(enabled=True, local_state="Synced", cluster_size="3")
    markup = render_replication(info, trends={"a": "▲", "b": "—"})
    text = markup_to_plain(markup)
    for title in (
        "Facts to look at",
        "Channels",
        "Channel 'a'",
        "Channel 'b'",
        "Replication Clients (1)",
        "Binary Logs",
        "GTID",
        "Galera / PXC Cluster",
    ):
        assert title in text, title


def test_summary_table_has_a_row_per_channel() -> None:
    markup = render_replication(_two_channels(), trends={"a": "▲", "b": "▼"})
    rows = markup_to_plain(markup).split("\n")
    header = next(r for r in rows if "Channel" in r and "Last error" in r)
    assert [h for h in ("IO", "SQL", "Lag", "Source", "Delay", "Workers") if h in header]
    row_a = next(r for r in rows if r.strip().startswith("a ") and "source-a.example:3306" in r)
    row_b = next(r for r in rows if r.strip().startswith("b ") and "source-b.example:3306" in r)
    assert "4s ▲" in row_a and "0/4" not in row_a and "1/4" in row_a
    assert "3700s ▼" in row_b and "3600s" in row_b and "1756" in row_b


def test_default_channel_is_named_default() -> None:
    info = ReplicationInfo(channels=[_channel(channel="")])
    text = markup_to_plain(render_replication(info))
    assert "(default)" in text and "Channel (default)" in text


def test_findings_name_the_channel_and_the_thread() -> None:
    text = markup_to_plain(render_replication(_two_channels()))
    assert "⚠" in text and "to look at" in text
    assert "b: SQL thread is not running" in text
    assert "worker 1 error 1062" in text


def test_no_findings_says_so() -> None:
    info = ReplicationInfo(channels=[_channel()])
    text = markup_to_plain(render_replication(info))
    assert "✔ nothing to report" in text


def test_the_list_of_findings_is_cut() -> None:
    info = ReplicationInfo(
        channels=[_channel(channel=f"c{n:02d}", io_running="No") for n in range(23)]
    )
    text = markup_to_plain(render_replication(info))
    assert "3 more not listed." in text


def test_channel_block_has_the_groups() -> None:
    text = markup_to_plain(render_replication(_two_channels()))
    for word in (
        "Source",
        "Position",
        "Applier",
        "Delay",
        "Last transaction",
        "Errors",
        "Filters",
        "GTID retrieved",
        "LOGICAL_CLOCK",
    ):
        assert word in text, word
    # a row without a value is left out
    assert "Server id" not in text
    # the workers table
    assert "Applying / last applied" in text and "2.50s" in text
    assert "Duplicate entry" in text and "Replicate_Do_DB" in text and "sales" in text


def test_more_workers_not_listed() -> None:
    ch = _channel(workers=[WorkerStatus(worker_id=str(n)) for n in range(1, 9)], workers_total=12)
    text = markup_to_plain(render_replication(ReplicationInfo(channels=[ch])))
    assert "4 more workers not listed." in text


def test_filters_table_cuts_the_rule_on_screen_and_not_in_the_copy() -> None:
    rule = "db1.%," * 40
    ch = _channel(
        filters=[FilterRule("REPLICATE_WILD_DO_TABLE", rule, "CHANGE REPLICATION FILTER")],
        replicate_columns={"Replicate_Wild_Do_Table": rule},
    )
    info = ReplicationInfo(channels=[ch])
    screen = markup_to_plain(render_replication(info))
    assert rule not in screen and "…" in screen
    assert rule in replication_copy_text(info)


def test_filters_table_shows_the_filter_and_its_rule_only() -> None:
    ch = _channel(
        filters=[FilterRule("REPLICATE_DO_DB", "sales", "CHANGE_REPLICATION_FILTER_FOR_CHANNEL")]
    )
    info = ReplicationInfo(channels=[ch])
    for text in (markup_to_plain(render_replication(info)), replication_copy_text(info)):
        assert "REPLICATE_DO_DB" in text and "sales" in text
        assert "Configured by" not in text and "CHANGE_REPLICATION_FILTER" not in text


def test_last_transaction_is_short_with_the_time_to_apply() -> None:
    text = markup_to_plain(render_replication(_two_channels()))
    assert f"Last applied: {U1}:41" in text
    # committed 09:59:00, applied at 09:59:04.5: 4.5 s after the commit on the source
    assert "Applied after commit: 4.5 s (committed on the source at 2024-01-01 09:59:00)" in text
    # the queued one differs, so the channel has work waiting and it is shown
    assert f"Last queued: {U1}:100" in text
    for gone in ("Queued, original", "Queued, immediate", "Queued at", "Applied, immediate"):
        assert gone not in text


def test_last_queued_is_left_out_when_it_is_the_applied_one() -> None:
    info = _two_channels()
    info.channels[0].last_queued = Transaction(gtid=f"{U1}:41", end="2024-01-01 09:59:05")
    text = markup_to_plain(render_replication(info))
    assert f"Last applied: {U1}:41" in text and "Last queued" not in text


def test_time_to_apply_is_left_out_when_the_clocks_disagree() -> None:
    info = _two_channels()
    worker = info.channels[0].workers[0]
    worker.last_applied.original_commit = "2024-01-01 10:00:00"  # after the end: not true
    text = markup_to_plain(render_replication(info))
    assert f"Last applied: {U1}:41" in text and "Applied after commit" not in text


def test_client_finding_shows_the_account_once() -> None:
    info = ReplicationInfo(clients=[_client(host="10.0.0.9", encrypted=False)])
    info.primary = PrimaryInfo(binlog_file="bin.000001")
    text = markup_to_plain(render_replication(info))
    lines = text.split("\n")
    title = next(n for n, line in enumerate(lines) if line.startswith("Clients without encryption"))
    # the line under the title is the account and nothing else (no repeated text)
    assert lines[title + 1].strip() == "cdc@10.0.0.9"
    assert "reads the binary log" not in text


def test_no_detail_note_is_shown_once() -> None:
    info = ReplicationInfo(channels=[_channel(channel="a"), _channel(channel="b")])
    info.channel_detail = False
    text = markup_to_plain(render_replication(info))
    assert text.count("detail is not available on this server") == 1


def test_no_replication_at_all() -> None:
    text = markup_to_plain(render_replication(ReplicationInfo()))
    assert text.strip() == "No replication configured on this server."


# --- GTID lines ---


def test_gtid_entries_split_at_commas_and_line_breaks() -> None:
    text = f"{U1}:1-5:7-9,\n{U2}:1-3,\n\n  {U1}:tag_a:1-2 "
    assert gtid_entries(text) == [
        GtidEntry(U1, "1-5:7-9"),
        GtidEntry(U2, "1-3"),
        GtidEntry(U1, "tag_a:1-2"),
    ]
    assert gtid_entries("") == [] and gtid_entries(" \n, ") == []
    assert gtid_entries("not-a-gtid") == [GtidEntry("", "not-a-gtid")]


def test_wrap_ranges_breaks_at_a_colon_and_joins_back() -> None:
    ranges = ":".join(f"{n}-{n + 1}" for n in range(1, 60, 3))
    lines = wrap_ranges(ranges, 20)
    assert len(lines) > 1 and all(len(line) <= 20 for line in lines)
    assert all(line.endswith(":") for line in lines[:-1]) and not lines[-1].endswith(":")
    assert "".join(lines) == ranges
    assert wrap_ranges("1-5", 20) == ["1-5"]
    long_piece = "x" * 30
    assert wrap_ranges(f"{long_piece}:1", 20) == [f"{long_piece}:", "1"]


def _gtid_lines(copy: str, title: str) -> list[str]:
    """The entry lines under a GTID subheading of the copy text."""
    lines = copy.split("\n")
    start = next(i for i, ln in enumerate(lines) if ln.startswith(title))
    out = []
    for line in lines[start + 1 :]:
        if not line.startswith("    "):
            break
        out.append(line)
    return out


def test_gtid_one_uuid_per_line_with_the_same_indent() -> None:
    info = ReplicationInfo(
        gtid=GtidInfo(enabled=True, executed=f"{U1}:1-9,\n{U2}:1-3:5-6", purged="")
    )
    copy = replication_copy_text(info)
    lines = _gtid_lines(copy, "Executed")
    assert lines == [f"    {U1}:1-9", f"    {U2}:1-3:5-6"]
    # the UUIDs and the ranges start in the same column
    assert len({line.index(U1[:2]) if U1 in line else line.index(U2[:2]) for line in lines}) == 1
    assert len({line.index(":") for line in lines}) == 1


def test_gtid_tag_stays_in_the_ranges() -> None:
    info = ReplicationInfo(gtid=GtidInfo(enabled=True, executed=f"{U1}:tag_a:1-5", purged=""))
    assert _gtid_lines(replication_copy_text(info), "Executed") == [f"    {U1}:tag_a:1-5"]


def test_gtid_long_ranges_wrap_under_the_first_range() -> None:
    ranges = ":".join(f"{n}-{n + 1}" for n in range(1, 120, 3))
    info = ReplicationInfo(gtid=GtidInfo(enabled=True, executed=f"{U1}:{ranges}", purged=""))
    lines = _gtid_lines(replication_copy_text(info), "Executed")
    assert len(lines) > 1
    hang = " " * (4 + 36 + 1)
    assert all(line.startswith(hang) for line in lines[1:])
    assert all(len(line) - len(hang) <= 48 for line in lines[1:])
    assert "".join([lines[0].split(f"{U1}:")[1]] + [ln.strip() for ln in lines[1:]]) == ranges


def test_gtid_empty_set_and_the_count_of_uuids() -> None:
    info = ReplicationInfo(gtid=GtidInfo(enabled=True, executed=f"{U1}:1,{U2}:1", purged=""))
    copy = replication_copy_text(info)
    assert "Executed (2)" in copy
    assert "Purged" in copy and "(empty)" in copy


def test_gtid_colours_the_uuid_and_dims_the_colon() -> None:
    info = ReplicationInfo(gtid=GtidInfo(enabled=True, executed=f"{U1}:1-9", purged=""))
    markup = render_replication(info)
    assert f"[$text-accent]{U1}[/][dim]:[/]1-9" in markup


def test_gtid_retrieved_is_per_channel_not_in_the_server_block() -> None:
    info = _two_channels()
    info.gtid = GtidInfo(enabled=True, executed=f"{U1}:1-9", purged="")
    copy = replication_copy_text(info)
    assert "GTID retrieved" in copy
    server = copy[copy.index("\nGTID\n") :]
    assert "Retrieved" not in server.replace("GTID retrieved", "")
    # the channel's own lines carry its UUIDs
    assert _gtid_lines(copy, "GTID retrieved") == [f"    {U1}:1-100", f"    {U2}:1-5"]


# --- Replication clients ---


def test_clients_table_is_readable() -> None:
    info = ReplicationInfo(clients=[_client(server_id="2", replica_uuid=U2)])
    info.primary = PrimaryInfo(binlog_file="bin.000001")
    text = markup_to_plain(render_replication(info))
    assert "Replication Clients (1)" in text
    assert "1 client, 1 GTID, 0 position, 1 encrypted, 1 compressed" in text
    assert "12m 05s" in text and "725" not in text
    assert "1.4 GB" in text and "1503238553" not in text
    assert "12.0 MB/s" in text and "TLSv1.3" in text and "zstd" in text
    assert f"server 2 {U2}" in text
    assert "TLS_AES_256_GCM_SHA384" not in text


def test_unmatched_client_shows_a_dim_dash_in_the_replica_column() -> None:
    info = ReplicationInfo(clients=[_client()])
    info.primary = PrimaryInfo(binlog_file="bin.000001")
    markup = render_replication(info)
    assert "[dim]-" in markup.split("waiting fo…")[1].split("\n")[0]
    assert "server " not in markup_to_plain(markup)
    copy_row = next(r for r in replication_copy_text(info).splitlines() if "10.0.0.9" in r)
    assert copy_row.rstrip().rstrip("|").rstrip().endswith("-")


def test_clients_copy_has_the_plain_numbers_and_the_cipher() -> None:
    info = ReplicationInfo(clients=[_client()])
    info.primary = PrimaryInfo(binlog_file="bin.000001")
    copy = replication_copy_text(info)
    assert "12m 05s (725 s)" in copy
    assert "1.4 GB (1503238553)" in copy
    assert "TLSv1.3 TLS_AES_256_GCM_SHA384" in copy
    assert "GTID (Binlog Dump GTID)" in copy


def test_cipher_shows_on_screen_when_the_view_is_wide() -> None:
    info = ReplicationInfo(clients=[_client()])
    narrow = markup_to_plain(render_replication(info, width=CIPHER_MIN_WIDTH - 1))
    wide = markup_to_plain(render_replication(info, width=CIPHER_MIN_WIDTH))
    assert "TLS_AES_256_GCM_SHA384" not in narrow and "TLS_AES_256_GCM_SHA384" in wide


def test_unknown_facts_are_shown_as_unknown_not_no() -> None:
    client = _client(
        encrypted=None, compressed=None, bytes_sent=None, bytes_per_second=None, seconds_open=None
    )
    text = markup_to_plain(render_replication(ReplicationInfo(clients=[client])))
    row = next(r for r in text.split("\n") if "cdc" in r and "GTID" in r)
    assert " ? " in row and " no " not in row
    assert row.count(" - ") >= 2  # sent and rate


def test_plain_and_position_clients_are_counted() -> None:
    clients = [
        _client(connection_id=1, host="a"),
        _client(
            connection_id=2,
            host="b",
            kind="position",
            command="Binlog Dump",
            encrypted=False,
            compressed=False,
        ),
    ]
    text = markup_to_plain(render_replication(ReplicationInfo(clients=clients)))
    assert "2 clients, 1 GTID, 1 position, 1 encrypted, 1 compressed" in text
    assert " no " in text


def test_state_is_cut_on_screen_and_whole_in_the_copy() -> None:
    state = "waiting " * 20
    info = ReplicationInfo(clients=[_client(state=state)])
    assert state.strip() not in markup_to_plain(render_replication(info))
    assert state.strip() in replication_copy_text(info)


def test_no_client_says_so_only_when_the_server_writes_a_binary_log() -> None:
    quiet = markup_to_plain(render_replication(ReplicationInfo()))
    assert "Replication Clients" not in quiet
    info = ReplicationInfo(primary=PrimaryInfo(binlog_file="bin.000001"))
    text = markup_to_plain(render_replication(info))
    assert "Replication Clients (0)" in text and "No replication clients connected." in text


# --- Banner, legend, copy text and colours ---


def test_banner_colour_follows_the_level() -> None:
    for level, style in (
        ("healthy", "$text-success"),
        ("warn", "$text-warning"),
        ("error", "bold $text-error"),
        ("info", "$text-primary"),
    ):
        assert banner_markup(HealthVerdict(level, "X")) == f"[{style}]● X[/]"


def test_channel_titles_and_name_use_the_colour_of_the_channel() -> None:
    styles = {"a": "$text-primary", "b": "$text-accent"}
    markup = render_replication(_two_channels(), styles=styles)
    lines = markup.split("\n")
    for name, style in styles.items():
        # the section title, and every group title of the section, in the channel colour
        assert f"[bold {style}]■ Channel '{name}'[/]" in markup
        # the name in the summary table
        assert any(line.startswith(f"  [bold {style}]{name}") for line in lines)
    start = next(n for n, line in enumerate(lines) if "■ Channel 'b'" in line)
    section = "\n".join(lines[start:])
    assert "[bold $text-accent]Source[/]" in section
    assert "[bold $text-accent]Position[/]" in section
    # the findings and the errors keep their own level colours
    assert re.search(r"\[(bold )+\$text-error\]Errors\[/\]", markup)


def test_a_channel_without_a_colour_gets_the_default_block_colour() -> None:
    markup = render_replication(ReplicationInfo(channels=[_channel(channel="solo")]))
    assert "[bold $text-accent]■ Channel 'solo'[/]" in markup


def test_the_copy_text_has_no_colours() -> None:
    copy = replication_copy_text(_two_channels())
    assert "$text-" not in copy and "[bold" not in copy


def test_legend_names_each_channel_with_its_marker_and_value() -> None:
    items = [
        LegendItem("a", "$text-accent", "■", "3s"),
        LegendItem("(default)", "$text-warning", "▲", ""),
    ]
    markup = legend_markup(items)
    assert markup_to_plain(markup) == "■ a 3s   ▲ (default)"
    assert "[$text-accent]■[/]" in markup


def test_copy_text_starts_with_the_verdict_and_has_no_markup() -> None:
    info = _two_channels()
    copy = replication_copy_text(info, trends={"a": "▲"})
    assert copy.startswith("Replication\n\nBROKEN — ")
    assert "[bold" not in copy and "[dim" not in copy and "$text" not in copy
    assert "Duplicate entry '5' for key 'PRIMARY'" in copy  # the error whole


def test_theme_variables_only() -> None:
    """New markup has no colour names (they would not follow the theme)."""
    info = _two_channels()
    info.clients = [
        _client(encrypted=False, compressed=False),
        _client(connection_id=8, encrypted=None),
    ]
    info.primary = PrimaryInfo(binlog_file="bin.000200", binlog_pos="4", binlog_count=3)
    info.gtid = GtidInfo(enabled=True, executed=f"{U1}:1-9", purged=f"{U2}:1")
    info.cluster = ClusterInfo(enabled=True, local_state="Donor", cluster_size="3")
    markup = render_replication(info, trends={"a": "▲"}, width=CIPHER_MIN_WIDTH)
    markup += banner_markup(HealthVerdict("error", "x")) + legend_markup(
        [LegendItem("a", "$text-accent", "■", "3s")]
    )
    allowed = {"bold", "dim", "/", "/dim", "/bold"}
    for tag in _tags(markup):
        for word in tag.split():
            assert word.startswith("$text-") or word in allowed, tag


# --- The page is split: General and one page per channel ---


def _full_info() -> ReplicationInfo:
    info = _two_channels()
    info.clients = [_client()]
    info.primary = PrimaryInfo(binlog_file="bin.000200", binlog_pos="4", binlog_count=3)
    info.gtid = GtidInfo(enabled=True, executed=f"{U1}:1-9", purged="")
    info.cluster = ClusterInfo(enabled=True, local_state="Synced", cluster_size="3")
    return info


def test_general_has_the_common_blocks_and_no_channel_block() -> None:
    text = markup_to_plain(render_general(_full_info()))
    for title in (
        "Facts to look at",
        "Channels",
        "Replication Clients (1)",
        "Binary Logs",
        "GTID",
        "Galera / PXC Cluster",
    ):
        assert title in text, title
    assert "Channel 'a'" not in text and "Channel 'b'" not in text
    assert "Applier" not in text and "Position" not in text  # blocks of a channel


def test_a_channel_page_has_only_the_blocks_of_that_channel() -> None:
    info = _full_info()
    text = markup_to_plain(render_channel(info, "a"))
    assert "Channel 'a'" in text and "Channel 'b'" not in text
    for word in ("Source", "Position", "Applier", "Last transaction", "GTID retrieved"):
        assert word in text, word
    assert "Facts to look at" not in text and "Replication Clients" not in text
    assert "Binary Logs" not in text and "Galera" not in text
    assert "SQL error" in markup_to_plain(render_channel(info, "b"))


def test_the_default_channel_page_is_found_by_the_empty_name() -> None:
    info = ReplicationInfo(channels=[_channel(channel="")])
    assert "Channel (default)" in markup_to_plain(render_channel(info, ""))


def test_a_channel_that_is_not_in_the_load_gives_an_empty_page() -> None:
    assert render_channel(_two_channels(), "gone") == ""


def test_the_title_of_a_channel_page_is_in_the_colour_of_the_channel() -> None:
    styles = {"a": "$text-primary", "b": "$text-accent"}
    a = render_channel(_two_channels(), "a", styles=styles)
    b = render_channel(_two_channels(), "b", styles=styles)
    assert "[bold $text-primary]■ Channel 'a'[/]" in a
    assert "[bold $text-accent]■ Channel 'b'[/]" in b
    assert "[bold $text-primary]Source[/]" in a  # its sub headings too


def test_general_shows_the_channel_name_in_its_colour_in_the_summary() -> None:
    markup = render_general(_two_channels(), styles={"a": "$text-primary", "b": "$text-accent"})
    assert "[bold $text-primary]a" in markup and "[bold $text-accent]b" in markup


def test_render_replication_is_general_then_every_channel() -> None:
    info = _full_info()
    whole = markup_to_plain(render_replication(info))
    parts = markup_to_plain(
        "\n".join([render_general(info), render_channel(info, "a"), render_channel(info, "b")])
    )
    assert whole == parts


def test_the_copy_is_general_then_every_channel_from_the_same_pages() -> None:
    info = _full_info()
    copy = replication_copy_text(info)
    order = [
        copy.index(t)
        for t in (
            "Facts to look at",
            "Channels",
            "Replication Clients",
            "Binary Logs",
            "Galera / PXC Cluster",
            "Channel 'a'",
            "Channel 'b'",
        )
    ]
    assert order == sorted(order)

    # each page of a tab is in the copy, line by line (the screen aligns the labels)
    def norm(text: str) -> set[str]:
        return {" ".join(line.split()) for line in text.split("\n") if line.strip()}

    copied = norm(copy)
    for channel in ("a", "b"):
        shown = norm(markup_to_plain(render_channel(info, channel)))
        lines = {line for line in shown if line.startswith(("IO thread:", "Auto-position:"))}
        assert len(lines) == 2 and lines <= copied
    general = norm(markup_to_plain(render_general(info)))
    assert general and {line for line in general if line.startswith("Channels")} <= copied
    assert copy.startswith("Replication\n\n")
