"""Tests for the InnoDB status service."""

from typing import Any

import pytest
from mysql.connector import errors as me

from mydba_tui.services.innodb_status import (
    HLL_ERROR,
    HLL_WARN,
    TRX_AGE_ERROR_SECONDS,
    TRX_AGE_WARN_SECONDS,
    DeadlockInfo,
    HistoryListInfo,
    InnoDbStatus,
    TrxSummary,
    compute_verdict,
    fetch_innodb_status,
    parse_deadlock,
    parse_history_list_length,
    split_deadlock_blocks,
    threshold_level,
)
from mydba_tui.services.sql_loader import load_sql

STATUS_80 = """=====================================
2026-11-29 10:20:00 0x7f00 INNODB MONITOR OUTPUT
=====================================
------------------------
LATEST DETECTED DEADLOCK
------------------------
2026-11-29 10:15:02 140234567890123
*** (1) TRANSACTION:
TRANSACTION 4711, ACTIVE 3 sec starting index read
mysql tables in use 1, locked 1
LOCK WAIT 3 lock struct(s), heap size 1128, 2 row lock(s)
MySQL thread id 12, OS thread handle 1402, query id 99 localhost app updating
UPDATE orders SET status = 'x' WHERE id = 1
*** (1) HOLDS THE LOCK(S):
RECORD LOCKS space id 5 page no 4 n bits 72 index PRIMARY of table `shop`.`orders`
*** (2) TRANSACTION:
TRANSACTION 4712, ACTIVE 4 sec starting index read
MySQL thread id 13, OS thread handle 1403, query id 100 localhost app updating
UPDATE orders SET status = 'y' WHERE id = 2
*** (2) HOLDS THE LOCK(S):
RECORD LOCKS space id 5 page no 5
*** WE ROLL BACK TRANSACTION (2)
------------
TRANSACTIONS
------------
Trx id counter 4800
Purge done for trx's n:o < 4700 undo n:o < 0 state: running
History list length 321
"""

STATUS_NO_DEADLOCK = """------------
TRANSACTIONS
------------
Trx id counter 10
History list length 7
"""


def test_threshold_level_boundaries() -> None:
    assert threshold_level(0, 10, 100) == "ok"
    assert threshold_level(9, 10, 100) == "ok"
    assert threshold_level(10, 10, 100) == "warn"
    assert threshold_level(99, 10, 100) == "warn"
    assert threshold_level(100, 10, 100) == "error"


def test_parse_history_list_length() -> None:
    assert parse_history_list_length(STATUS_80) == 321
    assert parse_history_list_length("nothing here") is None
    assert parse_history_list_length("") is None


def test_parse_deadlock_extracts_summary() -> None:
    info = parse_deadlock(STATUS_80)
    assert info.available and info.found
    assert info.timestamp == "2026-11-29 10:15:02"
    assert info.transactions == 2
    assert info.rolled_back == 2
    assert info.text.startswith("2026-11-29 10:15:02")
    assert "WE ROLL BACK TRANSACTION (2)" in info.text
    assert "TRANSACTIONS" not in info.text


def test_parse_deadlock_none_recorded() -> None:
    info = parse_deadlock(STATUS_NO_DEADLOCK)
    assert info.available and not info.found


@pytest.mark.parametrize("text", ["", "garbage\n\x00 text", "-----\nLATEST DETECTED DEADLOCK\n"])
def test_parse_deadlock_never_raises(text: str) -> None:
    info = parse_deadlock(text)
    assert isinstance(info, DeadlockInfo)


def test_parse_deadlock_truncated_section_keeps_raw_text() -> None:
    text = (
        "------------------------\nLATEST DETECTED DEADLOCK\n------------------------\n"
        "2026-11-29 10:15:02 0x1\n*** (1) TRANSACTION:\nTRANSACTION 1, ACTIV"
    )
    info = parse_deadlock(text)
    assert info.found
    assert info.transactions == 1
    assert info.rolled_back is None
    assert "ACTIV" in info.text


def test_parse_deadlock_old_timestamp_degrades() -> None:
    text = (
        "------------------------\nLATEST DETECTED DEADLOCK\n------------------------\n"
        "241129 10:15:02\n*** (1) TRANSACTION:\nx\n*** WE ROLL BACK TRANSACTION (1)\n"
    )
    info = parse_deadlock(text)
    assert info.found
    assert info.timestamp == ""
    assert info.rolled_back == 1
    assert "241129" in info.text


