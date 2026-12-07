"""Tests for the monitoring snapshot/rate service."""

from typing import Any

import pytest
from mysql.connector import errors as me

from mydba_tui.services.monitoring import Snapshot, fetch_snapshot, rate, sum_rate


class _FakeCursor:
    def __init__(
        self,
        script: dict[str, Any],
        *,
        raise_status: Exception | None,
        sent: list[str],
    ) -> None:
        self._script = script
        self._raise_status = raise_status
        self._sent = sent
        self._rows: list[Any] = []

    def execute(self, sql: str) -> None:
        self._sent.append(sql)
        if "sys.innodb_lock_waits" in sql and "UNION ALL" in sql:
            # The combined tick select: (kind, name, value) rows from the script.
            combined = self._script.get("combined")
            if isinstance(combined, Exception):
                raise combined
            if combined is None:
                combined = [("v", n, v) for n, v in self._script.get("variables", [])]
            self._rows = list(combined)
            return
        if "SHOW GLOBAL STATUS" in sql:
            if self._raise_status is not None:
                raise self._raise_status
            self._rows = self._script.get("status", [])
        elif "SHOW GLOBAL VARIABLES" in sql:
            self._rows = self._script.get("variables", [])
        else:
            self._rows = []

    def fetchall(self) -> list[tuple[Any, Any]]:
        return self._rows

    def fetchone(self) -> tuple[Any, Any] | None:
        return None  # e.g. no innodb_metrics row

    def close(self) -> None:
        pass


class _FakeConnection:
    def __init__(self, script: dict[str, Any], *, raise_status: Exception | None = None) -> None:
        self._script = script
        self._raise_status = raise_status
        self.sent: list[str] = []

    def cursor(self, buffered: bool = False) -> _FakeCursor:
        return _FakeCursor(self._script, raise_status=self._raise_status, sent=self.sent)


def test_fetch_snapshot_maps_status_and_variables() -> None:
    """A snapshot exposes status counters (float) and variables (string)."""
    conn = _FakeConnection(
        {
            "status": [("Queries", "100"), ("Threads_connected", "8")],
            "variables": [("max_connections", "512")],
        }
    )
    snap = fetch_snapshot(conn)  # type: ignore[arg-type]
    assert snap.available is True
    assert snap.gauge("Queries") == 100.0
    assert snap.gauge("threads_connected") == 8.0  # case-insensitive
    assert snap.var("max_connections") == "512"
    assert snap.var_float("max_connections") == 512.0
    assert snap.taken_at > 0


def test_fetch_snapshot_unavailable_when_status_denied() -> None:
    """A denied SHOW GLOBAL STATUS yields an unavailable snapshot with its error."""
    conn = _FakeConnection({}, raise_status=me.DatabaseError("denied", errno=1227))
    snap = fetch_snapshot(conn)  # type: ignore[arg-type]
    assert snap.available is False
    assert snap.error is not None
    assert snap.error.category.value == "access_denied"


def test_fetch_snapshot_raises_when_connection_lost() -> None:
    """A lost connection is raised so the screen can stop sampling."""
    conn = _FakeConnection({}, raise_status=me.OperationalError("gone", errno=2006))
    with pytest.raises(me.OperationalError):
        fetch_snapshot(conn)  # type: ignore[arg-type]


def test_rate_is_per_second_delta() -> None:
    """rate() = (cur - prev) / elapsed seconds."""
    prev = Snapshot(status={"queries": 100.0}, taken_at=10.0)
    cur = Snapshot(status={"queries": 400.0}, taken_at=20.0)
    assert rate(prev, cur, "Queries") == 30.0  # (400-100)/10


def test_rate_zero_when_counter_resets_or_no_interval() -> None:
    """A counter going backwards (restart) or a zero interval yields 0."""
    prev = Snapshot(status={"queries": 500.0}, taken_at=10.0)
    reset = Snapshot(status={"queries": 5.0}, taken_at=20.0)
    assert rate(prev, reset, "Queries") == 0.0

    same = Snapshot(status={"queries": 600.0}, taken_at=10.0)
    assert rate(prev, same, "Queries") == 0.0  # elapsed == 0


def test_sum_rate_adds_counter_rates() -> None:
    """sum_rate() adds the per-second rates of several counters."""
    prev = Snapshot(status={"a": 0.0, "b": 0.0}, taken_at=0.0)
    cur = Snapshot(status={"a": 10.0, "b": 20.0}, taken_at=10.0)
    assert sum_rate(prev, cur, ("a", "b")) == 3.0  # (10+20)/10


# --- Tick in two statements (remote-connection-speed) ---

from mydba_tui.services.monitoring import (  # noqa: E402
    VARIABLES_REFRESH_TICKS,
    TickCapabilities,
)


class _MetricCursor(_FakeCursor):
    """Adds the reduced reader's separate reads: history length and lock waits."""

    def __init__(self, *args: Any, history: int, waits: list[Any], **kw: Any) -> None:
        super().__init__(*args, **kw)
        self._history = history
        self._waits = waits
        self.description: Any = None

    def execute(self, sql: str) -> None:
        super().execute(sql)
        if "innodb_metrics" in sql and "UNION ALL" not in sql:
            self._rows = [(self._history,)]
        elif "sys.innodb_lock_waits" in sql and "UNION ALL" not in sql:
            self._rows = self._waits
            self.description = [(c,) for c in _LOCK_COLUMNS]

    def fetchone(self) -> Any:
        return self._rows[0] if self._rows else None


