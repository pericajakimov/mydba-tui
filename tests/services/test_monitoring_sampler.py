"""Tests for the background Monitoring sampler and its history store."""

import threading
import time
from typing import Any
from unittest.mock import MagicMock, patch

from mysql.connector import errors as me

from mydba_tui.connection.connector import ConnectionResult
from mydba_tui.connection.roles import ConnectionRole
from mydba_tui.services.monitoring import Snapshot
from mydba_tui.services.monitoring_sampler import MonitoringHistory, MonitoringSampler
from mydba_tui.services.monitoring_specs import HISTORY_SECONDS, VIEW_SPECS


def _snap(queries: float, at: float, **extra: float) -> Snapshot:
    status = {"queries": queries, "threads_connected": 7.0, "innodb_rows_read": queries * 2}
    status.update(extra)
    return Snapshot(status=status, variables={"max_connections": "100"}, taken_at=at)


class Env:
    """Patches the three readers so no server is needed."""

    def __init__(self, snapshots: list[Any] | None = None) -> None:
        self.snapshots = snapshots
        self.calls = 0
        self.n = 0

    def fetch_snapshot(self, raw: Any, caps: Any = None) -> Snapshot:
        self.calls += 1
        self.n += 1
        if self.snapshots:
            item = self.snapshots.pop(0)
            if isinstance(item, Exception):
                raise item
            return item  # type: ignore[no-any-return]
        return _snap(self.n * 100.0, self.n * 10.0)

    def __enter__(self) -> "Env":
        self._patches = [
            patch("mydba_tui.services.monitoring_sampler.fetch_snapshot", self.fetch_snapshot),
            patch(
                "mydba_tui.services.replication.fetch_replication",
                return_value=MagicMock(channels=[]),
            ),
            patch("mydba_tui.services.locks.fetch_lock_waits", return_value=[]),
        ]
        for p in self._patches:
            p.start()
        return self

    def __exit__(self, *exc: object) -> None:
        for p in self._patches:
            p.stop()


def _conn(role: ConnectionRole = ConnectionRole.MONITORING) -> ConnectionResult:
    return ConnectionResult(MagicMock(), None, role, 9)


def test_one_snapshot_per_tick_feeds_every_view() -> None:
    sampler = MonitoringSampler()
    conn = _conn()
    with Env() as env:
        assert sampler.sample_once(conn)  # seeds only
        view = sampler.history.view()
        assert all(not s for d in view.series.values() for s in d.values())
        assert sampler.sample_once(conn)
    assert env.calls == 2  # one snapshot query per tick, not one per sub-tab
    view = sampler.history.view()
    assert set(view.series) == set(VIEW_SPECS)
    assert view.series["mon-overview"]["qps"] == [10.0]  # (200-100)/(20-10)
    assert view.series["mon-throughput"]["selects"] == [0.0]
    assert view.series["mon-locks"]["row_lock_current"] == [0.0]
    assert view.lock_extras == [("Blocked sessions", "0")]
    assert view.last is not None and view.samples == 2


def test_history_is_capped_to_thirty_minutes_for_the_interval() -> None:
    history = MonitoringHistory()
    cap = HISTORY_SECONDS // 600
    for i in range(cap + 10):
        history.record(_snap(i * 10.0, float(i)), 600, [], None, None)
    assert len(history.view().series["mon-overview"]["qps"]) == cap


def test_connection_lost_is_reported_once_per_tick_and_recorded() -> None:
    lost: list[tuple[Any, Any]] = []
    sampler = MonitoringSampler(on_lost=lambda err, role: lost.append((err, role)))
    err = me.OperationalError(msg="Lost connection", errno=2013)
    with Env([err]):
        assert sampler.sample_once(_conn()) is False
    assert len(lost) == 1
    assert lost[0][0].is_connection_lost and lost[0][1] is ConnectionRole.MONITORING
    assert sampler.history.view().error is not None


def test_unavailable_snapshot_records_the_error_without_losing_the_connection() -> None:
    from mydba_tui.services.errors import classify

    lost: list[Any] = []
    sampler = MonitoringSampler(on_lost=lambda *a: lost.append(a))
    bad = Snapshot(available=False, error=classify(me.DatabaseError(msg="denied", errno=1227), "x"))
    with Env([bad]):
        assert sampler.sample_once(_conn()) is False
    assert lost == []
    assert sampler.history.view().error is not None


def test_non_lost_replication_error_is_kept_for_the_replication_tab() -> None:
    sampler = MonitoringSampler()
    with Env():
        with patch(
            "mydba_tui.services.replication.fetch_replication",
            side_effect=me.DatabaseError(msg="denied", errno=1227),
        ):
            assert sampler.sample_once(_conn())
    view = sampler.history.view()
    assert view.replication_error is not None and view.replication is None


