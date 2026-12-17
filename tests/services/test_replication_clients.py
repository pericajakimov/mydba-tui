"""Replication clients: dump threads, connection facts, the replica mark and the rate."""

from __future__ import annotations

from typing import Any

from mysql.connector import errors as me

from mydba_tui.server.syntax import ReplicationSyntax
from mydba_tui.services.replication import ReplicationClient, ReplicationFeatures
from mydba_tui.services.replication_clients import apply_rates, fetch_clients

_THREADS = "performance_schema.threads"
_STATUS = "status_by_thread"
_REPLICAS = "SHOW REPLICAS"


class _Cursor:
    def __init__(self, conn: _Connection) -> None:
        self._conn = conn
        self.description: list[Any] | None = None
        self._rows: list[tuple[Any, ...]] = []

    def execute(self, sql: str) -> None:
        self._conn.sent.append(sql)
        self._rows = []
        self.description = None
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


class _Connection:
    def __init__(
        self,
        script: dict[str, tuple[list[str], list[tuple[Any, ...]]]],
        errors: dict[str, Exception] | None = None,
    ) -> None:
        self.script = script
        self.errors = errors or {}
        self.sent: list[str] = []

    def cursor(self, buffered: bool = False) -> _Cursor:
        return _Cursor(self)

    def count(self, key: str) -> int:
        return sum(1 for s in self.sent if key in s)


def _thread(
    pid: int,
    user: str = "repl",
    host: str = "10.0.0.5",
    command: str = "Binlog Dump GTID",
    seconds: int = 725,
    state: str = "Source has sent all binlog to replica; waiting for more updates",
    ctype: str = "TCP/IP",
) -> tuple[Any, ...]:
    return (pid, pid + 100, user, host, command, seconds, state, ctype)


def _status(pid: int, **values: str) -> list[tuple[Any, ...]]:
    return [(pid + 100, name, value) for name, value in values.items()]


_REPLICA_COLS = ["Server_Id", "Host", "Port", "Source_Id", "Replica_UUID"]


def _run(
    threads: list[tuple[Any, ...]],
    status: list[tuple[Any, ...]] | None = None,
    replicas: list[tuple[Any, ...]] | None = None,
    errors: dict[str, Exception] | None = None,
    features: ReplicationFeatures | None = None,
) -> tuple[list[ReplicationClient], _Connection]:
    script: dict[str, tuple[list[str], list[tuple[Any, ...]]]] = {
        _THREADS: ([], threads),
        _STATUS: ([], status or []),
        _REPLICAS: (_REPLICA_COLS, replicas or []),
    }
    conn = _Connection(script, errors)
    clients = fetch_clients(conn, ReplicationSyntax(), features or ReplicationFeatures())  # type: ignore[arg-type]
    return clients, conn


def test_no_client_is_one_statement() -> None:
    clients, conn = _run([])
    assert clients == []
    assert len(conn.sent) == 1 and conn.count(_THREADS) == 1


def test_one_client_with_status_reads_status_and_replicas() -> None:
    status = _status(
        1, Compression="OFF", Ssl_version="TLSv1.3", Ssl_cipher="TLS_AES_256_GCM_SHA384"
    ) + _status(1, Bytes_sent="1503238553")
    clients, conn = _run([_thread(1)], status)
    assert (conn.count(_THREADS), conn.count(_STATUS), conn.count(_REPLICAS)) == (1, 1, 1)
    (c,) = clients
    assert (c.connection_id, c.user, c.host, c.seconds_open) == (1, "repl", "10.0.0.5", 725)
    assert c.encrypted is True and c.tls_version == "TLSv1.3"
    assert c.cipher == "TLS_AES_256_GCM_SHA384"
    assert c.compressed is False and c.bytes_sent == 1503238553


def test_gtid_and_position_streaming() -> None:
    clients, _ = _run([_thread(1), _thread(2, command="Binlog Dump", host="10.0.0.6")])
    assert [(c.kind, c.command) for c in clients] == [
        ("GTID", "Binlog Dump GTID"),
        ("position", "Binlog Dump"),
    ]


