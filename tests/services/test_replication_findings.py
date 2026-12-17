"""Replication findings and the verdict with several channels."""

from __future__ import annotations

from typing import Any

from mydba_tui.services.replication import (
    ClusterInfo,
    ReplicaChannel,
    ReplicationClient,
    ReplicationInfo,
    WorkerStatus,
)
from mydba_tui.services.replication_findings import (
    BACKLOG_WARN_BYTES,
    FINDINGS_PER_KIND,
    LAG_WARN_SECONDS,
    RELAY_SPACE_WARN_BYTES,
    compute_findings,
    compute_verdict,
    limit_findings,
)


def _channel(**overrides: Any) -> ReplicaChannel:
    base: dict[str, Any] = {
        "channel": "",
        "io_running": "Yes",
        "sql_running": "Yes",
        "seconds_behind": 0,
        "source_host": "source.example",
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


def _info(*channels: ReplicaChannel, **kw: Any) -> ReplicationInfo:
    return ReplicationInfo(channels=list(channels), **kw)


def _kinds(info: ReplicationInfo) -> list[tuple[str, str, str]]:
    return [(f.level, f.kind, f.subject) for f in compute_findings(info)]


def test_constants_are_the_proposed_limits() -> None:
    assert LAG_WARN_SECONDS == 30
    assert BACKLOG_WARN_BYTES == 512 * 1024**2
    assert RELAY_SPACE_WARN_BYTES == 4 * 1024**3
    assert FINDINGS_PER_KIND == 20


def test_healthy_channel_has_no_finding() -> None:
    assert compute_findings(_info(_channel(channel="a"))) == []


def test_stopped_threads_name_the_channel_and_the_thread() -> None:
    info = _info(_channel(channel="a", io_running="No"), _channel(channel="b", sql_running="No"))
    found = compute_findings(info)
    assert [(f.subject, f.kind) for f in found] == [("a", "stopped"), ("b", "stopped")]
    assert "IO thread" in found[0].text and "SQL thread" in found[1].text


def test_io_connecting_is_told_apart() -> None:
    (f,) = compute_findings(_info(_channel(channel="a", io_running="Connecting")))
    assert "connecting" in f.text


def test_errors_name_errno_message_worker_and_time() -> None:
    worker = WorkerStatus(
        worker_id="2",
        state="OFF",
        error_number="1062",
        error_message="Duplicate entry",
        error_timestamp="2024-01-01 10:00:00",
    )
    ch = _channel(
        channel="a",
        sql_running="No",
        last_sql_error="Coordinator stopped",
        last_sql_errno="1756",
        last_io_error="Lost connection",
        last_io_errno="2013",
        workers=[worker],
    )
    errors = [f for f in compute_findings(_info(ch)) if f.kind == "error"]
    # the worker's error comes before the channel's SQL error
    assert errors[0].text.startswith("worker 2 error 1062: Duplicate entry")
    assert "2024-01-01 10:00:00" in errors[0].text
    assert errors[1].text.startswith("SQL error 1756")
    assert errors[2].text.startswith("IO error 2013")


def test_lagging_at_the_limit_and_not_below() -> None:
    assert not _kinds(_info(_channel(channel="a", seconds_behind=LAG_WARN_SECONDS - 1)))
    (f,) = compute_findings(_info(_channel(channel="a", seconds_behind=LAG_WARN_SECONDS)))
    assert (f.level, f.kind) == ("warn", "lagging") and "30s behind" in f.text


def test_delayed_channel_inside_its_delay_is_only_information() -> None:
    ch = _channel(channel="d", seconds_behind=3605, sql_delay=3600, sql_remaining_delay=0)
    (f,) = compute_findings(_info(ch))
    assert (f.level, f.kind) == ("info", "delayed")
    assert "delayed by 3600s" in f.text and "0s remaining" in f.text


def test_delayed_channel_beyond_its_delay_is_lagging() -> None:
    ch = _channel(channel="d", seconds_behind=3600 + LAG_WARN_SECONDS, sql_delay=3600)
    kinds = [f.kind for f in compute_findings(_info(ch))]
    assert kinds == ["lagging", "delayed"]
    assert "beyond its delay of 3600s" in compute_findings(_info(ch))[0].text


def test_lag_unknown_when_both_threads_run() -> None:
    (f,) = compute_findings(_info(_channel(channel="a", seconds_behind=None)))
    assert (f.level, f.kind) == ("warn", "lag_unknown")
    # with a stopped thread the lag is NULL by nature: only the stopped thread is named
    stopped = compute_findings(_info(_channel(sql_running="No", seconds_behind=None)))
    assert [f.kind for f in stopped] == ["stopped"]


def test_backlog_and_relay_space() -> None:
    ch = _channel(
        channel="a",
        read_source_log_pos=str(BACKLOG_WARN_BYTES + 100),
        exec_source_log_pos="100",
        relay_log_space=RELAY_SPACE_WARN_BYTES,
    )
    kinds = [f.kind for f in compute_findings(_info(ch))]
    assert kinds == ["backlog", "relay_space"]
    small = _channel(read_source_log_pos=str(BACKLOG_WARN_BYTES + 99), exec_source_log_pos="100")
    assert compute_findings(_info(small)) == []


def test_default_channel_is_named_default() -> None:
    (f,) = compute_findings(_info(_channel(channel="", io_running="No")))
    assert f.subject == "(default)"


def _client(host: str, **kw: Any) -> ReplicationClient:
    return ReplicationClient(connection_id=1, user="cdc", host=host, **kw)


def test_remote_client_without_encryption_or_compression() -> None:
    clients = [_client("10.0.0.9", encrypted=False, compressed=False)]
    found = compute_findings(ReplicationInfo(clients=clients))
    assert [(f.level, f.kind) for f in found] == [
        ("info", "client_plain"),
        ("info", "client_uncompressed"),
    ]
    # the account is the whole line; the group title says what is the case
    assert (found[0].subject, found[0].text) == ("cdc@10.0.0.9", "")


def test_local_clients_are_never_flagged() -> None:
    for host in ("socket", "localhost", "127.0.0.1", "::1", "LOCALHOST"):
        clients = [_client(host, encrypted=False, compressed=False)]
        assert compute_findings(ReplicationInfo(clients=clients)) == []


def test_unknown_encryption_and_compression_are_never_flagged() -> None:
    clients = [_client("10.0.0.9", encrypted=None, compressed=None)]
    assert compute_findings(ReplicationInfo(clients=clients)) == []
    ok = [_client("10.0.0.9", encrypted=True, compressed=True)]
    assert compute_findings(ReplicationInfo(clients=ok)) == []


def test_order_is_errors_then_warnings_then_information() -> None:
    info = _info(
        _channel(channel="a", sql_delay=60, seconds_behind=10, sql_remaining_delay=50),
        _channel(channel="b", seconds_behind=99),
        _channel(channel="c", io_running="No"),
    )
    info.clients = [_client("10.0.0.9", encrypted=False)]
    assert [f.level for f in compute_findings(info)] == ["error", "warn", "info", "info"]
    assert [f.subject for f in compute_findings(info)][:3] == ["c", "b", "a"]


def test_the_list_is_cut_at_twenty_per_kind() -> None:
    channels = [_channel(channel=f"c{n:02d}", io_running="No") for n in range(25)]
    channels += [_channel(channel="late", seconds_behind=500)]
    listed, cut = limit_findings(compute_findings(_info(*channels)))
    assert sum(1 for f in listed if f.kind == "stopped") == 20
    assert cut == {"stopped": 5}
    assert any(f.kind == "lagging" for f in listed)


# --- Verdict ---


def test_verdict_single_channel_wording_is_unchanged() -> None:
    assert compute_verdict(_info(_channel())).text == "HEALTHY — 1 channel running, 0s behind"
    lagging = compute_verdict(_info(_channel(seconds_behind=120)))
    assert (lagging.level, lagging.text) == ("warn", "LAGGING — 120s behind source")
    unknown = compute_verdict(_info(_channel(seconds_behind=None)))
    assert unknown.text == "HEALTHY — 1 channel running, lag unknown"
    broken = compute_verdict(
        _info(_channel(sql_running="No", last_sql_error="duplicate", last_sql_errno="1062"))
    )
    assert (broken.level, broken.text) == ("error", "BROKEN — replica: 1062 duplicate")


def test_verdict_several_channels_healthy_names_the_worst_lag() -> None:
    v = compute_verdict(
        _info(_channel(channel="a", seconds_behind=1), _channel(channel="b", seconds_behind=3))
    )
    assert (v.level, v.text) == ("healthy", "HEALTHY — 2 channels running, worst lag 3s")


def test_verdict_several_channels_lagging_names_the_worst() -> None:
    info = _info(
        _channel(channel="a", seconds_behind=40),
        _channel(channel="b", seconds_behind=90),
        _channel(channel="c", seconds_behind=0),
    )
    v = compute_verdict(info)
    assert v.level == "warn"
    assert v.text == "LAGGING — channel 'b' 90s behind source (+1 more lagging)"


def test_verdict_several_channels_broken_counts_the_others() -> None:
    info = _info(
        _channel(channel="a", seconds_behind=500),
        _channel(channel="b", sql_running="No", last_sql_error="boom", last_sql_errno="1062"),
        _channel(channel="c", io_running="No"),
    )
    v = compute_verdict(info)
    assert (v.level, v.text) == ("error", "BROKEN — channel 'b': 1062 boom (+1 more broken)")


def test_verdict_worker_error_makes_the_channel_broken() -> None:
    worker = WorkerStatus(worker_id="1", error_number="1062", error_message="Duplicate entry")
    v = compute_verdict(_info(_channel(channel="a", workers=[worker])))
    assert v.level == "error" and "1062 Duplicate entry" in v.text


def test_verdict_delayed_channel_counts_as_healthy() -> None:
    delayed = _channel(channel="d", seconds_behind=3600, sql_delay=3600)
    v = compute_verdict(_info(delayed, _channel(channel="a", seconds_behind=2)))
    assert (v.level, v.text) == ("healthy", "HEALTHY — 2 channels running, worst lag 2s")


def test_verdict_primary_counts_clients() -> None:
    info = ReplicationInfo(clients=[_client("h1"), _client("h2")])
    assert compute_verdict(info).text == "PRIMARY — 2 replication clients"
    one = ReplicationInfo(clients=[_client("h1")])
    assert compute_verdict(one).text == "PRIMARY — 1 replication client"


def test_verdict_galera_and_standalone() -> None:
    galera = ReplicationInfo(
        cluster=ClusterInfo(enabled=True, local_state="Synced", cluster_size="3")
    )
    assert compute_verdict(galera).text == "GALERA — Synced (3 nodes)"
    assert compute_verdict(ReplicationInfo()).text == "STANDALONE — no replication configured"
