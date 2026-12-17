"""
Replication service.

Gathers a unified, read-only view of replication for the Administration
Replication tab: replica channels (``SHOW REPLICA STATUS`` plus the
performance_schema tables for connection, applier and workers), the binary log
state, the clients that read the binary log (``services/replication_clients.py``),
GTID state, and Galera/wsrep cluster state. A server may be several of these at
once (e.g. a PXC node that is also an async replica), so each part is filled only
when it applies.

All SQL is tagged and written to the SQL log. Optional reads are best-effort: a
missing privilege or unsupported feature yields empty data. A lost connection,
and an access error on the main ``SHOW REPLICA STATUS`` read, are raised so the
view can say so instead of showing "no replication".
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from mysql.connector import errors as mysql_errors

from mydba_tui.logging import log_error, log_sql
from mydba_tui.server.syntax import ReplicationSyntax, replication_syntax
from mydba_tui.services.errors import DbError, ErrorCategory, classify
from mydba_tui.services.sql_loader import load_sql, tag_sql

if TYPE_CHECKING:
    from mysql.connector.abstracts import MySQLConnectionAbstract
    from mysql.connector.pooling import PooledMySQLConnection

    from mydba_tui.server import ServerInfo

_log = logging.getLogger("mydba.replication")

# errno of a server that lacks a column or a table (MySQL 5.7, MariaDB).
_ERR_UNKNOWN_COLUMN = 1054
_ERR_NO_SUCH_TABLE = 1146

MAX_WORKERS_SHOWN = 8
"""Applier workers kept per channel for the page (errors first, then the busy ones)."""


def _str(val: Any) -> str:
    """Coerce a possibly-None/bytes value to a display string."""
    if val is None:
        return ""
    if isinstance(val, (bytes, bytearray)):
        try:
            return val.decode("utf-8", "replace")
        except Exception:
            return str(val)
    return str(val)


def _int_or_none(val: Any) -> int | None:
    """Coerce to int, or None if not a number (e.g. NULL Seconds_Behind)."""
    if val is None or val == "":
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None


def _ts(val: Any) -> str:
    """A timestamp as text (``2024-01-01 10:00:00.5``); empty for NULL or a zero date."""
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.isoformat(sep=" ")
    text = _str(val).strip()
    return "" if text.startswith("0000-00-00") else text


def _num_text(val: Any) -> str:
    """A number as short text (``30`` for ``30.000``); empty for NULL."""
    if val is None or val == "":
        return ""
    try:
        return f"{float(val):g}"
    except (TypeError, ValueError):
        return _str(val)


def _moment(value: str) -> datetime | None:
    """A datetime from a timestamp text, or None when it is empty or not a time."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


@dataclass(slots=True)
class Transaction:
    """A transaction seen by a channel, with its timestamps (all text, empty when not set).

    Attributes:
        gtid: The GTID (empty without GTID).
        original_commit: Commit time on the server where it first ran.
        immediate_commit: Commit time on the immediate source.
        start: Time the applier started to apply it.
        end: Time the applier (or the queue, for a queued transaction) finished.
    """

    gtid: str = ""
    original_commit: str = ""
    immediate_commit: str = ""
    start: str = ""
    end: str = ""

    @property
    def apply_seconds(self) -> float | None:
        """Seconds between the start and the end of applying, or None when unknown."""
        begin, finish = _moment(self.start), _moment(self.end)
        if begin is None or finish is None:
            return None
        return max((finish - begin).total_seconds(), 0.0)

    @property
    def commit_to_end_seconds(self) -> float | None:
        """Seconds from the commit on the originating server to the end, or None.

        None when a time is missing, or when the result is negative (the clocks of the
        two servers differ), so the page never shows a time that cannot be true.
        """
        committed, finish = _moment(self.original_commit), _moment(self.end)
        if committed is None or finish is None:
            return None
        seconds = (finish - committed).total_seconds()
        return seconds if seconds >= 0 else None

    @property
    def empty(self) -> bool:
        """True when nothing is known about the transaction."""
        return not (
            self.gtid or self.original_commit or self.immediate_commit or self.start or self.end
        )


@dataclass(slots=True)
class WorkerStatus:
    """One applier worker (performance_schema.replication_applier_status_by_worker)."""

    worker_id: str
    state: str = ""
    error_number: str = ""
    error_message: str = ""
    error_timestamp: str = ""
    last_applied: Transaction = field(default_factory=Transaction)
    applying: Transaction = field(default_factory=Transaction)

    @property
    def has_error(self) -> bool:
        """True when the worker has an error."""
        return bool(self.error_message.strip()) or self.error_number not in ("", "0")

    @property
    def busy(self) -> bool:
        """True when the worker is applying a transaction."""
        return bool(self.applying.gtid)


@dataclass(slots=True)
class FilterRule:
    """A replication filter of a channel (performance_schema.replication_applier_filters)."""

    name: str
    rule: str
    configured_by: str = ""
    active_since: str = ""
    counter: int = 0


