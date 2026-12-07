"""
Server detection.

Identifies the MySQL server variant, version, role, and session information
immediately after connection, in one round trip (``sql/server/detection.sql``;
``docs/16-coding-standards.md``, SQL Round Trips). A server that cannot answer
that select (no ``performance_schema``, no privilege) is detected with separate
statements instead. Detection never raises: failures leave empty values.
"""

import time
from dataclasses import dataclass, field
from typing import Any

from mysql.connector.abstracts import MySQLConnectionAbstract
from mysql.connector.pooling import PooledMySQLConnection

from mydba_tui.logging import log_sql
from mydba_tui.server.syntax import ReplicationSyntax, replication_syntax
from mydba_tui.services.sql_loader import load_sql, tag_sql

Connection = MySQLConnectionAbstract | PooledMySQLConnection

# The global variables detection reads (both paths read the same names).
DETECTION_VARIABLES = (
    "aurora_version",
    "aurora_server_id",
    "innodb_version",
    "wsrep_cluster_name",
    "wsrep_node_name",
    "innodb_read_only",
    "lower_case_table_names",
)


@dataclass(slots=True)
class ServerInfo:
    """Detected server information.

    Attributes:
        vendor: Server vendor identifier (oracle, percona, pxc, aurora, mariadb).
        version: Server version string (e.g. "8.4.0").
        version_comment: Full version comment from the server.
        role: Server role (writer, reader, primary, replica, or empty).
        hostname: Server hostname.
        port: Server port.
        current_user: Authenticated MySQL user.
        current_database: Active database (may be empty).
        connection_id: MySQL connection ID.
        aurora_version: Aurora version (empty if not Aurora).
        aurora_server_id: Aurora instance ID (empty if not Aurora).
        innodb_version: InnoDB version (useful for Aurora v3 engine context).
        wsrep_cluster_name: PXC/Galera cluster name (empty if not PXC).
        wsrep_node_name: PXC node name (empty if not PXC).
        innodb_read_only: ``innodb_read_only`` (``ON`` on an Aurora reader).
        lower_case_names: ``lower_case_table_names`` (0, 1, or 2).
        replica_channels: Configured replica channels (a replica when above 0;
            also set on Aurora, so an Aurora binlog replica is sampled); -1 when
            unknown.
        replica_hosts: Hosts of the replicas attached now (binlog dump threads).
        detection_mode: ``combined`` (one select) or ``separate`` (fallback).
    """

    vendor: str = ""
    version: str = ""
    version_comment: str = ""
    role: str = ""
    hostname: str = ""
    port: int = 3306
    current_user: str = ""
    current_database: str = ""
    connection_id: int = 0
    aurora_version: str = ""
    aurora_server_id: str = ""
    innodb_version: str = ""
    wsrep_cluster_name: str = ""
    wsrep_node_name: str = ""
    innodb_read_only: str = ""
    lower_case_names: int = 0
    replica_channels: int = -1
    replica_hosts: tuple[str, ...] = field(default_factory=tuple)
    detection_mode: str = ""

    def replication_syntax(self) -> ReplicationSyntax:
        """The replication statement forms for this server's version."""
        return replication_syntax(self.version, self.vendor)


def detect(connection: Connection) -> ServerInfo:
    """Detect server capabilities after connecting.

    One statement on a server with ``performance_schema`` (checked on Aurora,
    MySQL 8.0 and 8.4); the separate-statement form otherwise. Never raises:
    detection failures leave empty values.

    Args:
        connection: An established MySQL connection.

    Returns:
        ServerInfo with detected values.
    """
    info = ServerInfo()
    rows = _combined_rows(connection)
    if rows is not None:
        _apply_combined(info, rows)
        info.detection_mode = "combined"
    else:
        _detect_separately(connection, info)
        info.detection_mode = "separate"
    _identify_vendor(info)
    _decide_role(info)
    return info


# --- One select ---


def _combined_rows(connection: Connection) -> dict[str, str] | None:
    """Run the one-select detection; None when the server cannot answer it."""
    sql = load_sql("server/detection.sql")
    start = time.perf_counter()
    try:
        cursor = connection.cursor()
    except Exception:
        return None
    try:
        cursor.execute(sql)
        raw: list[Any] = list(cursor.fetchall())
    except Exception:
        # Any failure (no performance_schema, no privilege, a collation mix, or an
        # unexpected error) uses the separate statements, which never raise.
        return None
    finally:
        log_sql(sql, time.perf_counter() - start, "server.detection")
        cursor.close()
    result: dict[str, str] = {}
    for row in raw:
        if len(row) < 2 or row[0] is None:
            continue
        result[_text(row[0]).lower()] = _text(row[1])
    return result


