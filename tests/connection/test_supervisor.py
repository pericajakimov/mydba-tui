"""Tests for the automatic reconnect supervisor (fake clock, no sleeping)."""

import threading
from typing import Any
from unittest.mock import MagicMock

from mysql.connector import errors as me

from mydba_tui.connection.connector import ConnectionResult
from mydba_tui.connection.roles import ConnectionRole as R
from mydba_tui.connection.supervisor import (
    BACKOFF_SECONDS,
    MAX_ATTEMPTS,
    ReconnectSupervisor,
)


class Harness:
    """Runs a supervisor with instant waits and records every callback."""

    def __init__(self, outcomes: list[Any]) -> None:
        self.outcomes = list(outcomes)  # exceptions raise, anything else is returned
        self.waits: list[float] = []
        self.states: list[tuple[R, int, int]] = []
        self.restored: list[tuple[R, ConnectionResult]] = []
        self.gave_up: list[tuple[R, Any]] = []
        self.done = threading.Event()
        cset = MagicMock()
        cset.open_role.side_effect = self._open
        self.cset = cset
        self.sup = ReconnectSupervisor(
            cset,
            post=lambda fn, *a: fn(*a),
            on_state=lambda *a: self.states.append(a),
            on_restored=self._restored,
            on_gave_up=self._gave_up,
            wait=self._wait,
        )

    def _wait(self, seconds: float) -> bool:
        self.waits.append(seconds)
        return False

    def _open(self, role: R) -> ConnectionResult:
        out = self.outcomes.pop(0)
        if isinstance(out, Exception):
            raise out
        return out

    def _restored(self, role: R, result: ConnectionResult) -> None:
        self.restored.append((role, result))
        self.done.set()

    def _gave_up(self, role: R, err: Any) -> None:
        self.gave_up.append((role, err))
        self.done.set()

    def run(self, role: R = R.UI) -> None:
        assert self.sup.notify_lost(role)
        assert self.done.wait(5), "supervisor did not finish"
        self.sup.stop()


def _lost(errno: int = 2013) -> Exception:
    return me.OperationalError(msg="Lost connection", errno=errno)


def _result(role: R = R.UI) -> ConnectionResult:
    return ConnectionResult(MagicMock(), None, role, 55)


def test_schedule_is_1_2_4_8_then_15() -> None:
    h = Harness([_lost()] * (MAX_ATTEMPTS - 1) + [_result()])
    h.run()
    assert h.waits == [1, 2, 4, 8, 15, 15, 15, 15, 15, 15]
    assert h.waits[: len(BACKOFF_SECONDS)] == list(BACKOFF_SECONDS)
    assert sum(h.waits) < 130  # about two minutes
    assert [s[1] for s in h.states] == list(range(1, MAX_ATTEMPTS + 1))
    assert len(h.restored) == 1 and h.restored[0][0] is R.UI


def test_success_on_first_attempt() -> None:
    h = Harness([_result()])
    h.run()
    assert h.waits == [1]
    assert h.states == [(R.UI, 1, MAX_ATTEMPTS)]
    assert not h.gave_up


def test_gives_up_after_ten_attempts_with_the_last_error() -> None:
    h = Harness([_lost()] * MAX_ATTEMPTS)
    h.run()
    assert len(h.waits) == MAX_ATTEMPTS
    assert not h.restored
    role, err = h.gave_up[0]
    assert role is R.UI and err is not None and err.is_connection_lost


def test_stops_at_once_on_access_errors() -> None:
    for errno in (1045, 1044, 3118, 1862, 1820):
        h = Harness([_lost(), me.DatabaseError(msg="denied", errno=errno)])
        h.run()
        assert len(h.waits) == 2, errno
        assert h.gave_up and h.gave_up[0][1].category.value == "access_denied"


def test_workspace_role_is_never_retried() -> None:
    h = Harness([])
    assert h.sup.notify_lost(R.WORKSPACE) is False
    h.sup.stop()
    assert h.waits == []


def test_same_role_is_not_queued_twice() -> None:
    gate = threading.Event()
    h = Harness([_result()])
    original = h._wait

    def slow_wait(seconds: float) -> bool:
        gate.wait(2)
        return original(seconds)

    h.sup._wait = slow_wait
    assert h.sup.notify_lost(R.UI) is True
    assert h.sup.notify_lost(R.UI) is False
    assert h.sup.is_retrying(R.UI)
    gate.set()
    assert h.done.wait(5)
    h.sup.stop()


def test_ui_then_monitoring_are_retried_one_after_the_other() -> None:
    h = Harness([_result(R.UI), _result(R.MONITORING)])
    done_count = []

    def restored(role: R, result: ConnectionResult) -> None:
        h.restored.append((role, result))
        done_count.append(role)
        if len(done_count) == 2:
            h.done.set()

    h.sup._on_restored = restored
    h.sup.notify_lost(R.UI)
    h.sup.notify_lost(R.MONITORING)
    assert h.done.wait(5)
    h.sup.stop()
    assert [r for r, _ in h.restored] == [R.UI, R.MONITORING]


def test_stop_interrupts_a_wait() -> None:
    cset = MagicMock()
    sup = ReconnectSupervisor(
        cset,
        post=lambda fn, *a: fn(*a),
        on_state=lambda *a: None,
        on_restored=lambda *a: None,
        on_gave_up=lambda *a: None,
    )  # real Event.wait, 1 s first delay
    sup.notify_lost(R.UI)
    sup.stop()
    cset.open_role.assert_not_called()
    assert sup.notify_lost(R.MONITORING) is False  # stopped


def test_result_discarded_and_closed_when_stopped_during_connect() -> None:
    h = Harness([])
    result = _result()
    closed = []
    result.close = lambda: closed.append(True)  # type: ignore[method-assign]
    called = threading.Event()

    def open_role(role: R) -> ConnectionResult:
        h.sup._stop.set()  # the set was replaced while the connect was in flight
        called.set()
        return result

    h.cset.open_role.side_effect = open_role
    h.sup.notify_lost(R.UI)
    assert called.wait(5)
    h.sup.stop()
    assert closed == [True]
    assert not h.restored