def test_busy_connection_skips_the_tick_on_the_ui_thread() -> None:
    sampler = MonitoringSampler()
    conn = _conn()
    held, release = threading.Event(), threading.Event()

    def holder() -> None:
        with conn.guard.hold():
            held.set()
            release.wait(5)

    t = threading.Thread(target=holder)
    t.start()
    held.wait(5)
    with Env() as env:
        assert sampler.sample_once(conn) is False  # UI thread never waits
    assert env.calls == 0
    release.set()
    t.join()


def _wait_for(cond: Any, timeout: float = 5.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_thread_samples_pauses_resumes_and_stops() -> None:
    updates: list[int] = []
    sampler = MonitoringSampler(on_update=lambda: updates.append(1))
    with Env():
        sampler.start(_conn(), 0.02)
        assert _wait_for(lambda: sampler.history.view().samples >= 3)
        sampler.pause()
        time.sleep(0.1)
        frozen = sampler.history.view().samples
        time.sleep(0.15)
        assert sampler.history.view().samples == frozen  # paused: no sampling
        sampler.sample_now()  # R still samples while paused
        assert _wait_for(lambda: sampler.history.view().samples == frozen + 1)
        sampler.resume()
        assert _wait_for(lambda: sampler.history.view().samples >= frozen + 3)
        sampler.stop()
    assert not sampler.running
    assert updates


def test_blocked_ticks_are_skipped_and_connection_can_be_swapped() -> None:
    blocked = {"v": True}
    sampler = MonitoringSampler(is_blocked=lambda: blocked["v"])
    with Env() as env:
        sampler.start(_conn(), 0.02)
        time.sleep(0.15)
        assert env.calls == 0  # waiting for the supervisor to restore the connection
        blocked["v"] = False
        sampler.set_connection(_conn())
        assert _wait_for(lambda: env.calls >= 2)
        sampler.set_connection(None)  # fallback: the thread idles
        time.sleep(0.1)
        calls = env.calls
        time.sleep(0.15)
        assert env.calls == calls
        sampler.stop()


def test_interval_change_wakes_the_wait() -> None:
    sampler = MonitoringSampler()
    with Env():
        sampler.start(_conn(), 60)  # would wait a minute
        assert _wait_for(lambda: sampler.history.view().samples >= 1)
        sampler.set_interval(0.02)
        assert _wait_for(lambda: sampler.history.view().samples >= 3)
        sampler.stop()


# --- Replication only on a replica (remote-connection-speed) ---


def _sample_with(server_info: Any) -> MagicMock:
    sampler = MonitoringSampler(server_info=lambda: server_info)
    with Env():
        with patch("mydba_tui.services.replication.fetch_replication") as fetch:
            fetch.return_value = MagicMock(channels=[])
            assert sampler.sample_once(_conn())
    return fetch


def test_no_replication_read_without_replica_channels() -> None:
    from mydba_tui.server import ServerInfo

    for role in ("", "primary", "writer", "reader"):
        info = ServerInfo(role=role, replica_channels=0, replica_hosts=("10.0.0.5",))
        assert _sample_with(info).call_count == 0, role


def test_replica_reads_only_the_channels() -> None:
    from mydba_tui.server import ServerInfo

    info = ServerInfo(role="replica", version="8.4.10", replica_channels=1)
    fetch = _sample_with(info)
    assert fetch.call_count == 1
    assert fetch.call_args.kwargs["scope"] == "channels"


def test_aurora_binlog_replica_is_sampled() -> None:
    from mydba_tui.server import ServerInfo

    info = ServerInfo(role="writer", aurora_version="3.12.0", replica_channels=1)
    assert _sample_with(info).call_count == 1


def test_snapshot_lock_extras_are_used_without_another_read() -> None:
    sampler = MonitoringSampler()
    snap = _snap(100.0, 1.0)
    snap.lock_extras = [("Blocked sessions", "3"), ("Longest wait", "9s")]
    with Env([snap]):
        with patch("mydba_tui.services.locks.fetch_lock_waits") as waits:
            assert sampler.sample_once(_conn())
    assert waits.call_count == 0
    assert sampler.history.view().lock_extras == snap.lock_extras


def test_capabilities_are_kept_on_the_connection() -> None:
    from mydba_tui.services.monitoring import TickCapabilities

    seen: list[Any] = []
    conn = _conn()

    def fake(raw: Any, caps: Any = None) -> Snapshot:
        seen.append(caps)
        return _snap(1.0, float(len(seen)))

    with Env():
        with patch("mydba_tui.services.monitoring_sampler.fetch_snapshot", fake):
            sampler = MonitoringSampler()
            sampler.sample_once(conn)
            sampler.sample_once(conn)
    assert isinstance(seen[0], TickCapabilities) and seen[0] is seen[1]
    assert conn.tick_capabilities is seen[0]
    assert (
        ConnectionResult(MagicMock(), None, ConnectionRole.MONITORING, 1).tick_capabilities is None
    )
