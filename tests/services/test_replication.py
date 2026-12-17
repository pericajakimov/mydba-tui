"""Tests for the replication service (verdict, trend, and fetch mapping)."""

from typing import Any

from mydba_tui.services.replication import (
    ClusterInfo,
    PrimaryInfo,
    ReplicaChannel,
    ReplicationClient,
    ReplicationInfo,
    compute_verdict,
    fetch_replication,
    lag_trend,
)


def _channel(**overrides: Any) -> ReplicaChannel:
    base: dict[str, Any] = {
        "channel": "",
        "io_running": "Yes",
        "sql_running": "Yes",
        "seconds_behind": 0,
        "source_host": "primary.example.com",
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


# --- Verdict ---


def test_verdict_healthy_replica() -> None:
    info = ReplicationInfo(channels=[_channel(seconds_behind=0)])
    v = compute_verdict(info)
    assert v.level == "healthy"
    assert "HEALTHY" in v.text


def test_verdict_lagging_replica() -> None:
    info = ReplicationInfo(channels=[_channel(seconds_behind=120)])
    v = compute_verdict(info)
    assert v.level == "warn"
    assert "LAGGING" in v.text and "120s" in v.text


def test_verdict_broken_sql_thread() -> None:
    info = ReplicationInfo(
        channels=[_channel(sql_running="No", last_sql_error="duplicate key", last_sql_errno="1062")]
    )
    v = compute_verdict(info)
    assert v.level == "error"
    assert "BROKEN" in v.text and "1062" in v.text


def test_verdict_primary() -> None:
    info = ReplicationInfo(
        primary=PrimaryInfo(), clients=[ReplicationClient(connection_id=7, host="r1")]
    )
    v = compute_verdict(info)
    assert v.level == "info"
    assert "PRIMARY" in v.text and "1 replication client" in v.text


def test_verdict_galera_synced() -> None:
    info = ReplicationInfo(
        cluster=ClusterInfo(enabled=True, local_state="Synced", cluster_size="3")
    )
    v = compute_verdict(info)
    assert v.level == "healthy"
    assert "GALERA" in v.text and "3 nodes" in v.text


def test_verdict_standalone() -> None:
    v = compute_verdict(ReplicationInfo())
    assert v.level == "info"
    assert "STANDALONE" in v.text


def test_broken_takes_priority_over_lag() -> None:
    """A broken thread outranks a lag warning."""
    info = ReplicationInfo(
        channels=[_channel(sql_running="No", seconds_behind=999, last_sql_error="boom")]
    )
    assert compute_verdict(info).level == "error"


# --- Lag trend ---


def test_lag_trend() -> None:
    assert lag_trend([]) == "—"
    assert lag_trend([5]) == "—"
    assert lag_trend([5, 10]) == "▲"
    assert lag_trend([10, 5]) == "▼"
    assert lag_trend([7, 7]) == "—"


# --- Fetch mapping (fake cursors) ---


class _FakeCursor:
    def __init__(self, script: dict[str, tuple[list[str], list[tuple[Any, ...]]]]) -> None:
        self._script = script
        self.description: list[Any] | None = None
        self._rows: list[tuple[Any, ...]] = []

    def execute(self, sql: str) -> None:
        # Match by keyword ignoring the /* mydba */ tag.
        for key, (cols, rows) in self._script.items():
            if key in sql:
                self.description = [(c,) for c in cols]
                self._rows = rows
                return
        self.description = None
        self._rows = []

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows

    def close(self) -> None:
        pass


class _FakeConnection:
    def __init__(self, script: dict[str, tuple[list[str], list[tuple[Any, ...]]]]) -> None:
        self._script = script

    def cursor(self, buffered: bool = False) -> _FakeCursor:
        return _FakeCursor(self._script)


def test_fetch_replica_channel() -> None:
    """A replica's SHOW REPLICA STATUS maps into a channel."""
    script = {
        "SHOW REPLICA STATUS": (
            [
                "Channel_Name",
                "Replica_IO_Running",
                "Replica_SQL_Running",
                "Seconds_Behind_Source",
                "Source_Host",
                "Source_Port",
                "Last_SQL_Error",
            ],
            [("", "Yes", "Yes", 5, "primary", "3306", "")],
        ),
    }
    info = fetch_replication(_FakeConnection(script))  # type: ignore[arg-type]
    assert info.is_replica
    ch = info.channels[0]
    assert ch.io_running == "Yes"
    assert ch.seconds_behind == 5
    assert ch.source_host == "primary"


def test_fetch_replica_relay_and_gtid() -> None:
    """Relay log details and GTID retrieved set map from SHOW REPLICA STATUS."""
    script = {
        "SHOW REPLICA STATUS": (
            [
                "Channel_Name",
                "Replica_IO_Running",
                "Replica_SQL_Running",
                "Seconds_Behind_Source",
                "Relay_Log_File",
                "Relay_Log_Pos",
                "Relay_Log_Space",
                "Retrieved_Gtid_Set",
            ],
            [("", "Yes", "Yes", 0, "relay.000007", "1024", 1048576, "uuid:1-100")],
        ),
    }
    info = fetch_replication(_FakeConnection(script))  # type: ignore[arg-type]
    ch = info.channels[0]
    assert ch.relay_log_file == "relay.000007"
    assert ch.relay_log_pos == "1024"
    assert ch.relay_log_space == 1048576
    assert ch.retrieved_gtid_set == "uuid:1-100"


def test_fetch_reads_old_column_names() -> None:
    """A server that answers SHOW SLAVE STATUS with the old names still shows its channel."""
    script = {
        "SHOW REPLICA STATUS": (
            [
                "Channel_Name",
                "Slave_IO_Running",
                "Slave_SQL_Running",
                "Seconds_Behind_Master",
                "Master_Host",
                "Master_Port",
                "Master_Log_File",
                "Read_Master_Log_Pos",
                "Relay_Master_Log_File",
                "Exec_Master_Log_Pos",
            ],
            [("", "Yes", "No", 7, "src.example", "3306", "bin.000001", "900", "bin.000001", "100")],
        ),
    }
    ch = fetch_replication(_FakeConnection(script)).channels[0]  # type: ignore[arg-type]
    assert (ch.io_running, ch.sql_running, ch.seconds_behind) == ("Yes", "No", 7)
    assert (ch.source_host, ch.source_port) == ("src.example", "3306")
    assert ch.unapplied_bytes == 800


def test_get_prefers_the_new_name() -> None:
    from mydba_tui.services.replication import _get

    row = {"Replica_IO_Running": "Yes", "Slave_IO_Running": "No"}
    assert _get(row, "Replica_IO_Running") == "Yes"
    assert _get({"Slave_IO_Running": "No"}, "Replica_IO_Running") == "No"
    assert _get({"replica_io_running": "Yes"}, "Replica_IO_Running") == "Yes"
    assert _get({}, "Replica_IO_Running") is None


def test_transaction_apply_seconds() -> None:
    from mydba_tui.services.replication import Transaction

    t = Transaction(gtid="u:1", start="2024-01-01 10:00:00.250000", end="2024-01-01 10:00:02")
    assert t.apply_seconds == 1.75
    assert Transaction(start="2024-01-01 10:00:00").apply_seconds is None
    assert Transaction(start="x", end="y").apply_seconds is None
    assert Transaction().empty and not t.empty


def test_unapplied_bytes_same_file() -> None:
    """Unapplied bytes = read pos - exec pos when both are on the same file."""
    ch = _channel(
        source_log_file="bin.000010",
        read_source_log_pos="5000",
        relay_source_log_file="bin.000010",
        exec_source_log_pos="1200",
    )
    assert ch.unapplied_bytes == 3800


def test_unapplied_bytes_spans_files_is_none() -> None:
    """When the applier trails onto an earlier file the gap can't be derived."""
    ch = _channel(
        source_log_file="bin.000010",
        read_source_log_pos="5000",
        relay_source_log_file="bin.000009",
        exec_source_log_pos="900",
    )
    assert ch.unapplied_bytes is None


def test_non_galera_skips_status_query() -> None:
    """On a non-Galera server the wsrep_* status query is never issued.

    SHOW GLOBAL STATUS is only needed for cluster counters, so a plain server
    (no wsrep provider) must not pay for it.
    """
    executed: list[str] = []

    class _RecordingCursor:
        description: list[Any] | None = None

        def execute(self, sql: str) -> None:
            executed.append(sql)
            # Only answer the variables query; everything else is empty.
            if "SHOW GLOBAL VARIABLES" in sql:
                self.description = [("Variable_name",), ("Value",)]
                self._rows: list[tuple[Any, ...]] = [("gtid_mode", "OFF"), ("wsrep_on", "OFF")]
            else:
                self.description = None
                self._rows = []

        def fetchall(self) -> list[tuple[Any, ...]]:
            return self._rows

        def close(self) -> None:
            pass

    class _RecordingConnection:
        def cursor(self, buffered: bool = False) -> _RecordingCursor:
            return _RecordingCursor()

    fetch_replication(_RecordingConnection())  # type: ignore[arg-type]

    assert any("SHOW GLOBAL VARIABLES" in s for s in executed)
    assert not any("SHOW GLOBAL STATUS" in s for s in executed)


def test_global_variables_and_status_are_batched() -> None:
    """GTID and cluster values come from single batched var/status queries."""
    script = {
        "SHOW GLOBAL VARIABLES": (
            ["Variable_name", "Value"],
            [
                ("gtid_mode", "ON"),
                ("gtid_executed", "uuid:1-500"),
                ("gtid_purged", "uuid:1-100"),
                ("wsrep_provider", "/usr/lib/galera/libgalera.so"),
                ("wsrep_on", "ON"),
                ("wsrep_cluster_name", "my_cluster"),
            ],
        ),
        "SHOW GLOBAL STATUS": (
            ["Variable_name", "Value"],
            [
                ("wsrep_cluster_size", "3"),
                ("wsrep_cluster_status", "Primary"),
                ("wsrep_local_state_comment", "Synced"),
                ("wsrep_flow_control_paused", "0.001"),
            ],
        ),
    }
    info = fetch_replication(_FakeConnection(script))  # type: ignore[arg-type]

    assert info.gtid.enabled
    assert info.gtid.executed == "uuid:1-500"
    assert info.gtid.purged == "uuid:1-100"

    assert info.cluster.enabled
    assert info.cluster.cluster_name == "my_cluster"
    assert info.cluster.cluster_size == "3"
    assert info.cluster.cluster_status == "Primary"
    assert info.cluster.local_state == "Synced"
    assert info.cluster.flow_control_paused == "0.001"


def test_fetch_binlog_row_image_and_metadata() -> None:
    """binlog_row_image and binlog_row_metadata map into PrimaryInfo.

    All global variables are read in one batched query, so the fake returns
    several name/value rows for the single SHOW GLOBAL VARIABLES statement.
    """
    script = {
        "SHOW BINARY LOG STATUS": (["File", "Position"], [("bin.000010", 4)]),
        "SHOW GLOBAL VARIABLES": (
            ["Variable_name", "Value"],
            [
                ("binlog_row_image", "MINIMAL"),
                ("binlog_row_metadata", "FULL"),
            ],
        ),
    }
    info = fetch_replication(_FakeConnection(script))  # type: ignore[arg-type]
    assert info.primary.binlog_row_image == "MINIMAL"
    assert info.primary.binlog_row_metadata == "FULL"


def test_fetch_standalone_empty() -> None:
    """No replication anywhere yields empty sections."""
    info = fetch_replication(_FakeConnection({}))  # type: ignore[arg-type]
    assert not info.is_replica
    assert not info.is_primary
    assert not info.cluster.enabled


def test_fetch_null_seconds_behind() -> None:
    """A NULL Seconds_Behind_Source maps to None (not replicating)."""
    script = {
        "SHOW REPLICA STATUS": (
            ["Channel_Name", "Replica_IO_Running", "Replica_SQL_Running", "Seconds_Behind_Source"],
            [("", "No", "No", None)],
        ),
    }
    info = fetch_replication(_FakeConnection(script))  # type: ignore[arg-type]
    assert info.channels[0].seconds_behind is None


# --- Error handling in the query helper -------------------------------------


class _ErrCursor:
    description = [("a",)]

    def __init__(self, exc: Exception | None) -> None:
        self._exc = exc

    def execute(self, sql: str) -> None:
        if self._exc is not None:
            raise self._exc

    def fetchall(self) -> list[tuple[int]]:
        return [(1,)]

    def close(self) -> None:
        pass


class _ErrConnection:
    def __init__(self, exc: Exception | None) -> None:
        self._exc = exc

    def cursor(self, buffered: bool = False) -> _ErrCursor:
        return _ErrCursor(self._exc)


def test_rows_as_dicts_success() -> None:
    from mydba_tui.services.replication import _rows_as_dicts

    assert _rows_as_dicts(_ErrConnection(None), "SHOW X", "t") == [{"a": 1}]  # type: ignore[arg-type]


def test_rows_as_dicts_probe_errors_are_swallowed() -> None:
    """Unsupported syntax (a fallback probe) still yields an empty list."""
    from mysql.connector import errors as me

    from mydba_tui.services.replication import _rows_as_dicts

    conn = _ErrConnection(me.ProgrammingError("syntax", errno=1064))
    assert _rows_as_dicts(conn, "SHOW BINARY LOG STATUS", "t") == []  # type: ignore[arg-type]


def test_rows_as_dicts_connection_lost_is_raised() -> None:
    import pytest
    from mysql.connector import errors as me

    from mydba_tui.services.replication import _rows_as_dicts

    conn = _ErrConnection(me.OperationalError("gone", errno=2006))
    with pytest.raises(me.OperationalError):
        _rows_as_dicts(conn, "SHOW X", "t")  # type: ignore[arg-type]


def test_rows_as_dicts_access_denied_optional_vs_required() -> None:
    import pytest
    from mysql.connector import errors as me

    from mydba_tui.services.replication import _rows_as_dicts

    denied = me.DatabaseError("denied", errno=1227)
    assert _rows_as_dicts(_ErrConnection(denied), "SHOW X", "t") == []  # type: ignore[arg-type]
    with pytest.raises(me.DatabaseError):
        _rows_as_dicts(_ErrConnection(denied), "SHOW X", "t", required=True)  # type: ignore[arg-type]


# --- Version-based statement forms (remote-connection-speed) ---


class _RecordingCursor:
    """Records each statement; rejects those in ``reject`` with a syntax error."""

    def __init__(self, sent: list[str], reject: set[str]) -> None:
        self._sent = sent
        self._reject = reject
        self.description: list[Any] | None = None

    def execute(self, sql: str) -> None:
        from mysql.connector import errors

        text = sql.replace("/* mydba */", "").strip()
        self._sent.append(text)
        self.description = None
        for bad in self._reject:
            if text.startswith(bad):
                raise errors.ProgrammingError(msg="syntax", errno=1064)

    def fetchall(self) -> list[tuple[Any, ...]]:
        return []

    def close(self) -> None:
        pass


class _RecordingConnection:
    def __init__(self, reject: set[str] | None = None) -> None:
        self.sent: list[str] = []
        self._reject = reject or set()

    def cursor(self, buffered: bool = False) -> _RecordingCursor:
        return _RecordingCursor(self.sent, self._reject)


def _forms(sent: list[str]) -> list[str]:
    return [s for s in sent if s.startswith("SHOW") and "VARIABLES" not in s]


def test_known_version_sends_one_binlog_status_statement() -> None:
    """A known 8.4 server gets BINARY LOG STATUS only, never MASTER STATUS."""
    from mydba_tui.server import ServerInfo

    conn = _RecordingConnection()
    fetch_replication(conn, ServerInfo(version="8.4.10", vendor="oracle"))  # type: ignore[arg-type]
    forms = _forms(conn.sent)
    assert forms.count("SHOW BINARY LOG STATUS") == 1
    assert "SHOW MASTER STATUS" not in forms
    assert "SHOW SLAVE STATUS" not in forms
    assert "SHOW REPLICA STATUS" in forms


def test_old_version_sends_master_and_slave_forms() -> None:
    from mydba_tui.server import ServerInfo

    conn = _RecordingConnection()
    fetch_replication(conn, ServerInfo(version="8.0.21", vendor="oracle"))  # type: ignore[arg-type]
    forms = _forms(conn.sent)
    assert "SHOW SLAVE STATUS" in forms
    assert "SHOW MASTER STATUS" in forms
    assert "SHOW BINARY LOG STATUS" not in forms
    assert "SHOW REPLICA STATUS" not in forms


def test_known_version_never_retries_on_syntax_error() -> None:
    """A rejected statement of a known version is not repeated in another form."""
    from mydba_tui.server import ServerInfo

    conn = _RecordingConnection(reject={"SHOW BINARY LOG STATUS"})
    fetch_replication(conn, ServerInfo(version="8.4.10", vendor="oracle"))  # type: ignore[arg-type]
    assert "SHOW MASTER STATUS" not in conn.sent


def test_guessed_version_retries_once_in_the_old_form() -> None:
    """With an unreadable version a syntax error repeats the read once, old form."""
    conn = _RecordingConnection(reject={"SHOW REPLICA STATUS"})
    fetch_replication(conn)  # type: ignore[arg-type]
    forms = _forms(conn.sent)
    assert forms.count("SHOW REPLICA STATUS") == 1
    assert forms.count("SHOW SLAVE STATUS") == 1


def test_scope_and_variables_arguments_are_gone() -> None:
    """The Monitoring tick no longer calls the reader: it has one caller, the tab."""
    import inspect

    params = inspect.signature(fetch_replication).parameters
    assert "scope" not in params and "variables" not in params


# --- Channel detail from performance_schema (replication-channels) ---------


class _SqlCursor:
    """A cursor that answers by a keyword of the statement and can raise for one."""

    def __init__(self, conn: "_SqlConnection") -> None:
        self._conn = conn
        self.description: list[Any] | None = None
        self._rows: list[tuple[Any, ...]] = []

    def execute(self, sql: str) -> None:
        self._conn.sent.append(sql)
        self.description = None
        self._rows = []
        for key, exc in self._conn.errors.items():
            if key in sql:
                raise exc
        for key, (cols, rows) in self._conn.script.items():
            if key in sql:
                self.description = [(c,) for c in cols]
                self._rows = rows
                return

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows

    def close(self) -> None:
        pass


class _SqlConnection:
    def __init__(
        self,
        script: dict[str, tuple[list[str], list[tuple[Any, ...]]]],
        errors: dict[str, Exception] | None = None,
    ) -> None:
        self.script = script
        self.errors = errors or {}
        self.sent: list[str] = []

    def cursor(self, buffered: bool = False) -> _SqlCursor:
        return _SqlCursor(self)

    def count(self, keyword: str) -> int:
        return sum(1 for s in self.sent if keyword in s)


_STATUS_COLS = [
    "Channel_Name",
    "Replica_IO_Running",
    "Replica_SQL_Running",
    "Seconds_Behind_Source",
    "Source_Host",
    "Source_Port",
    "Source_UUID",
    "SQL_Delay",
    "SQL_Remaining_Delay",
    "Replicate_Do_DB",
]
_CHANNEL_KEY = "replication_connection_configuration"
_WORKER_KEY = "replication_applier_status_by_worker"
_FILTER_KEY = "replication_applier_filters"


def _status_row(name: str, lag: int | None = 0, do_db: str = "") -> tuple[Any, ...]:
    return (
        name,
        "Yes",
        "Yes",
        lag,
        f"{name or 'main'}.example",
        "3306",
        "uuid-" + name,
        0,
        None,
        do_db,
    )


def _channel_row(name: str, **over: Any) -> tuple[Any, ...]:
    """A row of replication_channels.sql: 33 columns, by position."""
    from mydba_tui.services.replication import _CHANNEL_COLUMNS

    base: dict[str, Any] = dict.fromkeys(_CHANNEL_COLUMNS)
    base.update(
        channel_name=name,
        host=f"{name or 'main'}.example",
        port=3306,
        user="repl",
        ssl_allowed="YES",
        tls_version="TLSv1.2,TLSv1.3",
        compression_algorithm="uncompressed",
        gtid_only="0",
        heartbeat_interval=30.000,
        connect_retry_interval=60,
        connect_retry_count=10,
        conn_state="ON",
        received_heartbeats=12,
        applier_state="ON",
        coordinator_state="ON",
        last_queued_trx="uuid-1:99",
        last_queued_end_queue="2024-01-01 10:00:05",
        desired_delay=0,
    )
    base.update(over)
    return tuple(base.values())


def _worker_row(channel: str, worker: int, **over: Any) -> tuple[Any, ...]:
    from mydba_tui.services.replication import _WORKER_COLUMNS

    base: dict[str, Any] = dict.fromkeys(_WORKER_COLUMNS, "")
    base.update(channel_name=channel, worker_id=worker, state="ON", error_number=0)
    base.update(over)
    return tuple(base.values())


def _script(
    channels: list[str],
    workers: list[tuple[Any, ...]] | None = None,
    **extra_rows: Any,
) -> dict[str, tuple[list[str], list[tuple[Any, ...]]]]:
    return {
        "SHOW REPLICA STATUS": (_STATUS_COLS, [_status_row(n, **extra_rows) for n in channels]),
        _CHANNEL_KEY: ([], [_channel_row(n) for n in channels]),
        _WORKER_KEY: ([], workers or []),
    }


def test_channel_columns_match_the_sql_files() -> None:
    """The names used to read a row are as many as the columns of the statements."""
    from mydba_tui.services.replication import (
        _CHANNEL_COLUMNS,
        _FILTER_COLUMNS,
        _WORKER_COLUMNS,
    )
    from mydba_tui.services.sql_loader import load_sql

    assert len(_CHANNEL_COLUMNS) == 33 and len(set(_CHANNEL_COLUMNS)) == 33
    assert len(_WORKER_COLUMNS) == 13 and len(_FILTER_COLUMNS) == 6
    for name in ("replication_channels", "replication_channels_legacy"):
        assert "performance_schema" in load_sql(f"admin/{name}.sql")


def test_two_channels_are_merged_by_name() -> None:
    script = _script(["a", "b"])
    conn = _SqlConnection(script)
    info = fetch_replication(conn)  # type: ignore[arg-type]
    assert [c.channel for c in info.channels] == ["a", "b"]
    a = info.channels[0]
    assert info.channel_detail
    assert (a.source_user, a.tls_version, a.compression_algorithm) == (
        "repl",
        "TLSv1.2,TLSv1.3",
        "uncompressed",
    )
    assert a.heartbeat_interval == "30" and a.connect_retry == "60" and a.retry_count == "10"
    assert a.conn_state == "ON" and a.received_heartbeats == 12
    assert a.last_queued is not None and a.last_queued.gtid == "uuid-1:99"
    assert a.source_uuid == "uuid-a"  # the status row wins
    assert conn.count(_CHANNEL_KEY) == 1 and conn.count(_WORKER_KEY) == 1
    assert conn.count(_FILTER_KEY) == 0  # no Replicate_* value, no statement


def test_no_channel_sends_no_detail_statement() -> None:
    conn = _SqlConnection({})
    info = fetch_replication(conn)  # type: ignore[arg-type]
    assert info.channels == [] and info.channel_detail
    assert conn.count(_CHANNEL_KEY) == 0 and conn.count(_WORKER_KEY) == 0


def test_null_lag_stays_none_with_detail() -> None:
    info = fetch_replication(_SqlConnection(_script(["a"], lag=None)))  # type: ignore[arg-type]
    assert info.channels[0].seconds_behind is None


def test_workers_errors_and_busy_first_and_at_most_eight() -> None:
    workers = [_worker_row("a", n) for n in range(1, 11)]
    workers[8] = _worker_row("a", 9, applying="uuid-1:5", applying_start="2024-01-01 10:00:00")
    workers[9] = _worker_row(
        "a", 10, error_number=1062, error_message="Duplicate entry", state="OFF"
    )
    ch = fetch_replication(_SqlConnection(_script(["a"], workers))).channels[0]  # type: ignore[arg-type]
    assert ch.workers_total == 10 and ch.workers_busy == 1 and ch.busy_workers == 1
    assert len(ch.workers) == 8
    assert [w.worker_id for w in ch.workers[:2]] == ["10", "9"]
    assert ch.workers[0].has_error and ch.workers[1].busy
    assert ch.workers[2].worker_id == "1"


def test_workers_of_each_channel_are_counted_apart() -> None:
    workers = [_worker_row("a", 1), _worker_row("b", 1, applying="u:1"), _worker_row("b", 2)]
    info = fetch_replication(_SqlConnection(_script(["a", "b"], workers)))  # type: ignore[arg-type]
    a, b = info.channels
    assert (a.workers_total, a.workers_busy) == (1, 0)
    assert (b.workers_total, b.workers_busy) == (2, 1)


def test_filters_statement_only_with_a_replicate_value() -> None:
    script = _script(["a"], do_db="sales")
    script[_FILTER_KEY] = (
        [],
        [("a", "REPLICATE_DO_DB", "sales", "STARTUP_OPTIONS", "2024-01-01 10:00:00", 3)],
    )
    conn = _SqlConnection(script)
    ch = fetch_replication(conn).channels[0]  # type: ignore[arg-type]
    assert conn.count(_FILTER_KEY) == 1
    assert ch.replicate_columns == {"Replicate_Do_DB": "sales"}
    assert ch.filters[0].name == "REPLICATE_DO_DB" and ch.filters[0].counter == 3


def test_delay_comes_from_the_status_row_then_the_applier_tables() -> None:
    script = _script(["a"])
    script["SHOW REPLICA STATUS"] = (
        _STATUS_COLS,
        [("a", "Yes", "Yes", 0, "h", "3306", "u", 3600, 120, "")],
    )
    ch = fetch_replication(_SqlConnection(script)).channels[0]  # type: ignore[arg-type]
    assert (ch.sql_delay, ch.sql_remaining_delay) == (3600, 120)
    # a status row without the columns is filled from performance_schema
    script["SHOW REPLICA STATUS"] = (
        ["Channel_Name", "Replica_IO_Running", "Replica_SQL_Running"],
        [("a", "Yes", "Yes")],
    )
    script[_CHANNEL_KEY] = ([], [_channel_row("a", desired_delay=600, remaining_delay=30)])
    ch = fetch_replication(_SqlConnection(script)).channels[0]  # type: ignore[arg-type]
    assert (ch.sql_delay, ch.sql_remaining_delay) == (600, 30)


def test_missing_table_uses_the_legacy_form_and_remembers_it() -> None:
    from mysql.connector import errors as me

    from mydba_tui.services.replication import ReplicationFeatures

    script = _script(["a"])
    conn = _SqlConnection(script)
    features = ReplicationFeatures()
    # only the 8.0 form fails: the legacy form has NULL for tls_version
    original = _SqlCursor.execute

    def execute(self: _SqlCursor, sql: str) -> None:
        if _CHANNEL_KEY in sql and "NULL AS tls_version" not in sql:
            self._conn.sent.append(sql)
            raise me.ProgrammingError("Unknown column", errno=1054)
        original(self, sql)

    _SqlCursor.execute = execute  # type: ignore[method-assign]
    try:
        info = fetch_replication(conn, features=features)  # type: ignore[arg-type]
        assert features.legacy_channels and not features.no_channel_detail
        assert info.channel_detail
        assert conn.count(_CHANNEL_KEY) == 2
        fetch_replication(conn, features=features)  # type: ignore[arg-type]
        assert conn.count(_CHANNEL_KEY) == 3  # the second load sends only the legacy form
    finally:
        _SqlCursor.execute = original  # type: ignore[method-assign]


def test_no_detail_on_this_server_when_both_forms_fail() -> None:
    from mysql.connector import errors as me

    from mydba_tui.services.replication import ReplicationFeatures

    conn = _SqlConnection(
        _script(["a"]), errors={_CHANNEL_KEY: me.ProgrammingError("no table", errno=1146)}
    )
    features = ReplicationFeatures()
    info = fetch_replication(conn, features=features)  # type: ignore[arg-type]
    assert not info.channel_detail and features.no_channel_detail
    assert info.channels[0].source_host == "a.example"  # the status row still shows
    assert conn.count(_CHANNEL_KEY) == 2
    fetch_replication(conn, features=features)  # type: ignore[arg-type]
    assert conn.count(_CHANNEL_KEY) == 2  # not asked again


def test_access_error_on_detail_hides_only_its_part() -> None:
    from mysql.connector import errors as me

    conn = _SqlConnection(
        _script(["a"]), errors={_WORKER_KEY: me.DatabaseError("denied", errno=1227)}
    )
    info = fetch_replication(conn)  # type: ignore[arg-type]
    assert info.channels[0].workers == [] and info.channel_detail
    assert info.channels[0].conn_state == "ON"


def test_lost_connection_in_detail_is_raised() -> None:
    import pytest
    from mysql.connector import errors as me

    conn = _SqlConnection(
        _script(["a"]), errors={_WORKER_KEY: me.OperationalError("x", errno=2006)}
    )
    with pytest.raises(me.OperationalError):
        fetch_replication(conn)  # type: ignore[arg-type]


def test_old_busy_workers_statement_is_gone() -> None:
    conn = _SqlConnection(_script(["a"]))
    fetch_replication(conn)  # type: ignore[arg-type]
    assert not any("COUNT(*) AS busy" in s for s in conn.sent)


# --- Statement counts per load (design section 3) ---


def test_statement_count_replica_with_two_channels_and_no_client() -> None:
    """Variables, status, channels, workers, binlog status, binlogs, clients = 7."""
    conn = _SqlConnection(_script(["a", "b"]))
    fetch_replication(conn)  # type: ignore[arg-type]
    assert len(conn.sent) == 7
    assert conn.count("replication_clients") == 0 and conn.count("performance_schema.threads") == 1


def test_statement_count_primary_with_a_client() -> None:
    """Variables, status, binlog status, binlogs, clients, client status, replicas = 7."""
    script = {
        "performance_schema.threads": ([], [(5, 105, "cdc", "10.0.0.9", "Binlog Dump", 3, "", "")]),
        "status_by_thread": ([], [(105, "Ssl_version", "TLSv1.3")]),
        "SHOW REPLICAS": (["Server_Id", "Host"], []),
    }
    conn = _SqlConnection(script)
    info = fetch_replication(conn)  # type: ignore[arg-type]
    assert len(conn.sent) == 7
    assert info.is_primary and info.clients[0].encrypted is True


def test_statement_count_standalone() -> None:
    """Variables, status, binlog status, binlogs, clients = 5; no SHOW REPLICAS."""
    conn = _SqlConnection({})
    fetch_replication(conn)  # type: ignore[arg-type]
    assert len(conn.sent) == 5
    assert conn.count("SHOW REPLICAS") == 0