@dataclass(slots=True)
class ReplicationClient:
    """A connection that reads this server's binary log (a dump thread).

    ``None`` in ``encrypted``, ``compressed`` and ``bytes_sent`` means not known.

    Attributes:
        connection_id: Process list id.
        user: Account name.
        host: Host as the server reports it (``socket`` for a socket connection).
        command: ``Binlog Dump`` or ``Binlog Dump GTID``.
        kind: ``GTID`` or ``position``.
        state: Thread state text.
        seconds_open: Seconds the connection has been open.
        connection_type: ``CONNECTION_TYPE`` of the thread.
        encrypted: Whether ``Ssl_version`` was not empty.
        tls_version: ``Ssl_version`` (``TLSv1.3``).
        cipher: ``Ssl_cipher``.
        compressed: Whether the connection is compressed.
        compression_algorithm: ``zlib`` or ``zstd`` (empty when not reported).
        bytes_sent: ``Bytes_sent`` of the connection.
        bytes_per_second: Rate between two loads.
        server_id: server_id of the matching MySQL replica ('' when no match).
        replica_uuid: UUID of the matching MySQL replica.
    """

    connection_id: int
    user: str = ""
    host: str = ""
    command: str = ""
    kind: str = "position"
    state: str = ""
    seconds_open: int | None = None
    connection_type: str = ""
    encrypted: bool | None = None
    tls_version: str = ""
    cipher: str = ""
    compressed: bool | None = None
    compression_algorithm: str = ""
    bytes_sent: int | None = None
    bytes_per_second: float | None = None
    server_id: str = ""
    replica_uuid: str = ""

    @property
    def is_replica(self) -> bool:
        """True when the client matched a registered MySQL replica."""
        return bool(self.server_id or self.replica_uuid)


@dataclass(slots=True)
class ReplicationFeatures:
    """What the server cannot do, learned from a failed statement.

    Held by the view for one connection set and passed to every load, so a server that
    lacks a feature is asked once.

    Attributes:
        legacy_channels: The channel statement needs the form without the MySQL 8.0 columns.
        no_channel_detail: Neither form of the channel statement works.
        no_client_status: ``status_by_thread`` cannot be read.
    """

    legacy_channels: bool = False
    no_channel_detail: bool = False
    no_client_status: bool = False


@dataclass(slots=True)
class ReplicaChannel:
    """One replication channel's status (from SHOW REPLICA STATUS).

    Attributes:
        channel: Channel name ('' for the default channel).
        io_running: Replica_IO_Running value (Yes/No/Connecting).
        sql_running: Replica_SQL_Running value (Yes/No).
        seconds_behind: Seconds_Behind_Source (None when NULL / not replicating).
        source_host: Source host.
        source_port: Source port.
        source_log_file: Source binlog file the IO thread is reading.
        read_source_log_pos: Position read from the source binlog.
        relay_source_log_file: Source binlog file the SQL thread has applied.
        exec_source_log_pos: Source binlog position the SQL thread has applied.
        relay_log_file: Current relay log file.
        relay_log_pos: Current relay log position.
        relay_log_space: Total size of all relay logs, in bytes.
        retrieved_gtid_set: GTIDs received.
        executed_gtid_set: GTIDs executed.
        auto_position: Whether GTID auto-positioning is on.
        parallel_workers: Configured parallel applier workers (0 = single-thread).
        parallel_type: Parallel applier type (e.g. LOGICAL_CLOCK).
        busy_workers: Applier workers currently applying a transaction.
        last_io_error: Last IO thread error (empty if none).
        last_sql_error: Last SQL thread error (empty if none).
        last_io_errno: Last IO thread errno.
        last_sql_errno: Last SQL thread errno.
        source_uuid: UUID of the source server.
        source_server_id: server_id of the source.
        source_user: User the IO thread connects as.
        heartbeat_interval: Heartbeat interval in seconds ('' when not read).
        connect_retry: Seconds between connection retries.
        retry_count: Maximum number of connection retries.
        ssl_allowed: Whether the connection may use SSL (YES/NO/IGNORED).
        ssl_cipher: SSL cipher configured for the connection.
        tls_version: TLS versions the connection may use.
        compression_algorithm: Compression algorithms configured for the connection.
        gtid_only: Whether the channel is GTID only (MySQL 8.0.27 and later).
        conn_state: Service state of the connection (ON/OFF/CONNECTING).
        received_heartbeats: Heartbeats received from the source.
        last_heartbeat: Time of the last heartbeat.
        last_queued: Last transaction queued by the IO thread.
        queueing_trx: Transaction the IO thread is queueing now.
        sql_delay: Configured delay in seconds (SQL_Delay).
        sql_remaining_delay: Seconds of the delay still to wait (None when not delayed).
        sql_running_state: Replica_SQL_Running_State text.
        applier_state: Service state of the applier.
        coordinator_state: Service state of the applier coordinator.
        workers: The applier workers kept for the page (errors and busy first).
        workers_total: All workers the server reported.
        workers_busy: Workers that are applying a transaction.
        last_io_error_ts: Time of the last IO error.
        last_sql_error_ts: Time of the last SQL error.
        conn_error: Connection error ``(number, message, timestamp)`` from performance_schema.
        coordinator_error: Coordinator error ``(number, message, timestamp)``.
        filters: Replication filters set on the channel.
        replicate_columns: The non-empty ``Replicate_*`` values of the status row.
    """

    channel: str
    io_running: str
    sql_running: str
    seconds_behind: int | None
    source_host: str
    source_port: str
    source_log_file: str
    read_source_log_pos: str
    relay_source_log_file: str
    exec_source_log_pos: str
    relay_log_file: str
    relay_log_pos: str
    relay_log_space: int
    retrieved_gtid_set: str
    executed_gtid_set: str
    auto_position: bool
    parallel_workers: int
    parallel_type: str
    busy_workers: int
    last_io_error: str
    last_sql_error: str
    last_io_errno: str
    last_sql_errno: str
    source_uuid: str = ""
    source_server_id: str = ""
    source_user: str = ""
    heartbeat_interval: str = ""
    connect_retry: str = ""
    retry_count: str = ""
    ssl_allowed: str = ""
    ssl_cipher: str = ""
    tls_version: str = ""
    compression_algorithm: str = ""
    gtid_only: str = ""
    conn_state: str = ""
    received_heartbeats: int | None = None
    last_heartbeat: str = ""
    last_queued: Transaction | None = None
    queueing_trx: str = ""
    sql_delay: int = 0
    sql_remaining_delay: int | None = None
    sql_running_state: str = ""
    applier_state: str = ""
    coordinator_state: str = ""
    workers: list[WorkerStatus] = field(default_factory=list)
    workers_total: int = 0
    workers_busy: int = 0
    last_io_error_ts: str = ""
    last_sql_error_ts: str = ""
    conn_error: tuple[str, str, str] | None = None
    coordinator_error: tuple[str, str, str] | None = None
    filters: list[FilterRule] = field(default_factory=list)
    replicate_columns: dict[str, str] = field(default_factory=dict)

    @property
    def healthy(self) -> bool:
        """True if both threads are running."""
        return self.io_running.lower() == "yes" and self.sql_running.lower() == "yes"

    @property
    def has_error(self) -> bool:
        """True if either thread reports an error."""
        return bool(self.last_io_error.strip() or self.last_sql_error.strip())

    @property
    def unapplied_bytes(self) -> int | None:
        """Bytes retrieved from the source but not yet applied.

        This is the gap between what the IO thread has read from the source
        binlog (Read_Source_Log_Pos) and what the SQL thread has applied
        (Exec_Source_Log_Pos). It is only meaningful while both positions
        refer to the same source binlog file; when the applier trails onto an
        earlier file the byte gap spans files and can't be derived from
        positions alone, so this returns None.
        """
        if self.source_log_file and self.source_log_file == self.relay_source_log_file:
            try:
                gap = int(self.read_source_log_pos) - int(self.exec_source_log_pos)
            except (ValueError, TypeError):
                return None
            return max(gap, 0)
        return None