def test_encrypted_and_plain_from_ssl_version() -> None:
    status = _status(1, Ssl_version="TLSv1.3") + _status(2, Ssl_version="")
    clients, _ = _run([_thread(1), _thread(2, host="10.0.0.6")], status)
    assert [c.encrypted for c in clients] == [True, False]
    assert clients[1].tls_version == ""


def test_compression_algorithms() -> None:
    status = (
        _status(1, Compression="ON", Compression_algorithm="zstd")
        + _status(2, Compression="ON", Compression_algorithm="zlib")
        + _status(3, Compression="OFF", Compression_algorithm="")
        + _status(4, Compression="ON", Compression_algorithm="")
    )
    threads = [_thread(n, host=f"10.0.0.{n}") for n in (1, 2, 3, 4)]
    clients, _ = _run(threads, status)
    assert [(c.compressed, c.compression_algorithm) for c in clients] == [
        (True, "zstd"),
        (True, "zlib"),
        (False, ""),
        (True, ""),
    ]


def test_a_thread_without_status_rows_is_unknown() -> None:
    clients, _ = _run([_thread(1), _thread(2, host="10.0.0.6")], _status(1, Ssl_version=""))
    assert clients[0].encrypted is False
    assert (clients[1].encrypted, clients[1].compressed, clients[1].bytes_sent) == (
        None,
        None,
        None,
    )


def test_failing_status_statement_means_unknown_not_no() -> None:
    features = ReplicationFeatures()
    errors: dict[str, Exception] = {_STATUS: me.ProgrammingError("no table", errno=1146)}
    clients, conn = _run([_thread(1)], errors=errors, features=features)
    assert features.no_client_status
    c = clients[0]
    assert (c.encrypted, c.compressed, c.bytes_sent) == (None, None, None)
    # the next load does not send the status statement again
    conn.sent.clear()
    fetch_clients(conn, ReplicationSyntax(), features)  # type: ignore[arg-type]
    assert conn.count(_STATUS) == 0 and conn.count(_THREADS) == 1


def test_lost_connection_is_raised() -> None:
    import pytest

    with pytest.raises(me.OperationalError):
        _run([_thread(1)], errors={_STATUS: me.OperationalError("gone", errno=2006)})


def test_socket_connection_shows_socket_host() -> None:
    clients, _ = _run([_thread(1, host="", ctype="Socket")])
    assert clients[0].host == "socket"


def test_thread_ids_are_converted_with_int() -> None:
    """A thread id that is not a number never reaches the statement."""
    threads = [
        (1, "5 OR 1=1", "u", "h", "Binlog Dump", 1, "", "TCP/IP"),
        (2, 7, "u", "h2", "Binlog Dump", 1, "", "TCP/IP"),
    ]
    _, conn = _run(threads)
    status_sql = next(s for s in conn.sent if _STATUS in s)
    assert "IN (7)" in status_sql and "OR 1=1" not in status_sql


def test_replica_mark_when_host_is_unique() -> None:
    replicas = [(2, "Replica-A.example", 3306, 1, "uuid-r2")]
    clients, _ = _run([_thread(1, host="replica-a.example")], replicas=replicas)
    c = clients[0]
    assert (c.server_id, c.replica_uuid, c.is_replica) == ("2", "uuid-r2", True)


def test_leftover_pair_when_hosts_differ() -> None:
    # the host rule does not pair them; each is the only one left, so they are paired
    clients, _ = _run([_thread(1, host="cdc.example")], replicas=[(2, "r.example", 3306, 1, "u")])
    assert clients[0].is_replica and clients[0].server_id == "2"


def test_leftover_pair_when_the_replica_host_is_empty() -> None:
    replicas = [(7, "", 3306, 1, "uuid-r7")]
    clients, _ = _run([_thread(1, host="192.0.2.10")], replicas=replicas)
    c = clients[0]
    assert (c.server_id, c.replica_uuid, c.is_replica) == ("7", "uuid-r7", True)


def test_no_replica_rows_means_no_mark() -> None:
    clients, _ = _run([_thread(1, host="192.0.2.10")], replicas=[])
    assert not clients[0].is_replica


def test_no_clients_means_no_clients() -> None:
    clients, _ = _run([], replicas=[(7, "", 3306, 1, "u")])
    assert clients == []


