"""
Background Monitoring sampler.

Samples the server on the Monitoring connection (``mydba-monitoring``) on its own
thread, whichever screen is shown, so the Monitoring graphs are already filled
when the user opens them (ADR-0008). It starts the first time the Monitoring
screen opens and then runs until disconnect, reconnect, or exit.

One snapshot per tick feeds every sub-tab (not one query per sub-tab). It is two
statements: ``SHOW GLOBAL STATUS`` and one combined select that also carries the
Locks sub-tab's blocked-session summary (``services/monitoring.py``). The
replica status is read in the same tick only when the server has replica
channels (``ServerInfo.replica_channels``), so a standalone server, a primary, or
an Aurora writer or reader sends no replication statement while sampling.

The history lives here (a thread-safe store), not in widgets, because the sampler
thread must never touch a widget and the widgets may not exist yet. The screen
reads copies from :class:`MonitoringHistory` and draws them.

The sampler is UI-free. The app gives it callbacks to learn about updates and
about a lost connection (both run on the sampler thread and must hand off to the
UI thread themselves).
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from mydba_tui.connection.connector import ConnectionResult
from mydba_tui.connection.guard import ConnectionBusyError
from mydba_tui.logging import log_error
from mydba_tui.logging.timing import timed
from mydba_tui.services.errors import DbError, classify
from mydba_tui.services.monitoring import Snapshot, TickCapabilities, fetch_snapshot
from mydba_tui.services.monitoring_specs import HISTORY_SECONDS, VIEW_SPECS


@dataclass
class HistoryView:
    """A copy of everything the screen needs to draw, taken under the lock."""

    interval: float
    last: Snapshot | None
    series: dict[str, dict[str, list[float]]]
    lock_extras: list[tuple[str, str]]
    replication: Any
    replication_error: DbError | None
    lag_series: list[int]
    error: DbError | None
    samples: int


class MonitoringHistory:
    """Thread-safe rolling history shared by the sampler and the screen."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._interval: float = 5
        self.reset()

    def reset(self) -> None:
        """Forget everything (new server session)."""
        with self._lock:
            self._interval = 5
            self._prev: Snapshot | None = None
            self._last: Snapshot | None = None
            self._series: dict[str, dict[str, list[float]]] = {
                view_id: {g.key: [] for g in spec.graphs} for view_id, spec in VIEW_SPECS.items()
            }
            self._lock_extras: list[tuple[str, str]] = []
            self._replication: Any = None
            self._replication_error: DbError | None = None
            self._lag_series: list[int] = []
            self._error: DbError | None = None
            self._samples = 0

    @staticmethod
    def _cap(interval: float) -> int:
        return max(int(HISTORY_SECONDS // max(interval, 1)), 2)

    def record(
        self,
        snapshot: Snapshot,
        interval: float,
        lock_extras: list[tuple[str, str]],
        replication: Any,
        replication_error: DbError | None,
    ) -> None:
        """Add one tick. Rates need a previous snapshot; the first only seeds it."""
        cap = self._cap(interval)
        with self._lock:
            self._interval = interval
            if self._prev is not None:
                for view_id, spec in VIEW_SPECS.items():
                    for graph in spec.graphs:
                        series = self._series[view_id][graph.key]
                        series.append(graph.value(self._prev, snapshot))
                        if len(series) > cap:
                            del series[: len(series) - cap]
            self._prev = snapshot
            self._last = snapshot
            self._lock_extras = lock_extras
            self._replication = replication
            self._replication_error = replication_error
            if replication is not None and replication.channels:
                lags = [
                    c.seconds_behind for c in replication.channels if c.seconds_behind is not None
                ]
                if lags:
                    self._lag_series.append(max(lags))
                    if len(self._lag_series) > cap:
                        del self._lag_series[: len(self._lag_series) - cap]
            self._error = None
            self._samples += 1

    def record_error(self, err: DbError) -> None:
        """Remember why the last tick produced nothing."""
        with self._lock:
            self._error = err

    def view(self) -> HistoryView:
        """A consistent copy for drawing."""
        with self._lock:
            return HistoryView(
                interval=self._interval,
                last=self._last,
                series={v: {k: list(s) for k, s in d.items()} for v, d in self._series.items()},
                lock_extras=list(self._lock_extras),
                replication=self._replication,
                replication_error=self._replication_error,
                lag_series=list(self._lag_series),
                error=self._error,
                samples=self._samples,
            )


@dataclass
class _Callbacks:
    on_update: Callable[[], None] = lambda: None
    on_lost: Callable[[DbError, Any], None] = lambda err, role: None
    is_blocked: Callable[[], bool] = lambda: False
    server_info: Callable[[], Any] = lambda: None


class MonitoringSampler:
    """Samples on a background thread and keeps the :class:`MonitoringHistory`."""

    def __init__(
        self,
        history: MonitoringHistory | None = None,
        *,
        on_update: Callable[[], None] | None = None,
        on_lost: Callable[[DbError, Any], None] | None = None,
        is_blocked: Callable[[], bool] | None = None,
        server_info: Callable[[], Any] | None = None,
    ) -> None:
        """Create a sampler (not started).

        Args:
            history: The store to fill (a new one by default).
            on_update: Called on the sampler thread after every tick.
            on_lost: ``(error, role)`` when a tick found the connection gone.
            is_blocked: True while ticks must be skipped (connection being restored).
            server_info: Returns the detected ServerInfo (for replication hints).
        """
        self.history = history or MonitoringHistory()
        self._cb = _Callbacks()
        if on_update:
            self._cb.on_update = on_update
        if on_lost:
            self._cb.on_lost = on_lost
        if is_blocked:
            self._cb.is_blocked = is_blocked
        if server_info:
            self._cb.server_info = server_info
        self._connection: ConnectionResult | None = None
        self._interval: float = 5
        self._paused = False
        self._force = False
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    # --- State ---

    @property
    def paused(self) -> bool:
        """True while live sampling is paused (``L``)."""
        return self._paused

    @property
    def interval(self) -> float:
        """Seconds between ticks."""
        return self._interval

    @property
    def running(self) -> bool:
        """True while the sampler thread is alive."""
        return self._thread is not None and self._thread.is_alive()

    # --- Control ---

    def start(self, connection: ConnectionResult | None, interval: float) -> None:
        """Start the thread (a no-op when it already runs)."""
        with self._lock:
            self._connection = connection
            self._interval = max(float(interval), 0.01)
            if self.running:
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="mydba-monitoring", daemon=True)
            self._thread.start()

    @property
    def stopped(self) -> bool:
        """True once ``stop`` was called (until ``start`` runs again)."""
        return self._stop.is_set()

    def stop(self, timeout: float = 2.0, *, wait: bool = True) -> threading.Thread | None:
        """Stop the thread (interrupts the wait, not a query already running).

        Args:
            timeout: How long to wait for the thread when ``wait`` is True.
            wait: False only signals the stop and returns the thread, so the UI
                thread never waits for a slow tick; the caller joins it elsewhere.

        Returns:
            The sampler thread (it may still be finishing a tick), or None.
        """
        self._stop.set()
        self._wake.set()
        thread = self._thread
        if wait and thread is not None and thread is not threading.current_thread():
            thread.join(timeout)
        self._thread = None
        return thread

    def set_connection(self, connection: ConnectionResult | None) -> None:
        """Use another connection from the next tick (restored, or None = fallback)."""
        with self._lock:
            self._connection = connection
        self._wake.set()

    def set_interval(self, seconds: float) -> None:
        """Change the interval; takes effect at once."""
        self._interval = max(float(seconds), 0.01)
        self._wake.set()

    def pause(self) -> None:
        """Pause live sampling (``R`` still samples once)."""
        self._paused = True

    def resume(self) -> None:
        """Resume live sampling and sample now."""
        self._paused = False
        self.sample_now()

    def sample_now(self) -> None:
        """Take one sample as soon as possible, even while paused."""
        self._force = True
        self._wake.set()

    # --- Sampling ---

    def _run(self) -> None:
        self._tick(force=True)  # seed the graphs at once
        while not self._stop.is_set():
            self._wake.wait(self._interval)
            self._wake.clear()
            if self._stop.is_set():
                break
            force, self._force = self._force, False
            if self._paused and not force:
                continue
            self._tick(force)

    def _tick(self, force: bool = False) -> None:
        with self._lock:
            connection = self._connection
        if connection is None or self._cb.is_blocked():
            return
        self.sample_once(connection)

    def sample_once(self, connection: ConnectionResult) -> bool:
        """Take one sample on a connection and record it.

        Used by the sampler thread, and by the Monitoring screen on the UI thread
        for the fallback (no Monitoring connection). The guard serializes it with
        other users of the connection; on the UI thread a busy connection skips
        the tick.

        Returns:
            True when a sample was recorded.
        """
        try:
            with connection.guard.hold(), timed("monitoring.tick", connection.role.value) as tick:
                # DEBUG per tick; INFO only when slow or not recorded (see timing.timed).
                recorded = self._sample_locked(connection)
                if not recorded:
                    tick.result = "unavailable"
                return recorded
        except ConnectionBusyError:
            return False

    def _sample_locked(self, connection: ConnectionResult) -> bool:
        raw = connection.connection
        caps = getattr(connection, "tick_capabilities", None)
        if not isinstance(caps, TickCapabilities):
            caps = TickCapabilities()
            connection.tick_capabilities = caps
        try:
            snapshot = fetch_snapshot(raw, caps)
        except Exception as exc:
            self._failed(exc, "monitoring.snapshot", connection)
            return False
        if not snapshot.available:
            if snapshot.error is not None:
                self.history.record_error(snapshot.error)
                self._notify_update()
            return False

        lock_extras = (
            snapshot.lock_extras if snapshot.lock_extras is not None else self._lock_extras(raw)
        )
        replication: Any = None
        replication_error: DbError | None = None
        server_info = self._cb.server_info()
        try:
            if self._reads_replication(server_info):
                from mydba_tui.services.replication import fetch_replication

                # Only what the Monitoring Replication sub-tab shows: the channels.
                replication = fetch_replication(raw, server_info, scope="channels", variables={})
        except Exception as exc:
            err = classify(exc, "monitoring.replication")
            if err.is_connection_lost:
                self._failed(exc, "monitoring.replication", connection)
                return False
            log_error(err, exc)
            replication_error = err

        self.history.record(snapshot, self._interval, lock_extras, replication, replication_error)
        self._notify_update()
        return True

    @staticmethod
    def _reads_replication(server_info: Any) -> bool:
        """True when the tick should read the replica status.

        Only a server with replica channels (``replica_channels`` from detection,
        refreshed on every connect) is sampled. Unknown (no detection result, or
        an older ``ServerInfo``) reads it, as before, so no lag graph is lost.
        """
        channels = getattr(server_info, "replica_channels", None)
        if server_info is None or channels is None or channels < 0:
            return True
        return bool(channels > 0)

    @staticmethod
    def _lock_extras(raw: Any) -> list[tuple[str, str]]:
        """Blocked-session count and longest current wait (best effort)."""
        from mydba_tui.services.locks import fetch_lock_waits

        try:
            waits = fetch_lock_waits(raw)
        except Exception:
            return []
        if not waits:
            return [("Blocked sessions", "0")]
        longest = max(w.wait_age_secs for w in waits)
        return [("Blocked sessions", str(len(waits))), ("Longest wait", f"{longest}s")]

    def _failed(self, exc: BaseException, source: str, connection: ConnectionResult) -> None:
        """A tick failed: log it, remember it, and report a lost connection.

        A stopped sampler reports nothing: its connection was closed under it on
        purpose (reconnect or disconnect), which is not a loss of the new one.
        """
        err = classify(exc, source)
        log_error(err, exc)
        if self._stop.is_set():
            return
        self.history.record_error(err)
        if err.is_connection_lost:
            self._cb.on_lost(err, connection.role)
        self._notify_update()

    def _notify_update(self) -> None:
        """Tell the screen a tick was recorded (not after the sampler was stopped)."""
        if not self._stop.is_set():
            self._cb.on_update()