@dataclass(slots=True)
class PrimaryInfo:
    """Binary log / primary state.

    Attributes:
        binlog_file: Current binary log file.
        binlog_pos: Current binary log position.
        binlog_format: Binary log format (ROW/STATEMENT/MIXED).
        binlog_row_image: binlog_row_image (FULL/MINIMAL/NOBLOB) — how much of
            each row is logged for ROW events.
        binlog_row_metadata: binlog_row_metadata (MINIMAL/FULL) — how much
            table metadata is written with row events.
        binlog_count: Number of binary logs.
        binlog_total_bytes: Total size of binary logs in bytes.
    """

    binlog_file: str = ""
    binlog_pos: str = ""
    binlog_format: str = ""
    binlog_row_image: str = ""
    binlog_row_metadata: str = ""
    binlog_count: int = 0
    binlog_total_bytes: int = 0


@dataclass(slots=True)
class GtidInfo:
    """GTID state.

    Attributes:
        enabled: Whether GTID mode is on.
        executed: gtid_executed set.
        purged: gtid_purged set.
    """

    enabled: bool = False
    executed: str = ""
    purged: str = ""


@dataclass(slots=True)
class ClusterInfo:
    """Galera / PXC cluster state (wsrep).

    Attributes:
        enabled: Whether wsrep is active.
        cluster_name: Cluster name.
        cluster_size: Number of nodes.
        cluster_status: Cluster status (e.g. Primary).
        local_state: Local node state comment (e.g. Synced).
        flow_control_paused: Fraction of time paused by flow control.
    """

    enabled: bool = False
    cluster_name: str = ""
    cluster_size: str = ""
    cluster_status: str = ""
    local_state: str = ""
    flow_control_paused: str = ""


@dataclass(slots=True)
class ReplicationInfo:
    """Aggregated replication state for the connected server."""

    channels: list[ReplicaChannel] = field(default_factory=list)
    primary: PrimaryInfo = field(default_factory=PrimaryInfo)
    gtid: GtidInfo = field(default_factory=GtidInfo)
    cluster: ClusterInfo = field(default_factory=ClusterInfo)
    clients: list[ReplicationClient] = field(default_factory=list)
    channel_detail: bool = True
    """False when the performance_schema detail of the channels could not be read."""

    @property
    def is_replica(self) -> bool:
        """True if the server has at least one replica channel."""
        return bool(self.channels)

    @property
    def is_primary(self) -> bool:
        """True if something reads this server's binary log."""
        return bool(self.clients)


# --- Query helpers ---