def test_two_clients_and_one_row_pair_nothing_by_leftover() -> None:
    replicas = [(7, "", 3306, 1, "u7")]
    clients, _ = _run(
        [_thread(1, host="192.0.2.10"), _thread(2, host="192.0.2.11")], replicas=replicas
    )
    assert not any(c.is_replica for c in clients)


def test_host_pair_plus_one_leftover_pair() -> None:
    replicas = [(7, "", 3306, 1, "u7"), (8, "192.0.2.11", 3306, 1, "u8")]
    threads = [_thread(1, host="192.0.2.10"), _thread(2, host="192.0.2.11")]
    clients, _ = _run(threads, replicas=replicas)
    assert [(c.server_id, c.replica_uuid) for c in clients] == [("7", "u7"), ("8", "u8")]


def test_host_pair_with_a_second_client_and_no_row_left() -> None:
    replicas = [(8, "192.0.2.11", 3306, 1, "u8")]
    threads = [_thread(1, host="192.0.2.10"), _thread(2, host="192.0.2.11")]
    clients, _ = _run(threads, replicas=replicas)
    assert [c.is_replica for c in clients] == [False, True]


def test_two_clients_and_two_rows_with_empty_hosts_pair_nothing() -> None:
    replicas = [(7, "", 3306, 1, "u7"), (8, "", 3306, 1, "u8")]
    clients, _ = _run(
        [_thread(1, host="192.0.2.10"), _thread(2, host="192.0.2.11")], replicas=replicas
    )
    assert not any(c.is_replica for c in clients)


def test_a_lone_socket_client_and_one_row_pair_by_leftover() -> None:
    clients, _ = _run([_thread(1, host="", ctype="Socket")], replicas=[(7, "", 3306, 1, "u7")])
    assert clients[0].is_replica


def test_no_mark_when_two_replicas_share_the_host() -> None:
    replicas = [(2, "r.example", 3306, 1, "u2"), (3, "r.example", 3307, 1, "u3")]
    clients, _ = _run([_thread(1, host="r.example")], replicas=replicas)
    assert not clients[0].is_replica


def test_no_mark_when_two_clients_share_the_host() -> None:
    replicas = [(2, "r.example", 3306, 1, "u2")]
    clients, _ = _run(
        [_thread(1, host="r.example"), _thread(2, host="r.example")], replicas=replicas
    )
    assert not any(c.is_replica for c in clients)


def test_no_mark_for_an_empty_host_or_a_socket() -> None:
    replicas = [(2, "", 3306, 1, "u2")]
    clients, _ = _run([_thread(1, host=""), _thread(2, host="", ctype="Socket")], replicas=replicas)
    assert not any(c.is_replica for c in clients)  # two leftover clients: nothing pairs


# --- Bytes rate ---


def _client(pid: int, sent: int | None) -> ReplicationClient:
    return ReplicationClient(connection_id=pid, bytes_sent=sent)


def test_rate_first_load_has_none_second_load_has_a_value() -> None:
    first = [_client(1, 1000)]
    state = apply_rates(first, {}, 100.0)
    assert first[0].bytes_per_second is None
    second = [_client(1, 3000)]
    state = apply_rates(second, state, 102.0)
    assert second[0].bytes_per_second == 1000.0
    assert state == {1: (102.0, 3000)}


def test_rate_counter_reset_gives_none() -> None:
    state = apply_rates([_client(1, 5000)], {}, 10.0)
    again = [_client(1, 100)]
    state = apply_rates(again, state, 15.0)
    assert again[0].bytes_per_second is None
    assert state == {1: (15.0, 100)}


def test_rate_forgets_a_client_that_left_and_ignores_unknown_bytes() -> None:
    state = apply_rates([_client(1, 10), _client(2, 20)], {}, 1.0)
    now = [_client(2, 60), _client(3, None)]
    state = apply_rates(now, state, 3.0)
    assert now[0].bytes_per_second == 20.0 and now[1].bytes_per_second is None
    assert set(state) == {2}


def test_rate_zero_elapsed_gives_none() -> None:
    state = apply_rates([_client(1, 10)], {}, 5.0)
    again = [_client(1, 20)]
    apply_rates(again, state, 5.0)
    assert again[0].bytes_per_second is None
