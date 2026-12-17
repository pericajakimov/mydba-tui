"""
Replication clients: the connections that read this server's binary log.

Replicas, ``mysqlbinlog --read-from-remote-server``, Debezium and other CDC tools
all show as a ``Binlog Dump`` thread. ``SHOW REPLICAS`` lists only the MySQL replicas
that register themselves, so the list comes from ``performance_schema.threads``
(statement 1), the connection facts from ``status_by_thread`` for those threads only
(statement 2), and ``SHOW REPLICAS`` (statement 3) only marks the clients that are
registered replicas (by host, then by the one client and row left over). A client
with no such mark is not an error.

Read-only. The UI thread never calls this; it runs inside ``fetch_replication`` on the
load worker.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from mydba_tui.services.replication import (
    ReplicationClient,
    ReplicationFeatures,
    _get,
    _int_or_none,
    _rows_as_dicts,
    _rows_by_position,
    _str,
)

if TYPE_CHECKING:
    from mysql.connector.abstracts import MySQLConnectionAbstract
    from mysql.connector.pooling import PooledMySQLConnection

    from mydba_tui.server.syntax import ReplicationSyntax

LOCAL_HOSTS = frozenset({"socket", "localhost", "127.0.0.1", "::1"})
"""Hosts of a client on this machine (no network between it and the server)."""

_STATUS_NAMES = ("Compression", "Compression_algorithm", "Ssl_version", "Ssl_cipher", "Bytes_sent")


def fetch_clients(
    connection: MySQLConnectionAbstract | PooledMySQLConnection,
    syntax: ReplicationSyntax,
    features: ReplicationFeatures,
) -> list[ReplicationClient]:
    """Read the clients of the binary log.

    One statement when there is no client, two when there are (the connection facts),
    three when the replica list is read for the marks. A failed optional statement
    hides only its own part: without the status the encryption, compression and bytes
    are unknown (``None``), never "no".

    Args:
        connection: The load connection.
        syntax: The statement forms of this server (``SHOW REPLICAS`` or ``SLAVE HOSTS``).
        features: What the server lacks; ``no_client_status`` is set here.

    Returns:
        One client per dump thread, in the order of the statement (host, user, id).
    """
    rows = _rows_by_position(
        connection, "admin/replication_clients.sql", "administration.replication.clients"
    )
    if not rows:
        return []

    clients: list[ReplicationClient] = []
    thread_ids: dict[int, ReplicationClient] = {}
    for row in rows:
        client = _client_from_row(row)
        clients.append(client)
        thread_id = _int_or_none(row[1])
        if thread_id is not None:
            thread_ids[thread_id] = client

    if thread_ids and not features.no_client_status:
        _apply_status(connection, thread_ids, features)

    _apply_replica_marks(connection, syntax, clients)
    return clients


def _client_from_row(row: tuple[Any, ...]) -> ReplicationClient:
    """A client from a row of ``replication_clients.sql`` (read by position)."""
    command = _str(row[4])
    connection_type = _str(row[7])
    host = "socket" if connection_type.lower() == "socket" else _str(row[3])
    return ReplicationClient(
        connection_id=_int_or_none(row[0]) or 0,
        user=_str(row[2]),
        host=host,
        command=command,
        kind="GTID" if command.lower().endswith("gtid") else "position",
        state=_str(row[6]),
        seconds_open=_int_or_none(row[5]),
        connection_type=connection_type,
    )


def _apply_status(
    connection: MySQLConnectionAbstract | PooledMySQLConnection,
    thread_ids: dict[int, ReplicationClient],
    features: ReplicationFeatures,
) -> None:
    """Fill encryption, compression and bytes from ``status_by_thread``.

    The thread ids are integers the server returned; each goes through ``int()`` before
    it is put into the statement, and nothing else is.
    """
    ids = ", ".join(str(int(thread_id)) for thread_id in thread_ids)

    def failed(_err: Any) -> None:
        features.no_client_status = True

    rows = _rows_by_position(
        connection,
        "admin/replication_client_status.sql",
        "administration.replication.client_status",
        replace={"{thread_ids}": ids},
        on_failure=failed,
    )
    if features.no_client_status:
        return
    values: dict[int, dict[str, str]] = {}
    for row in rows:
        thread_id = _int_or_none(row[0])
        name = _str(row[1])
        if thread_id is not None and name in _STATUS_NAMES:
            values.setdefault(thread_id, {})[name] = _str(row[2])
    for thread_id, client in thread_ids.items():
        found = values.get(thread_id)
        if found:
            _apply_values(client, found)


def _apply_values(client: ReplicationClient, found: dict[str, str]) -> None:
    """Set the connection facts of a client; a variable that was not read stays unknown."""
    if "Ssl_version" in found:
        client.tls_version = found["Ssl_version"].strip()
        client.encrypted = bool(client.tls_version)
        client.cipher = found.get("Ssl_cipher", "").strip()
    if "Compression" in found:
        client.compressed = found["Compression"].strip().upper() == "ON"
        if client.compressed:
            algorithm = found.get("Compression_algorithm", "").strip()
            client.compression_algorithm = "" if algorithm.lower() == "uncompressed" else algorithm
    client.bytes_sent = _int_or_none(found.get("Bytes_sent"))


def _apply_replica_marks(
    connection: MySQLConnectionAbstract | PooledMySQLConnection,
    syntax: ReplicationSyntax,
    clients: list[ReplicationClient],
) -> None:
    """Mark the clients that are registered MySQL replicas (``SHOW REPLICAS``).

    Two rules, in this order:

    1. Host: exactly one replica row and exactly one client have the same non-empty host
       (case-insensitive); they are paired.
    2. Leftover: after the host pairs are removed, exactly one client and exactly one
       replica row remain; they are paired. Every registered replica has its own dump
       thread, so the replicas are a subset of the clients: one client and one replica
       left over must be the same server. This covers a replica that sets no
       ``report_host`` (empty ``Host``). With two or more leftover clients or rows nothing
       can tell which is which, so they stay unmarked: a wrong mark is worse than none.
    """
    rows = _rows_as_dicts(
        connection,
        syntax.replicas,
        "administration.replication.replicas",
        retry_sql=syntax.legacy().replicas if syntax.guessed else None,
    )
    if not rows:
        return
    replicas = [
        (
            _str(_get(r, "Host")).strip().lower(),
            _str(_get(r, "Server_Id")),
            _str(_get(r, "Replica_UUID")),
        )
        for r in rows
    ]
    paired_clients: set[int] = set()
    paired_replicas: set[int] = set()
    for ci, client in enumerate(clients):
        host = client.host.strip().lower()
        if not host or host == "socket":
            continue
        same_replica = [i for i, r in enumerate(replicas) if r[0] == host]
        same_client = [c for c in clients if c.host.strip().lower() == host]
        if len(same_replica) == 1 and len(same_client) == 1:
            _set_mark(client, replicas[same_replica[0]])
            paired_clients.add(ci)
            paired_replicas.add(same_replica[0])
    left_clients = [i for i in range(len(clients)) if i not in paired_clients]
    left_replicas = [i for i in range(len(replicas)) if i not in paired_replicas]
    if len(left_clients) == 1 and len(left_replicas) == 1:
        _set_mark(clients[left_clients[0]], replicas[left_replicas[0]])


def _set_mark(client: ReplicationClient, replica: tuple[str, str, str]) -> None:
    """Copy the server id and UUID of a ``SHOW REPLICAS`` row to a client."""
    client.server_id = replica[1]
    client.replica_uuid = replica[2]


def apply_rates(
    clients: list[ReplicationClient],
    previous: dict[int, tuple[float, int]],
    now: float,
) -> dict[int, tuple[float, int]]:
    """Set ``bytes_per_second`` of each client from the previous load.

    A client gets a rate when it was in the previous load as well, its byte count did
    not go down (a reset or a new connection under the same id) and time has passed.
    The others keep ``None``.

    Args:
        clients: The clients of the load that just finished (changed in place).
        previous: Connection id to ``(monotonic time, bytes sent)`` of the last load.
        now: The monotonic time of this load.

    Returns:
        The map for the next load: only the clients of this load (a client that left is
        forgotten).
    """
    current: dict[int, tuple[float, int]] = {}
    for client in clients:
        client.bytes_per_second = None
        if client.bytes_sent is None:
            continue
        current[client.connection_id] = (now, client.bytes_sent)
        before = previous.get(client.connection_id)
        if before is None:
            continue
        elapsed = now - before[0]
        if elapsed > 0 and client.bytes_sent >= before[1]:
            client.bytes_per_second = (client.bytes_sent - before[1]) / elapsed
    return current