def _rows_as_dicts(
    connection: MySQLConnectionAbstract | PooledMySQLConnection,
    sql: str,
    source: str,
    *,
    required: bool = False,
    retry_sql: str | None = None,
) -> list[dict[str, Any]]:
    """Run a SHOW/SELECT and return rows as dicts keyed by column name.

    Most reads here are optional or are probes with fallbacks (for example
    ``SHOW BINARY LOG STATUS`` before ``SHOW MASTER STATUS``), so a failed
    statement normally returns an empty list. Two failures are never hidden:
    a lost connection is always raised, and so is an access error when
    ``required`` is set (for the main status read, where "no replication" and
    "not allowed to look" must not look the same). Access errors on optional
    reads are written to the application log.

    ``retry_sql`` is only given when the statement form was guessed (the server
    version could not be read): a syntax error (1064) then repeats the read once
    in the older form. A known version never retries.

    Raises:
        mysql.connector.errors.Error: On a lost connection, or on an access
            error when ``required`` is True.
    """
    tagged = tag_sql(sql)
    start = time.perf_counter()
    cursor = connection.cursor(buffered=True)
    try:
        cursor.execute(tagged)
        description = cursor.description or []
        cols = [d[0] for d in description]
        raw = cursor.fetchall()
        result = [dict(zip(cols, row, strict=False)) for row in raw]
    except mysql_errors.Error as exc:
        if retry_sql is not None and getattr(exc, "errno", None) == 1064:
            log_sql(tagged, time.perf_counter() - start, source)
            return _rows_as_dicts(connection, retry_sql, source, required=required)
        err = classify(exc, source)
        if err.category is ErrorCategory.CONNECTION_LOST:
            raise
        if err.category is ErrorCategory.ACCESS_DENIED:
            if required:
                raise
            log_error(err)
        result = []
    finally:
        duration = time.perf_counter() - start
        log_sql(tagged, duration, source)
        cursor.close()
    return result


def _rows_by_position(
    connection: MySQLConnectionAbstract | PooledMySQLConnection,
    sql_file: str,
    source: str,
    *,
    strict_errnos: tuple[int, ...] = (),
    replace: dict[str, str] | None = None,
    on_failure: Callable[[DbError], None] | None = None,
) -> list[tuple[Any, ...]]:
    """Run a statement of a ``.sql`` file and return its rows as tuples (read by position).

    The same failure rules as ``_rows_as_dicts`` for an optional read: a failed
    statement gives no rows and an access error is logged, but a lost connection is
    raised. An errno in ``strict_errnos`` is raised as well, for the caller that has a
    fallback (a server without the column or table).

    Args:
        connection: Active MySQL connection.
        sql_file: Path relative to ``sql/``, for example ``admin/replication_workers.sql``.
        source: Name for the SQL log.
        strict_errnos: Errors the caller handles itself.
        replace: Text replaced in the statement (``{name}`` markers); the caller is
            responsible for the values (integers only).
        on_failure: Called with the classified error when the statement failed and no
            rows are returned (the caller remembers that the server cannot do it).
    """
    sql = load_sql(sql_file)
    for marker, value in (replace or {}).items():
        sql = sql.replace(marker, value)
    start = time.perf_counter()
    cursor = connection.cursor(buffered=True)
    try:
        cursor.execute(sql)
        return [tuple(row) for row in cursor.fetchall()]
    except mysql_errors.Error as exc:
        if getattr(exc, "errno", None) in strict_errnos:
            raise
        err = classify(exc, source)
        if err.category is ErrorCategory.CONNECTION_LOST:
            raise
        if err.category is ErrorCategory.ACCESS_DENIED:
            log_error(err)
        if on_failure is not None:
            on_failure(err)
        return []
    finally:
        log_sql(sql, time.perf_counter() - start, source)
        cursor.close()


# Global variables read for the replication view — fetched in a single query
# rather than one round trip each (per-variable SHOW ... LIKE is slow).
_REPL_VARIABLES = (
    "replica_parallel_workers",
    "replica_parallel_type",
    "binlog_format",
    "binlog_row_image",
    "binlog_row_metadata",
    "gtid_mode",
    "gtid_executed",
    "gtid_purged",
    "wsrep_provider",
    "wsrep_on",
    "wsrep_cluster_name",
)

# Global status counters read for the cluster section — also one query.
_REPL_STATUS = (
    "wsrep_cluster_size",
    "wsrep_cluster_status",
    "wsrep_local_state_comment",
    "wsrep_flow_control_paused",
)


def _name_value_map(rows: list[dict[str, Any]]) -> dict[str, str]:
    """Turn Variable_name/Value (or name/value) rows into a lowercased map."""
    result: dict[str, str] = {}
    for row in rows:
        values = list(row.values())
        if len(values) >= 2:
            result[_str(values[0]).lower()] = _str(values[1])
    return result


def _in_list(names: tuple[str, ...]) -> str:
    """Build a quoted, comma-separated IN-list from variable names."""
    return ", ".join(f"'{n}'" for n in names)


def _fetch_variables(
    connection: MySQLConnectionAbstract | PooledMySQLConnection,
    names: tuple[str, ...],
) -> dict[str, str]:
    """Read many global variables in one query (keyed by lowercased name).

    Uses ``SHOW GLOBAL VARIABLES WHERE Variable_name IN (...)`` so all values
    come back in a single round trip instead of one query per variable. This
    form is supported on every MySQL/MariaDB version, so there is no fallback:
    an empty result simply means none of the requested variables exist (e.g.
    the wsrep_* variables on a non-Galera server), which is not an error.
    """
    rows = _rows_as_dicts(
        connection,
        f"SHOW GLOBAL VARIABLES WHERE Variable_name IN ({_in_list(names)})",
        "administration.replication.vars",
    )
    return _name_value_map(rows)