def test_split_deadlock_blocks_marks_statements() -> None:
    blocks = split_deadlock_blocks(parse_deadlock(STATUS_80).text)
    sql = [chunk for kind, chunk in blocks if kind == "sql"]
    assert sql == [
        "UPDATE orders SET status = 'x' WHERE id = 1",
        "UPDATE orders SET status = 'y' WHERE id = 2",
    ]
    assert blocks[0][0] == "text"
    joined = "\n".join(chunk for _, chunk in blocks)
    assert "WE ROLL BACK TRANSACTION (2)" in joined


def test_split_deadlock_blocks_without_thread_line_is_single_text() -> None:
    assert split_deadlock_blocks("just\nsome text") == [("text", "just\nsome text")]
    assert split_deadlock_blocks("") == []


def test_trx_summary_sql_is_tagged_and_header_stripped() -> None:
    sql = load_sql("admin/innodb_trx_summary.sql")
    assert sql.startswith("/* mydba */ SELECT")
    assert "Called from" not in sql


# --- Fake connection --------------------------------------------------------


class _Boom(me.DatabaseError):
    def __init__(self, msg: str, errno: int | None = None) -> None:
        super().__init__(msg, errno=errno if errno is not None else -1)


class _FakeCursor:
    def __init__(self, routes: dict[str, Any], log: list[str]) -> None:
        self._routes = routes
        self._log = log
        self._result: tuple[list[str], list[tuple[Any, ...]]] = ([], [])
        self.description: list[tuple[str]] = []

    def execute(self, sql: str) -> None:
        self._log.append(sql)
        for key, value in self._routes.items():
            if key in sql:
                if isinstance(value, Exception):
                    raise value
                cols, rows = value
                self.description = [(c,) for c in cols]
                self._result = (cols, rows)
                return
        raise AssertionError(f"unrouted SQL: {sql}")

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._result[1]

    def close(self) -> None:
        pass


class _FakeConnection:
    def __init__(self, routes: dict[str, Any]) -> None:
        self.routes = routes
        self.executed: list[str] = []

    def cursor(self, buffered: bool = False) -> _FakeCursor:
        return _FakeCursor(self.routes, self.executed)


_TRX_COLS = ["total", "lock_wait", "oldest_age_seconds", "oldest_conn_id"]


def _routes(**overrides: Any) -> dict[str, Any]:
    routes: dict[str, Any] = {
        "trx_rseg_history_len": (["COUNT"], [(12345,)]),
        "lock_deadlocks": (["COUNT"], [(4,)]),
        "information_schema.innodb_trx": (_TRX_COLS, [(3, 1, 125, 412)]),
        "SHOW ENGINE INNODB STATUS": (["Type", "Name", "Status"], [("InnoDB", "", STATUS_80)]),
    }
    routes.update(overrides)
    return {"hll_count": _combined_route(routes), **routes}


def _combined_route(routes: dict[str, Any]) -> Any:
    """The combined counters select, built from the separate routes.

    It fails when any of its parts fails (the service then reads the parts one by
    one, so each keeps its own error), like the server does.
    """
    parts = [routes["trx_rseg_history_len"], routes["lock_deadlocks"]]
    parts.append(routes["information_schema.innodb_trx"])
    for part in parts:
        if isinstance(part, Exception):
            return part
    hll_rows, dl_rows, trx_rows = (p[1] for p in parts)
    hll = hll_rows[0][0] if hll_rows else None
    deadlocks = dl_rows[0][0] if dl_rows else None
    cols = ["hll_count", "deadlock_count", *_TRX_COLS]
    return (cols, [(hll, deadlocks, *trx_rows[0])])


def test_fetch_all_sources_ok() -> None:
    conn = _FakeConnection(_routes())
    status = fetch_innodb_status(conn)  # type: ignore[arg-type]
    assert status.history_list.length == 12345
    assert status.history_list.source == "innodb_metrics"
    assert status.transactions.available
    assert (status.transactions.total, status.transactions.lock_wait) == (3, 1)
    assert status.transactions.oldest_age_seconds == 125
    assert status.transactions.oldest_conn_id == 412
    assert status.deadlock.found
    assert status.deadlock.total_since_startup == 4
    assert all(sql.startswith("/* mydba */") for sql in conn.executed)
    assert sum("SHOW ENGINE INNODB STATUS" in s for s in conn.executed) == 1


def test_fetch_hll_falls_back_to_status_text() -> None:
    routes = _routes(trx_rseg_history_len=(["COUNT"], []))
    status = fetch_innodb_status(_FakeConnection(routes))  # type: ignore[arg-type]
    assert status.history_list.length == 321
    assert status.history_list.source == "innodb status"


