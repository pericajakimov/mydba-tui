"""
Monitoring service.

Backs the Monitoring screen — a lightweight, live "what's happening right now"
dashboard (not a PMM/Grafana replacement). Every metric is derived from a single
cheap ``SHOW GLOBAL STATUS`` snapshot plus a few global variables; rates
(queries/sec, bytes/sec, ...) are computed as the delta between two snapshots
divided by the elapsed wall-clock time.

A tick is two statements (``docs/16-coding-standards.md``, SQL Round Trips):
``SHOW GLOBAL STATUS`` and one combined select (``sql/monitoring/tick.sql``) for
the variables, the history list length, and the lock-wait summary. When the
server cannot answer the combined select (no ``performance_schema`` or ``sys``,
no privilege) the tick falls back to the separate statements and remembers that
for the connection (:class:`TickCapabilities`).

All SQL is tagged and written to the SQL log. Snapshots degrade gracefully: if
the status counters cannot be read the snapshot is marked unavailable and
carries the classified error. A lost connection is always raised so the screen
can stop sampling and say so.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from mysql.connector import errors as mysql_errors

from mydba_tui.logging import log_sql
from mydba_tui.services.errors import DbError, classify
from mydba_tui.services.sql_loader import load_sql, tag_sql

if TYPE_CHECKING:
    from mysql.connector.abstracts import MySQLConnectionAbstract
    from mysql.connector.pooling import PooledMySQLConnection

    Connection = MySQLConnectionAbstract | PooledMySQLConnection


def _to_float(val: Any) -> float:
    """Coerce a status/variable value to float; 0.0 when not numeric."""
    if val is None:
        return 0.0
    try:
        return float(val)
    except (ValueError, TypeError):
        return 0.0


@dataclass(slots=True)
class Snapshot:
    """A point-in-time capture of global status counters and variables.

    Attributes:
        status: SHOW GLOBAL STATUS values, keyed by lowercased name (as float).
        variables: A few global variables, keyed by lowercased name (as string).
        taken_at: Wall-clock time (perf_counter) when the snapshot was taken,
            used as the denominator for rate calculations.
        available: False when the snapshot could not be read.
        error: Why it could not be read, when ``available`` is False.
    """

    status: dict[str, float] = field(default_factory=dict)
    variables: dict[str, str] = field(default_factory=dict)
    taken_at: float = 0.0
    available: bool = True
    error: DbError | None = None
    # InnoDB purge lag (trx_rseg_history_len); -1 when it couldn't be read.
    history_list_length: int = -1
    # Blocked-session count and longest wait, read in the same tick; None when the
    # snapshot did not read them (the caller then reads them itself).
    lock_extras: list[tuple[str, str]] | None = None

    def gauge(self, name: str) -> float:
        """Return a status counter's current absolute value (0.0 if absent)."""
        return self.status.get(name.lower(), 0.0)

    def var(self, name: str) -> str:
        """Return a global variable's value ('' if absent)."""
        return self.variables.get(name.lower(), "")

    def var_float(self, name: str) -> float:
        """Return a global variable as float (0.0 if absent/non-numeric)."""
        return _to_float(self.variables.get(name.lower()))


# Global variables the dashboard needs alongside status counters. Read in one
# batched query rather than one round trip each.
_MONITOR_VARIABLES = (
    "max_connections",
    "innodb_buffer_pool_size",
    "innodb_page_size",
)


# Errors that mean "this server or account cannot run the combined select" (a
# missing table or view, no privilege): the combined read is not tried again on
# this connection. Anything else (a timeout, a lock wait) is retried next tick.
_STRUCTURAL_ERRNOS = frozenset({1044, 1142, 1143, 1146, 1227, 1286, 1356})

# The reduced reader refreshes the (rarely changing) variables this often.
VARIABLES_REFRESH_TICKS = 60


@dataclass(slots=True)
class TickCapabilities:
    """What one connection can do for the tick, learned once (reset on reconnect).

    Attributes:
        combined: ``unknown`` (try it), ``ok``, or ``unsupported``.
        reason: Why ``unsupported`` (an error number or text, never SQL).
        variables: Variables cached by the reduced reader.
        ticks_since_variables: Reduced ticks since ``variables`` were read.
    """

    combined: str = "unknown"
    reason: str = ""
    variables: dict[str, str] | None = None
    ticks_since_variables: int = 0