def _fetch_status(
    connection: MySQLConnectionAbstract | PooledMySQLConnection,
    names: tuple[str, ...],
) -> dict[str, str]:
    """Read many global status counters in one query (keyed by lowercased name).

    ``SHOW GLOBAL STATUS`` is supported everywhere, so there is no fallback: an
    empty result (e.g. the wsrep_* counters are absent on a non-Galera server)
    is expected and simply yields an empty map.
    """
    rows = _rows_as_dicts(
        connection,
        f"SHOW GLOBAL STATUS WHERE Variable_name IN ({_in_list(names)})",
        "administration.replication.status",
    )
    return _name_value_map(rows)


_LEGACY_NAMES = {
    "Replica_IO_Running": "Slave_IO_Running",
    "Replica_SQL_Running": "Slave_SQL_Running",
    "Source_Host": "Master_Host",
    "Source_Port": "Master_Port",
    "Source_Log_File": "Master_Log_File",
    "Read_Source_Log_Pos": "Read_Master_Log_Pos",
    "Relay_Source_Log_File": "Relay_Master_Log_File",
    "Exec_Source_Log_Pos": "Exec_Master_Log_Pos",
    "Seconds_Behind_Source": "Seconds_Behind_Master",
    "Source_UUID": "Master_UUID",
    "Source_Server_Id": "Master_Server_Id",
    "Source_User": "Master_User",
    "Replica_SQL_Running_State": "Slave_SQL_Running_State",
    "Source_Retry_Count": "Master_Retry_Count",
    "Source_SSL_Allowed": "Master_SSL_Allowed",
    "Source_Bind": "Master_Bind",
    "Source_Id": "Master_id",
    "Replica_UUID": "Slave_UUID",
}
"""Column names of the new statements and their names before MySQL 8.0.22 (and on MariaDB)."""


def _get(row: dict[str, Any], key: str) -> Any:
    """Case-insensitive lookup in a result-row dict.

    The name of the new form is looked up first, then the old form of the same column
    (``_LEGACY_NAMES``), so ``SHOW SLAVE STATUS`` answers read the same as the new ones.
    """
    lowered = {k.lower(): v for k, v in row.items()}
    names = [key]
    if key in _LEGACY_NAMES:
        names.append(_LEGACY_NAMES[key])
    for name in names:
        if name in row:
            return row[name]
        if name.lower() in lowered:
            return lowered[name.lower()]
    return None


# --- Fetch ---


def fetch_replication(
    connection: MySQLConnectionAbstract | PooledMySQLConnection,
    server_info: ServerInfo | None = None,
    syntax: ReplicationSyntax | None = None,
    features: ReplicationFeatures | None = None,
) -> ReplicationInfo:
    """Gather the replication picture for the connected server.

    Args:
        connection: Active MySQL connection.
        server_info: Detected server info (its version chooses the statement
            forms; the actual state is always read live).
        syntax: The statement forms; derived from ``server_info`` when omitted.
        features: What the server lacks, kept by the caller between loads;
            updated here. A fresh object is used when omitted.

    Returns:
        A populated ReplicationInfo (sections empty where not applicable).
    """
    if syntax is None:
        syntax = (
            replication_syntax(server_info.version, server_info.vendor)
            if server_info is not None
            else replication_syntax("")
        )
    # Imported here: the clients module uses the helpers of this one.
    from mydba_tui.services.replication_clients import fetch_clients

    features = features if features is not None else ReplicationFeatures()
    # Read all global variables in one query (rather than one round trip per
    # name) and share the map across the sub-fetchers. The wsrep_* status
    # counters are fetched lazily inside _fetch_cluster, and only on an actual
    # cluster node, so a plain server never runs the status query.
    variables = _fetch_variables(connection, _REPL_VARIABLES)

    info = ReplicationInfo()
    status_rows = _fetch_status_rows(connection, syntax)
    info.channels = _channels_from_status(status_rows, variables)
    if info.channels:
        info.channel_detail = _add_channel_detail(connection, info.channels, status_rows, features)
    info.primary = _fetch_primary(connection, variables, syntax)
    info.clients = fetch_clients(connection, syntax, features)
    info.gtid = _fetch_gtid(variables)
    info.cluster = _fetch_cluster(connection, variables)
    return info


def _fetch_status_rows(
    connection: MySQLConnectionAbstract | PooledMySQLConnection,
    syntax: ReplicationSyntax,
) -> list[dict[str, Any]]:
    """Read the replica status (one row per channel); an access error is raised."""
    return _rows_as_dicts(
        connection,
        syntax.replica_status,
        "administration.replication.replica",
        required=True,
        retry_sql=syntax.legacy().replica_status if syntax.guessed else None,
    )