def _apply_combined(info: ServerInfo, rows: dict[str, str]) -> None:
    """Fill ``info`` from the one-select rows."""
    info.version = rows.get("version", "")
    info.version_comment = rows.get("version_comment", "")
    info.hostname = rows.get("hostname", "")
    info.port = _int(rows.get("port"), 3306)
    info.current_user = rows.get("current_user", "")
    info.current_database = rows.get("database", "")
    info.connection_id = _int(rows.get("connection_id"), 0)
    _apply_variables(info, rows)
    info.replica_channels = _int(rows.get("replica_channels"), 0)
    info.replica_hosts = _hosts(rows.get("replica_hosts", ""))


def _apply_variables(info: ServerInfo, variables: dict[str, str]) -> None:
    """The fields that come from global variables (both paths)."""
    info.aurora_version = variables.get("aurora_version", "")
    if info.aurora_version:
        info.aurora_server_id = variables.get("aurora_server_id", "")
        info.innodb_version = variables.get("innodb_version", "")
    info.wsrep_cluster_name = variables.get("wsrep_cluster_name", "")
    if info.wsrep_cluster_name:
        info.wsrep_node_name = variables.get("wsrep_node_name", "")
    info.lower_case_names = _int(variables.get("lower_case_table_names"), 0)
    info.innodb_read_only = variables.get("innodb_read_only", "")


# --- Fallback: separate statements ---


def _detect_separately(connection: Connection, info: ServerInfo) -> None:
    """Three statements (four on a standalone server) when the select cannot run."""
    row = _query_one(
        connection,
        "SELECT @@version, @@version_comment, @@hostname, @@port, "
        "CURRENT_USER(), DATABASE(), CONNECTION_ID()",
    )
    if row:
        info.version, info.version_comment, info.hostname = row[0], row[1], row[2]
        info.port = _int(row[3], 3306)
        info.current_user = row[4]
        info.current_database = row[5]
        info.connection_id = _int(row[6], 0)

    names = ", ".join(f"'{n}'" for n in DETECTION_VARIABLES)
    variables = {
        r[0].lower(): r[1]
        for r in _query_all(connection, f"SHOW GLOBAL VARIABLES WHERE Variable_name IN ({names})")
        if len(r) >= 2
    }
    _apply_variables(info, variables)
    if info.aurora_version:
        info.replica_channels = 0
        return

    syntax = replication_syntax(
        info.version, "mariadb" if "mariadb" in info.version.lower() else ""
    )
    info.replica_channels = len(_query_all(connection, syntax.replica_status))
    if info.replica_channels == 0:
        rows = _query_all(connection, syntax.replicas)
        # A replica without report_host has an empty Host; it is still a replica.
        hosts = {(r[1] if len(r) >= 2 else "") or "unknown" for r in rows}
        info.replica_hosts = tuple(sorted(hosts))


# --- Role and vendor ---


def _decide_role(info: ServerInfo) -> None:
    """Role from what was read; no further statement.

    Aurora: ``reader`` or ``writer`` from ``innodb_read_only``. Otherwise a
    configured replica channel makes a ``replica``; an attached replica (binlog
    dump thread) makes a ``primary``; neither is standalone (empty).
    """
    if info.aurora_version:
        info.role = "reader" if info.innodb_read_only.upper() == "ON" else "writer"
    elif info.replica_channels > 0:
        info.role = "replica"
    elif info.replica_hosts:
        info.role = "primary"
    else:
        info.role = ""


def _identify_vendor(info: ServerInfo) -> None:
    """Identify the server vendor from version info."""
    comment = info.version_comment.lower()
    version = info.version.lower()

    if info.aurora_version:
        info.vendor = "aurora"
    elif info.wsrep_cluster_name:
        info.vendor = "pxc"
    elif "percona" in comment:
        info.vendor = "percona"
    elif "mariadb" in version or "mariadb" in comment:
        info.vendor = "mariadb"
    else:
        info.vendor = "oracle"


# --- Helpers ---


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8", "replace")
    return str(value)


def _int(value: Any, default: int) -> int:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return default


def _hosts(text: str) -> tuple[str, ...]:
    """Split the GROUP_CONCAT host list (port already absent) into a tuple."""
    return tuple(h for h in (part.strip() for part in (text or "").split(",")) if h)


def _query_all(connection: Connection, sql: str) -> list[tuple[str, ...]]:
    """Run a statement and return all rows as strings; [] on any error."""
    sql = tag_sql(sql)
    start = time.perf_counter()
    try:
        cursor = connection.cursor()
    except Exception:
        return []
    try:
        cursor.execute(sql)
        rows = list(cursor.fetchall())
    except Exception:
        rows = []
    finally:
        log_sql(sql, time.perf_counter() - start, "server.detection")
        cursor.close()
    return [tuple(_text(v) for v in row) for row in rows]


def _query_one(connection: Connection, sql: str) -> tuple[str, ...] | None:
    rows = _query_all(connection, sql)
    return rows[0] if rows else None