def _tick_sql() -> str:
    """The combined tick select with the fixed variable names filled in."""
    names = ", ".join(f"'{n}'" for n in _MONITOR_VARIABLES)
    return load_sql("monitoring/tick.sql").replace("{variables}", names)


def _lock_extras_from(waits: int, longest: int) -> list[tuple[str, str]]:
    """The Locks tab summary, the same text as the separate read gives."""
    if waits <= 0:
        return [("Blocked sessions", "0")]
    return [("Blocked sessions", str(waits)), ("Longest wait", f"{longest}s")]


def _fetch_combined(
    connection: Connection,
) -> tuple[dict[str, str], int, list[tuple[str, str]]]:
    """Run the combined select: variables, history list length, lock extras.

    Raises:
        mysql.connector.errors.Error: Any failure (the caller decides).
    """
    sql = _tick_sql()
    start = time.perf_counter()
    cursor = connection.cursor(buffered=True)
    try:
        cursor.execute(sql)
        rows: list[Any] = list(cursor.fetchall())
    finally:
        log_sql(sql, time.perf_counter() - start, "monitoring.tick_select")
        cursor.close()
    variables: dict[str, str] = {}
    history = -1
    waits = 0
    longest = 0
    for row in rows:
        kind, name, value = (list(row) + [None, None, None])[:3]
        kind = "" if kind is None else str(kind)
        name = "" if name is None else str(name)
        if kind == "v":
            variables[name.lower()] = "" if value is None else str(value)
        elif kind == "m" and value is not None:
            history = int(_to_float(value))
        elif kind == "l" and name == "waits":
            waits = int(_to_float(value))
        elif kind == "l" and name == "longest":
            longest = int(_to_float(value))
    return variables, history, _lock_extras_from(waits, longest)


def _fetch_lock_extras_separately(connection: Connection) -> list[tuple[str, str]]:
    """Lock summary from the Locks tab query (reduced reader), best effort."""
    from mydba_tui.services.locks import fetch_lock_waits

    try:
        waits = fetch_lock_waits(connection)
    except mysql_errors.Error as exc:
        _raise_if_lost(exc, "monitoring.locks")
        return []
    if not waits:
        return [("Blocked sessions", "0")]
    longest = max(w.wait_age_secs for w in waits)
    return [("Blocked sessions", str(len(waits))), ("Longest wait", f"{longest}s")]


def _read_rest(
    connection: Connection, caps: TickCapabilities
) -> tuple[dict[str, str], int, list[tuple[str, str]]]:
    """Variables, history length and lock extras: combined if possible, else reduced."""
    if caps.combined != "unsupported":
        try:
            result = _fetch_combined(connection)
            caps.combined = "ok"
            return result
        except mysql_errors.Error as exc:
            err = classify(exc, "monitoring.tick_select")
            if err.is_connection_lost:
                raise
            errno = getattr(exc, "errno", None)
            if errno in _STRUCTURAL_ERRNOS:
                caps.combined = "unsupported"
                caps.reason = f"errno={errno}"
                from mydba_tui.logging import log_event

                log_event(
                    "Combined monitoring read not available: reason=%s; "
                    "using separate statements on this connection",
                    caps.reason,
                )
            # Otherwise (timeout, lock wait): separate reads this tick, combined next.
    return _read_reduced(connection, caps)


def _read_reduced(
    connection: Connection, caps: TickCapabilities
) -> tuple[dict[str, str], int, list[tuple[str, str]]]:
    """The fallback: separate statements, with the variables cached."""
    if caps.variables is None or caps.ticks_since_variables >= VARIABLES_REFRESH_TICKS:
        caps.variables = _fetch_variables(connection)
        caps.ticks_since_variables = 0
    else:
        caps.ticks_since_variables += 1
    history = _fetch_history_list_length(connection)
    extras = _fetch_lock_extras_separately(connection)
    return dict(caps.variables), history, extras