def test_fetch_process_privilege_missing() -> None:
    denied = _Boom(
        "Access denied; you need (at least one of) the PROCESS privilege(s) for this operation",
        1227,
    )
    routes = _routes(
        **{
            "information_schema.innodb_trx": denied,
            "SHOW ENGINE INNODB STATUS": denied,
        }
    )
    status = fetch_innodb_status(_FakeConnection(routes))  # type: ignore[arg-type]
    assert status.history_list.length == 12345  # metrics still readable
    assert not status.transactions.available
    assert status.transactions.error == "requires the PROCESS privilege"
    assert not status.deadlock.available
    assert status.deadlock.error == "requires the PROCESS privilege"
    assert compute_verdict(status).level == "info"


def test_fetch_deadlock_metric_missing_is_omitted() -> None:
    routes = _routes(lock_deadlocks=_Boom("unknown metric"))
    status = fetch_innodb_status(_FakeConnection(routes))  # type: ignore[arg-type]
    assert status.deadlock.found
    assert status.deadlock.total_since_startup is None


def test_fetch_no_transactions() -> None:
    routes = _routes(**{"information_schema.innodb_trx": (_TRX_COLS, [(0, 0, None, None)])})
    status = fetch_innodb_status(_FakeConnection(routes))  # type: ignore[arg-type]
    assert status.transactions.available
    assert status.transactions.total == 0
    assert status.transactions.oldest_age_seconds == 0


def test_fetch_each_source_fails_independently() -> None:
    routes = {
        "hll_count": _Boom("combined"),
        "trx_rseg_history_len": _Boom("a"),
        "lock_deadlocks": _Boom("b"),
        "information_schema.innodb_trx": _Boom("c"),
        "SHOW ENGINE INNODB STATUS": _Boom("d"),
    }
    status = fetch_innodb_status(_FakeConnection(routes))  # type: ignore[arg-type]
    assert status.history_list.length is None
    assert status.transactions.error == "c"
    assert status.deadlock.error == "d"


# --- Verdict ----------------------------------------------------------------


def _status(
    hll: int | None = 10,
    total: int = 0,
    lock_wait: int = 0,
    age: int = 0,
) -> InnoDbStatus:
    return InnoDbStatus(
        history_list=HistoryListInfo(length=hll, source="innodb_metrics"),
        transactions=TrxSummary(
            available=True, total=total, lock_wait=lock_wait, oldest_age_seconds=age
        ),
        deadlock=DeadlockInfo(available=True),
    )


def test_verdict_healthy() -> None:
    assert compute_verdict(_status()).level == "healthy"


def test_verdict_warn_hll() -> None:
    v = compute_verdict(_status(hll=HLL_WARN))
    assert v.level == "warn" and "History list" in v.text


def test_verdict_warn_lock_wait() -> None:
    assert compute_verdict(_status(total=2, lock_wait=1, age=1)).level == "warn"


def test_verdict_warn_and_error_transaction_age() -> None:
    assert compute_verdict(_status(total=1, age=TRX_AGE_WARN_SECONDS)).level == "warn"
    assert compute_verdict(_status(total=1, age=TRX_AGE_ERROR_SECONDS)).level == "error"


def test_verdict_error_hll() -> None:
    assert compute_verdict(_status(hll=HLL_ERROR)).level == "error"


def test_verdict_ignores_old_transaction_when_none_active() -> None:
    assert compute_verdict(_status(total=0, age=99999)).level == "healthy"


def test_fetch_connection_lost_is_raised_not_hidden() -> None:
    """A lost connection must reach the view; other failures stay per part."""
    routes = _routes(**{"information_schema.innodb_trx": _Boom("Lost connection", 2013)})
    with pytest.raises(me.DatabaseError):
        fetch_innodb_status(_FakeConnection(routes))  # type: ignore[arg-type]


# --- Round trips (remote-connection-speed) ---


def test_fetch_sends_two_statements_when_the_counters_select_works() -> None:
    conn = _FakeConnection(_routes())
    fetch_innodb_status(conn)  # type: ignore[arg-type]
    assert len(conn.executed) == 2
    assert "hll_count" in conn.executed[0]
    assert "SHOW ENGINE INNODB STATUS" in conn.executed[1]


def test_fallback_reads_each_part_and_is_remembered_for_the_connection() -> None:
    denied = _Boom(
        "Access denied; you need (at least one of) the PROCESS privilege(s) for this operation",
        1227,
    )
    routes = _routes(**{"information_schema.innodb_trx": denied})

    class _WeakConnection(_FakeConnection):
        pass

    conn = _WeakConnection(routes)
    first = fetch_innodb_status(conn)  # type: ignore[arg-type]
    assert first.history_list.length == 12345
    assert first.transactions.error == "requires the PROCESS privilege"
    sent_first = len(conn.executed)
    assert sent_first == 5  # failed counters select, then the four separate reads
    fetch_innodb_status(conn)  # type: ignore[arg-type]
    assert len(conn.executed) - sent_first == 4  # no second try on this connection