def _channels_from_status(
    rows: list[dict[str, Any]], variables: dict[str, str]
) -> list[ReplicaChannel]:
    """Build the channels from the rows of the replica status."""
    # Applier configuration is server-global; read from the shared var map.
    parallel_workers = _int_or_none(variables.get("replica_parallel_workers")) or 0
    parallel_type = variables.get("replica_parallel_type", "")

    channels: list[ReplicaChannel] = []
    for row in rows:
        channel_name = _str(_get(row, "Channel_Name"))
        delay = _int_or_none(_get(row, "SQL_Delay"))
        channels.append(
            ReplicaChannel(
                channel=channel_name,
                io_running=_str(_get(row, "Replica_IO_Running")),
                sql_running=_str(_get(row, "Replica_SQL_Running")),
                seconds_behind=_int_or_none(_get(row, "Seconds_Behind_Source")),
                source_host=_str(_get(row, "Source_Host")),
                source_port=_str(_get(row, "Source_Port")),
                source_log_file=_str(_get(row, "Source_Log_File")),
                read_source_log_pos=_str(_get(row, "Read_Source_Log_Pos")),
                relay_source_log_file=_str(_get(row, "Relay_Source_Log_File")),
                exec_source_log_pos=_str(_get(row, "Exec_Source_Log_Pos")),
                relay_log_file=_str(_get(row, "Relay_Log_File")),
                relay_log_pos=_str(_get(row, "Relay_Log_Pos")),
                relay_log_space=_int_or_none(_get(row, "Relay_Log_Space")) or 0,
                retrieved_gtid_set=_str(_get(row, "Retrieved_Gtid_Set")),
                executed_gtid_set=_str(_get(row, "Executed_Gtid_Set")),
                auto_position=_str(_get(row, "Auto_Position")) in ("1", "ON"),
                parallel_workers=parallel_workers,
                parallel_type=parallel_type,
                busy_workers=0,
                last_io_error=_str(_get(row, "Last_IO_Error")),
                last_sql_error=_str(_get(row, "Last_SQL_Error")),
                last_io_errno=_str(_get(row, "Last_IO_Errno")),
                last_sql_errno=_str(_get(row, "Last_SQL_Errno")),
                source_uuid=_str(_get(row, "Source_UUID")),
                source_server_id=_str(_get(row, "Source_Server_Id")),
                source_user=_str(_get(row, "Source_User")),
                connect_retry=_str(_get(row, "Connect_Retry")),
                retry_count=_str(_get(row, "Source_Retry_Count")),
                ssl_allowed=_str(_get(row, "Source_SSL_Allowed")),
                sql_delay=delay or 0,
                sql_remaining_delay=_int_or_none(_get(row, "SQL_Remaining_Delay")),
                sql_running_state=_str(_get(row, "Replica_SQL_Running_State")),
                last_io_error_ts=_ts(_get(row, "Last_IO_Error_Timestamp")),
                last_sql_error_ts=_ts(_get(row, "Last_SQL_Error_Timestamp")),
                replicate_columns={
                    name: value
                    for name in _REPLICATE_COLUMNS
                    if (value := _str(_get(row, name)).strip())
                },
            )
        )
    return channels


_REPLICATE_COLUMNS = (
    "Replicate_Do_DB",
    "Replicate_Ignore_DB",
    "Replicate_Do_Table",
    "Replicate_Ignore_Table",
    "Replicate_Wild_Do_Table",
    "Replicate_Wild_Ignore_Table",
    "Replicate_Rewrite_DB",
)
"""Filter columns of the replica status; a channel with a value in one has filters."""

# Column names of the performance_schema statements, in the order of the .sql files
# (the rows are read by position; the server's own column names are never used).
_CHANNEL_COLUMNS = (
    "channel_name", "host", "port", "user", "auto_position", "ssl_allowed", "ssl_cipher",
    "tls_version", "connect_retry_interval", "connect_retry_count", "heartbeat_interval",
    "compression_algorithm", "gtid_only", "source_uuid", "conn_state", "received_heartbeats",
    "last_heartbeat", "last_queued_trx", "last_queued_original_commit",
    "last_queued_immediate_commit", "last_queued_end_queue", "queueing_trx", "conn_error_number",
    "conn_error_message", "conn_error_timestamp", "applier_state", "remaining_delay",
    "trx_retries", "desired_delay", "coordinator_state", "coordinator_error_number",
    "coordinator_error_message", "coordinator_error_timestamp",
)  # fmt: skip

_WORKER_COLUMNS = (
    "channel_name", "worker_id", "state", "error_number", "error_message", "error_timestamp",
    "last_applied", "last_applied_original_commit", "last_applied_immediate_commit",
    "last_applied_start", "last_applied_end", "applying", "applying_start",
)  # fmt: skip

_FILTER_COLUMNS = (
    "channel_name", "filter_name", "filter_rule", "configured_by", "active_since", "counter",
)  # fmt: skip


def _by_name(columns: tuple[str, ...], row: tuple[Any, ...]) -> dict[str, Any]:
    """A row of a performance_schema statement as a dict (names from the .sql file order)."""
    return dict(zip(columns, row, strict=False))


def _error_triplet(number: Any, message: Any, stamp: Any) -> tuple[str, str, str] | None:
    """``(number, message, timestamp)`` of an error, or None when there is none."""
    text = _str(message).strip()
    code = _str(number)
    if not text and code in ("", "0"):
        return None
    return code, text, _ts(stamp)


def _add_channel_detail(
    connection: MySQLConnectionAbstract | PooledMySQLConnection,
    channels: list[ReplicaChannel],
    status_rows: list[dict[str, Any]],
    features: ReplicationFeatures,
) -> bool:
    """Merge the performance_schema detail into the channels (statements 3, 4 and 5).

    Returns:
        False when the channel statement could not be read in either form (the page
        says that the detail is not available); True otherwise, also when the tables
        are empty (performance_schema off).
    """
    by_channel = {c.channel: c for c in channels}
    detail = True
    if features.no_channel_detail:
        detail = False
    else:
        channel_rows = _read_channel_rows(connection, features)
        if channel_rows is None:
            detail = False
        else:
            for row in channel_rows:
                found = by_channel.get(_str(row[0]))
                if found is not None:
                    _merge_channel_row(found, _by_name(_CHANNEL_COLUMNS, row))
    _merge_workers(connection, by_channel)
    if any(c.replicate_columns for c in channels):
        _merge_filters(connection, by_channel)
    return detail


