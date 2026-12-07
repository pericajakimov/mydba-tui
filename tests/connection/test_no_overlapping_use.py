"""Stress test: no connection is ever used by two threads at the same time.

The MySQL C driver segfaults when two threads use one connection at once. With
three connections, the sampler thread, several Administration load workers, the
UI thread, and a Workspace batch run together here against fake connections that
fail loudly on overlapping use. The guards must keep each connection exclusive.
"""

import threading
import time
from typing import Any
from unittest.mock import patch

from mydba_tui.connection.connector import ConnectionResult
from mydba_tui.connection.guard import ConnectionBusyError
from mydba_tui.connection.roles import ConnectionRole
from mydba_tui.services.monitoring import Snapshot
from mydba_tui.services.monitoring_sampler import MonitoringSampler


class _StrictRaw:
    """A driver connection that records any overlapping use."""

    def __init__(self, name: str) -> None:
        self.name = name
        self._inside = 0
        self._lock = threading.Lock()
        self.overlaps = 0
        self.calls = 0
        self.threads: set[str] = set()

    def use(self) -> None:
        with self._lock:
            self._inside += 1
            if self._inside > 1:
                self.overlaps += 1
            self.calls += 1
            self.threads.add(threading.current_thread().name)
        time.sleep(0.001)
        with self._lock:
            self._inside -= 1

    def cursor(self, *args: Any, **kwargs: Any) -> "_StrictCursor":
        return _StrictCursor(self)

    def close(self) -> None:
        pass


class _StrictCursor:
    def __init__(self, raw: _StrictRaw) -> None:
        self._raw = raw
        self.description = None
        self.rowcount = 0

    def execute(self, sql: str) -> None:
        self._raw.use()

    def fetchall(self) -> list[Any]:
        self._raw.use()
        return []

    def fetchone(self) -> None:
        self._raw.use()

    def close(self) -> None:
        pass


def _conn(role: ConnectionRole) -> tuple[ConnectionResult, _StrictRaw]:
    raw = _StrictRaw(role.value)
    return ConnectionResult(raw, None, role, 1), raw  # type: ignore[arg-type]


def test_three_connections_under_load_never_overlap() -> None:
    workspace, w_raw = _conn(ConnectionRole.WORKSPACE)
    ui, u_raw = _conn(ConnectionRole.UI)
    monitoring, m_raw = _conn(ConnectionRole.MONITORING)

    def fake_snapshot(raw: Any, caps: Any = None) -> Snapshot:
        raw.cursor().execute("SHOW GLOBAL STATUS")
        return Snapshot(status={"queries": 1.0}, taken_at=time.perf_counter())

    def fake_replication(raw: Any, info: Any = None) -> Any:
        raw.cursor().execute("SHOW REPLICA STATUS")
        return type("R", (), {"channels": []})()

    def fake_locks(raw: Any) -> list[Any]:
        raw.cursor().execute("SELECT locks")
        return []

    stop = threading.Event()
    errors: list[BaseException] = []

    def guarded(fn: Any) -> Any:
        def run() -> None:
            try:
                while not stop.is_set():
                    fn()
            except BaseException as exc:
                errors.append(exc)

        return run

    def admin_load(conn: ConnectionResult) -> None:
        # What an Administration worker does: hold the guard while fetching.
        with conn.guard.hold():
            cur = conn.connection.cursor()
            cur.execute("SELECT 1")
            cur.fetchall()

    def workspace_batch() -> None:
        with workspace.guard.hold():  # the user's statement holds the connection
            for _ in range(3):
                workspace.connection.cursor().execute("SELECT SLEEP(0)")

    def ui_queries() -> None:
        try:
            ui.connection.cursor().execute("SELECT 1")  # UI thread: details, kills
        except ConnectionBusyError:
            pass

    with (
        patch("mydba_tui.services.monitoring_sampler.fetch_snapshot", fake_snapshot),
        patch("mydba_tui.services.replication.fetch_replication", fake_replication),
        patch("mydba_tui.services.locks.fetch_lock_waits", fake_locks),
    ):
        sampler = MonitoringSampler()
        sampler.start(monitoring, 0.002)
        threads = [
            threading.Thread(target=guarded(lambda: admin_load(monitoring)), name=f"admin-{i}")
            for i in range(4)
        ]
        threads.append(threading.Thread(target=guarded(workspace_batch), name="workspace"))
        threads.append(threading.Thread(target=guarded(lambda: admin_load(ui)), name="ui-worker"))
        for t in threads:
            t.start()
        end = time.time() + 1.0
        while time.time() < end:
            ui_queries()  # the "UI thread" is this one
            time.sleep(0.001)
        stop.set()
        for t in threads:
            t.join(5)
        sampler.stop()

    assert errors == []
    assert (w_raw.overlaps, u_raw.overlaps, m_raw.overlaps) == (0, 0, 0)
    # Everything actually ran, on the roles it should.
    assert m_raw.calls > 10 and w_raw.calls > 3 and u_raw.calls > 3
    assert "mydba-monitoring" in m_raw.threads and any(t.startswith("admin") for t in m_raw.threads)
    assert w_raw.threads == {"workspace"}  # only the Workspace worker touched the user's session