_LOCK_COLUMNS = [
    "wait_age_secs",
    "locked_schema",
    "locked_table",
    "locked_type",
    "waiting_pid",
    "waiting_user",
    "waiting_host",
    "waiting_lock_mode",
    "waiting_query",
    "blocking_pid",
    "blocking_user",
    "blocking_host",
    "blocking_lock_mode",
    "blocking_query",
]


def _wait_row(age: int) -> tuple[Any, ...]:
    return (age, "app", "t", "RECORD", 11, "u", "h:1", "X", "q", 12, "u", "h:2", "X", "q")


class _TickConnection(_FakeConnection):
    def __init__(
        self, script: dict[str, Any], *, history: int = 4872, waits: list[Any] | None = None
    ) -> None:
        super().__init__(script)
        self._history = history
        self._waits = waits or []

    def cursor(self, buffered: bool = False) -> _FakeCursor:
        return _MetricCursor(
            self._script,
            raise_status=None,
            sent=self.sent,
            history=self._history,
            waits=self._waits,
        )


_STATUS = [("Com_select", "6385"), ("Threads_connected", "8")]
_VARS = [("max_connections", "4000"), ("innodb_buffer_pool_size", "1024")]


def _combined_rows(waits: int = 0, longest: int = 0) -> list[tuple[str, str, str]]:
    rows = [("v", n, v) for n, v in _VARS]
    rows += [("m", "trx_rseg_history_len", "4872"), ("l", "waits", str(waits))]
    rows.append(("l", "longest", str(longest)))
    return rows


def test_tick_is_two_statements_with_the_combined_select() -> None:
    conn = _TickConnection({"status": _STATUS, "combined": _combined_rows()})
    caps = TickCapabilities()
    snap = fetch_snapshot(conn, caps)  # type: ignore[arg-type]
    assert len(conn.sent) == 2
    assert "SHOW GLOBAL STATUS" in conn.sent[0]
    assert caps.combined == "ok"
    assert snap.gauge("Com_select") == 6385.0  # Com_* stay on SHOW GLOBAL STATUS
    assert snap.var("max_connections") == "4000"
    assert snap.history_list_length == 4872
    assert snap.lock_extras == [("Blocked sessions", "0")]


def test_combined_and_separate_reads_give_the_same_values() -> None:
    """The same server state read both ways yields the same snapshot values."""
    waits = [_wait_row(7), _wait_row(3)]
    combined = fetch_snapshot(  # type: ignore[arg-type]
        _TickConnection({"status": _STATUS, "combined": _combined_rows(2, 7)}),
        TickCapabilities(),
    )
    separate = fetch_snapshot(  # type: ignore[arg-type]
        _TickConnection({"status": _STATUS, "variables": _VARS}, waits=waits),
        TickCapabilities(combined="unsupported"),
    )
    assert combined.status == separate.status
    assert combined.variables == separate.variables
    assert combined.history_list_length == separate.history_list_length
    assert combined.lock_extras == separate.lock_extras
    assert combined.lock_extras == [("Blocked sessions", "2"), ("Longest wait", "7s")]


def test_structural_error_falls_back_and_is_remembered() -> None:
    denied = me.ProgrammingError(msg="no sys", errno=1146)
    conn = _TickConnection({"status": _STATUS, "variables": _VARS, "combined": denied})
    caps = TickCapabilities()
    snap = fetch_snapshot(conn, caps)  # type: ignore[arg-type]
    assert caps.combined == "unsupported" and caps.reason == "errno=1146"
    assert snap.var("max_connections") == "4000" and snap.history_list_length == 4872
    first = len(conn.sent)
    assert first == 5  # status, failed select, variables, history, locks
    fetch_snapshot(conn, caps)  # type: ignore[arg-type]
    assert len(conn.sent) - first == 3  # status, history, locks; variables cached


def test_reduced_reader_refreshes_variables_every_n_ticks() -> None:
    conn = _TickConnection({"status": _STATUS, "variables": _VARS})
    caps = TickCapabilities(combined="unsupported")
    for _ in range(VARIABLES_REFRESH_TICKS + 2):
        fetch_snapshot(conn, caps)  # type: ignore[arg-type]
    reads = sum("SHOW GLOBAL VARIABLES" in s for s in conn.sent)
    assert reads == 2


def test_transient_error_uses_separate_reads_once_and_retries() -> None:
    timeout = me.DatabaseError(msg="max_execution_time exceeded", errno=3024)
    conn = _TickConnection({"status": _STATUS, "variables": _VARS, "combined": timeout})
    caps = TickCapabilities()
    fetch_snapshot(conn, caps)  # type: ignore[arg-type]
    assert caps.combined == "unknown"
    conn._script["combined"] = _combined_rows()
    before = len(conn.sent)
    fetch_snapshot(conn, caps)  # type: ignore[arg-type]
    assert caps.combined == "ok" and len(conn.sent) - before == 2


def test_lost_connection_in_the_combined_select_is_raised() -> None:
    gone = me.OperationalError(msg="Lost connection", errno=2013)
    conn = _TickConnection({"status": _STATUS, "combined": gone})
    with pytest.raises(me.OperationalError):
        fetch_snapshot(conn, TickCapabilities())  # type: ignore[arg-type]
