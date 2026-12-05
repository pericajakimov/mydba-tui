"""Tests for the single-connection guard.

Regression for a hard crash: the mysql-connector C extension segfaults when the
UI thread queries the shared connection while the SQL Workspace worker thread is
inside a statement on it.
"""

import threading
from unittest.mock import MagicMock

import pytest

from mydba_tui.connection import ConnectionBusyError, ConnectionResult
from mydba_tui.connection.guard import ConnectionGuard, GuardedConnection, GuardedCursor
from mydba_tui.services.errors import ErrorCategory, classify


def _hold_in_worker(
    guard: ConnectionGuard,
) -> tuple[threading.Event, threading.Event, threading.Thread]:
    """Start a worker thread that holds the guard until released."""
    held = threading.Event()
    release = threading.Event()

    def worker() -> None:
        with guard.hold():
            held.set()
            release.wait(5)

    thread = threading.Thread(target=worker)
    thread.start()
    assert held.wait(5)
    return held, release, thread


def test_ui_thread_gets_busy_instead_of_concurrent_use() -> None:
    raw = MagicMock()
    result = ConnectionResult(raw)
    _, release, thread = _hold_in_worker(result.guard)
    try:
        assert result.is_busy()
        with pytest.raises(ConnectionBusyError):
            result.connection.cursor(buffered=True)
        raw.cursor.assert_not_called()  # the driver was never touched concurrently
    finally:
        release.set()
        thread.join()
    assert not result.is_busy()
    result.connection.cursor(buffered=True)
    raw.cursor.assert_called_once_with(buffered=True)


def test_cursor_calls_and_attribute_reads_are_guarded() -> None:
    raw = MagicMock()
    result = ConnectionResult(raw)
    cursor = result.connection.cursor()
    assert isinstance(cursor, GuardedCursor)
    _, release, thread = _hold_in_worker(result.guard)
    try:
        with pytest.raises(ConnectionBusyError):
            cursor.execute("SELECT 1")
        with pytest.raises(ConnectionBusyError):
            _ = cursor.description
        with pytest.raises(ConnectionBusyError):
            _ = result.connection.database  # a property that queries on the C driver
    finally:
        release.set()
        thread.join()
    raw.cursor.return_value.execute.assert_not_called()


def test_worker_thread_waits_instead_of_failing() -> None:
    guard = ConnectionGuard()
    order: list[str] = []
    with guard.hold():  # the main thread holds it

        def worker() -> None:
            with guard.hold():
                order.append("worker")

        thread = threading.Thread(target=worker)
        thread.start()
        thread.join(0.2)
        assert thread.is_alive()  # waiting, not raising
        order.append("main")
    thread.join(5)
    assert order == ["main", "worker"]


def test_hold_is_reentrant_on_the_same_thread() -> None:
    raw = MagicMock()
    result = ConnectionResult(raw)
    with result.guard.hold():
        result.connection.cursor().execute("SELECT 1")  # nested acquire, same thread
    raw.cursor.return_value.execute.assert_called_once_with("SELECT 1")


def test_iterating_a_guarded_cursor_yields_rows() -> None:
    raw_cursor = MagicMock()
    raw_cursor.fetchone.side_effect = [(1,), (2,), None]
    cursor = GuardedCursor(raw_cursor, ConnectionGuard())
    assert list(cursor) == [(1,), (2,)]


def test_guarded_connection_exposes_raw() -> None:
    raw = MagicMock()
    assert GuardedConnection(raw, ConnectionGuard()).raw is raw


def test_close_while_busy_raises_and_leaves_connection_open() -> None:
    raw = MagicMock()
    result = ConnectionResult(raw)
    _, release, thread = _hold_in_worker(result.guard)
    try:
        with pytest.raises(ConnectionBusyError):
            result.close()
        raw.close.assert_not_called()
    finally:
        release.set()
        thread.join()
    result.close()
    raw.close.assert_called_once()


def test_busy_error_classifies_as_busy_with_hint() -> None:
    err = classify(ConnectionBusyError(), "t")
    assert err.category is ErrorCategory.BUSY
    assert "still running in the SQL Workspace" in err.message
    assert err.hint.startswith("Wait for it to finish")
    assert not err.is_connection_lost


def test_busy_error_label() -> None:
    from mydba_tui.ui.errors import error_label

    assert error_label(classify(ConnectionBusyError(), "t")) == "Connection busy"