def _read_channel_rows(
    connection: MySQLConnectionAbstract | PooledMySQLConnection,
    features: ReplicationFeatures,
) -> list[tuple[Any, ...]] | None:
    """Run the channel statement; the legacy form after errno 1054 or 1146.

    Returns:
        The rows, or None when neither form works on this server (remembered in
        ``features``, so the next load does not ask again).
    """
    source = "administration.replication.channels"
    strict = (_ERR_UNKNOWN_COLUMN, _ERR_NO_SUCH_TABLE)
    try:
        if not features.legacy_channels:
            try:
                return _rows_by_position(
                    connection, "admin/replication_channels.sql", source, strict_errnos=strict
                )
            except mysql_errors.Error as exc:
                if getattr(exc, "errno", None) not in strict:
                    raise
                features.legacy_channels = True
                _log.info("Replication: server lacks the MySQL 8.0 columns, using the legacy form")
        return _rows_by_position(
            connection, "admin/replication_channels_legacy.sql", source, strict_errnos=strict
        )
    except mysql_errors.Error as exc:
        if getattr(exc, "errno", None) not in strict:
            raise
        features.no_channel_detail = True
        _log.info("Replication: no performance_schema detail on this server (errno %s)", exc.errno)
        return None


def _merge_channel_row(channel: ReplicaChannel, row: dict[str, Any]) -> None:
    """Fill the channel from a row of ``replication_channels.sql`` (status row wins)."""
    channel.source_uuid = channel.source_uuid or _str(row["source_uuid"])
    channel.source_user = channel.source_user or _str(row["user"])
    channel.source_host = channel.source_host or _str(row["host"])
    channel.source_port = channel.source_port or _str(row["port"])
    channel.heartbeat_interval = _num_text(row["heartbeat_interval"])
    channel.connect_retry = channel.connect_retry or _num_text(row["connect_retry_interval"])
    channel.retry_count = channel.retry_count or _num_text(row["connect_retry_count"])
    channel.ssl_allowed = _str(row["ssl_allowed"]) or channel.ssl_allowed
    channel.ssl_cipher = _str(row["ssl_cipher"])
    channel.tls_version = _str(row["tls_version"])
    channel.compression_algorithm = _str(row["compression_algorithm"])
    channel.gtid_only = _str(row["gtid_only"])
    channel.conn_state = _str(row["conn_state"])
    channel.received_heartbeats = _int_or_none(row["received_heartbeats"])
    channel.last_heartbeat = _ts(row["last_heartbeat"])
    queued = Transaction(
        gtid=_str(row["last_queued_trx"]),
        original_commit=_ts(row["last_queued_original_commit"]),
        immediate_commit=_ts(row["last_queued_immediate_commit"]),
        end=_ts(row["last_queued_end_queue"]),
    )
    channel.last_queued = None if queued.empty else queued
    channel.queueing_trx = _str(row["queueing_trx"])
    channel.applier_state = _str(row["applier_state"])
    channel.coordinator_state = _str(row["coordinator_state"])
    channel.conn_error = _error_triplet(
        row["conn_error_number"], row["conn_error_message"], row["conn_error_timestamp"]
    )
    channel.coordinator_error = _error_triplet(
        row["coordinator_error_number"],
        row["coordinator_error_message"],
        row["coordinator_error_timestamp"],
    )
    # The delay comes from the status row; the applier tables fill it when it lacks it.
    if not channel.sql_delay:
        channel.sql_delay = _int_or_none(row["desired_delay"]) or 0
    if channel.sql_remaining_delay is None and channel.sql_delay:
        channel.sql_remaining_delay = _int_or_none(row["remaining_delay"])


def _worker_sort_key(worker: WorkerStatus) -> tuple[int, int, int, str]:
    """Order of the workers kept: errors, then busy ones, then by id."""
    ident = _int_or_none(worker.worker_id)
    return (
        0 if worker.has_error else 1,
        0 if worker.busy else 1,
        ident if ident is not None else 1 << 30,
        worker.worker_id,
    )


def _merge_workers(
    connection: MySQLConnectionAbstract | PooledMySQLConnection,
    by_channel: dict[str, ReplicaChannel],
) -> None:
    """Read the applier workers (statement 4) and keep the first 8 per channel."""
    grouped: dict[str, list[WorkerStatus]] = {}
    rows = _rows_by_position(
        connection, "admin/replication_workers.sql", "administration.replication.workers"
    )
    for row in rows:
        r = _by_name(_WORKER_COLUMNS, row)
        grouped.setdefault(_str(r["channel_name"]), []).append(
            WorkerStatus(
                worker_id=_str(r["worker_id"]),
                state=_str(r["state"]),
                error_number=_str(r["error_number"]),
                error_message=_str(r["error_message"]),
                error_timestamp=_ts(r["error_timestamp"]),
                last_applied=Transaction(
                    gtid=_str(r["last_applied"]),
                    original_commit=_ts(r["last_applied_original_commit"]),
                    immediate_commit=_ts(r["last_applied_immediate_commit"]),
                    start=_ts(r["last_applied_start"]),
                    end=_ts(r["last_applied_end"]),
                ),
                applying=Transaction(gtid=_str(r["applying"]), start=_ts(r["applying_start"])),
            )
        )
    for name, workers in grouped.items():
        channel = by_channel.get(name)
        if channel is None:
            continue
        channel.workers_total = len(workers)
        channel.workers_busy = sum(1 for w in workers if w.busy)
        channel.busy_workers = channel.workers_busy
        channel.workers = sorted(workers, key=_worker_sort_key)[:MAX_WORKERS_SHOWN]