def fetch_snapshot(connection: Connection, caps: TickCapabilities | None = None) -> Snapshot:
    """Capture one Monitoring tick: status counters, variables, history, locks.

    Two statements when the server can answer the combined select (the normal
    case, checked on Aurora); three in the fallback. Returns an unavailable
    snapshot (with its error) if the status counters cannot be read; raises on a
    lost connection.

    Args:
        connection: Active MySQL connection.
        caps: What this connection can do (kept by the caller per connection);
            a fresh object when omitted.

    Returns:
        A Snapshot with status counters, selected variables, the history list
        length, the lock-wait summary, and a timestamp.

    Raises:
        mysql.connector.errors.Error: If the connection is lost.
    """
    try:
        status = _fetch_status(connection)
    except mysql_errors.Error as exc:
        err = classify(exc, "monitoring.status")
        if err.is_connection_lost:
            raise
        return Snapshot(available=False, error=err, taken_at=time.perf_counter())
    taken_at = time.perf_counter()
    variables, history, extras = _read_rest(connection, caps or TickCapabilities())
    return Snapshot(
        status=status,
        variables=variables,
        taken_at=taken_at,
        history_list_length=history,
        lock_extras=extras,
    )


def _fetch_history_list_length(connection: Connection) -> int:
    """Read the InnoDB history list length (purge lag), best-effort.

    Sourced from information_schema.innodb_metrics (trx_rseg_history_len). The
    counter must be enabled to return a row; returns -1 when unavailable so the
    UI can show it as unknown rather than a misleading 0.
    """
    sql = tag_sql(
        "SELECT COUNT FROM information_schema.innodb_metrics WHERE NAME = 'trx_rseg_history_len'"
    )
    start = time.perf_counter()
    cursor = connection.cursor(buffered=True)
    try:
        cursor.execute(sql)
        row: Any = cursor.fetchone()
        if row and row[0] is not None:
            return int(row[0])
        return -1
    except mysql_errors.Error as exc:
        _raise_if_lost(exc, "monitoring.history_list")
        return -1
    finally:
        duration = time.perf_counter() - start
        log_sql(sql, duration, "monitoring.history_list")
        cursor.close()


def _raise_if_lost(exc: mysql_errors.Error, source: str) -> None:
    """Re-raise a lost-connection error; other failures degrade quietly."""
    if classify(exc, source).is_connection_lost:
        raise exc


def _fetch_status(connection: Connection) -> dict[str, float]:
    """Read all global status counters as a name->float map.

    Raises:
        mysql.connector.errors.Error: If the query fails.
    """
    sql = tag_sql("SHOW GLOBAL STATUS")
    start = time.perf_counter()
    cursor = connection.cursor(buffered=True)
    try:
        cursor.execute(sql)
        rows = cursor.fetchall()
        result: dict[str, float] = {}
        for row in rows:
            values = list(row)
            if len(values) >= 2 and values[0] is not None:
                result[str(values[0]).lower()] = _to_float(values[1])
        return result
    finally:
        duration = time.perf_counter() - start
        log_sql(sql, duration, "monitoring.status")
        cursor.close()


def _fetch_variables(connection: Connection) -> dict[str, str]:
    """Read the monitoring variables in one batched query (best-effort)."""
    in_list = ", ".join(f"'{n}'" for n in _MONITOR_VARIABLES)
    sql = tag_sql(f"SHOW GLOBAL VARIABLES WHERE Variable_name IN ({in_list})")
    start = time.perf_counter()
    cursor = connection.cursor(buffered=True)
    try:
        cursor.execute(sql)
        rows = cursor.fetchall()
        result: dict[str, str] = {}
        for row in rows:
            values = list(row)
            if len(values) >= 2 and values[0] is not None:
                result[str(values[0]).lower()] = "" if values[1] is None else str(values[1])
        return result
    except mysql_errors.Error as exc:
        _raise_if_lost(exc, "monitoring.variables")
        return {}
    finally:
        duration = time.perf_counter() - start
        log_sql(sql, duration, "monitoring.variables")
        cursor.close()


def rate(prev: Snapshot, cur: Snapshot, name: str) -> float:
    """Per-second rate of a counter between two snapshots.

    Returns 0.0 when there is no usable interval or the counter went backwards
    (a server restart resets counters, which must not show as a huge spike).

    Args:
        prev: The earlier snapshot.
        cur: The later snapshot.
        name: Status counter name.

    Returns:
        The change per second, or 0.0 when it can't be computed.
    """
    elapsed = cur.taken_at - prev.taken_at
    if elapsed <= 0:
        return 0.0
    delta = cur.gauge(name) - prev.gauge(name)
    if delta < 0:
        return 0.0
    return delta / elapsed


def sum_rate(prev: Snapshot, cur: Snapshot, names: tuple[str, ...]) -> float:
    """Per-second rate of the sum of several counters (e.g. write commands)."""
    return sum(rate(prev, cur, n) for n in names)