def _merge_filters(
    connection: MySQLConnectionAbstract | PooledMySQLConnection,
    by_channel: dict[str, ReplicaChannel],
) -> None:
    """Read the channel filters (statement 5); the page falls back to the status row."""
    rows = _rows_by_position(
        connection, "admin/replication_filters.sql", "administration.replication.filters"
    )
    for row in rows:
        r = _by_name(_FILTER_COLUMNS, row)
        channel = by_channel.get(_str(r["channel_name"]))
        if channel is not None:
            channel.filters.append(
                FilterRule(
                    name=_str(r["filter_name"]),
                    rule=_str(r["filter_rule"]),
                    configured_by=_str(r["configured_by"]),
                    active_since=_ts(r["active_since"]),
                    counter=_int_or_none(r["counter"]) or 0,
                )
            )


def _fetch_primary(
    connection: MySQLConnectionAbstract | PooledMySQLConnection,
    variables: dict[str, str],
    syntax: ReplicationSyntax,
) -> PrimaryInfo:
    """Read the binary log state (the clients that read it are read by the caller)."""
    primary = PrimaryInfo()
    legacy = syntax.legacy() if syntax.guessed else None

    # Current binary log status: the one form for this server version (MySQL 8.2
    # renamed SHOW MASTER STATUS to SHOW BINARY LOG STATUS). Never both.
    status_rows = _rows_as_dicts(
        connection,
        syntax.binlog_status,
        "administration.replication.binlog_status",
        retry_sql=legacy.binlog_status if legacy else None,
    )
    if status_rows:
        primary.binlog_file = _str(_get(status_rows[0], "File"))
        primary.binlog_pos = _str(_get(status_rows[0], "Position"))

    primary.binlog_format = variables.get("binlog_format", "")
    primary.binlog_row_image = variables.get("binlog_row_image", "")
    primary.binlog_row_metadata = variables.get("binlog_row_metadata", "")

    # Binary log inventory.
    logs = _rows_as_dicts(connection, "SHOW BINARY LOGS", "administration.replication.binlogs")
    primary.binlog_count = len(logs)
    total = 0
    for row in logs:
        size = _get(row, "File_size")
        try:
            total += int(size) if size is not None else 0
        except (ValueError, TypeError):
            pass
    primary.binlog_total_bytes = total

    return primary


def _fetch_gtid(variables: dict[str, str]) -> GtidInfo:
    """Read GTID mode and executed/purged sets from the shared var map."""
    gtid = GtidInfo()
    mode = variables.get("gtid_mode", "")
    gtid.enabled = mode.upper() in ("ON", "ON_PERMISSIVE")
    if gtid.enabled:
        gtid.executed = variables.get("gtid_executed", "")
        gtid.purged = variables.get("gtid_purged", "")
    return gtid


def _fetch_cluster(
    connection: MySQLConnectionAbstract | PooledMySQLConnection,
    variables: dict[str, str],
) -> ClusterInfo:
    """Read Galera/PXC wsrep cluster state (empty when not a cluster node).

    Whether this is a cluster node is decided from the wsrep_* variables we
    already have. The wsrep_* status counters are only queried when it is a
    cluster node, so a plain (non-Galera) server pays nothing extra here.
    """
    cluster = ClusterInfo()
    provider = variables.get("wsrep_provider", "")
    wsrep_on = variables.get("wsrep_on", "")
    if not provider or provider.lower() in ("none", "") or wsrep_on.upper() == "OFF":
        return cluster
    cluster.enabled = True
    cluster.cluster_name = variables.get("wsrep_cluster_name", "")
    status = _fetch_status(connection, _REPL_STATUS)
    cluster.cluster_size = status.get("wsrep_cluster_size", "")
    cluster.cluster_status = status.get("wsrep_cluster_status", "")
    cluster.local_state = status.get("wsrep_local_state_comment", "")
    cluster.flow_control_paused = status.get("wsrep_flow_control_paused", "")
    return cluster


def lag_trend(samples: list[int]) -> str:
    """Return a trend arrow for a series of lag samples (newest last)."""
    if len(samples) < 2:
        return "—"
    if samples[-1] > samples[-2]:
        return "▲"
    if samples[-1] < samples[-2]:
        return "▼"
    return "—"


# The verdict moved to ``replication_findings``; these names stay importable from here
# until the view imports them from there. The findings module has no runtime import of
# this one, so the import at the end of the file is not circular.
from mydba_tui.services.replication_findings import (  # noqa: E402
    LAG_WARN_SECONDS as LAG_WARN_SECONDS,
)
from mydba_tui.services.replication_findings import (  # noqa: E402
    HealthVerdict as HealthVerdict,
)
from mydba_tui.services.replication_findings import (  # noqa: E402
    compute_verdict as compute_verdict,
)
