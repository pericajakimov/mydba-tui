"""
Automatic reconnect for the UI and Monitoring connections (ADR-0008).

The two tool connections heal themselves so a DBA never has to think about them;
only the SQL Workspace connection (the user's session) is reconnected by the user.

The supervisor does not poll the server. It is told that a role was lost (by the
code that saw the failure) and then retries in the background, on its own thread,
without blocking the interface:

- Waits 1, 2, 4, 8, then 15 s between attempts, 10 attempts at most (about two
  minutes in total).
- Stops at once on errors a retry cannot fix (access denied, account locked,
  password expired) and reports them.
- Reports every step to the app on the UI thread through ``post``.

One supervisor thread serves a whole :class:`ConnectionSet`, so several lost
connections are retried one after the other (UI first) instead of in a storm.
"""

from __future__ import annotations

import queue
import threading
from collections.abc import Callable
from typing import Any

from mydba_tui.connection.connection_set import ConnectionSet
from mydba_tui.connection.connector import ConnectionResult
from mydba_tui.connection.roles import ConnectionRole
from mydba_tui.logging import log_event
from mydba_tui.services.errors import DbError, ErrorCategory, classify

BACKOFF_SECONDS: tuple[float, ...] = (1, 2, 4, 8, 15)
MAX_ATTEMPTS = 10

# Roles the supervisor looks after. The Workspace role is never retried (Q9).
SUPERVISED = (ConnectionRole.UI, ConnectionRole.MONITORING)

# post(fn, *args) runs fn on the UI thread (the app passes ``call_from_thread``).
Post = Callable[..., Any]


class ReconnectSupervisor:
    """Retries lost UI and Monitoring connections in the background."""

    def __init__(
        self,
        cset: ConnectionSet,
        *,
        post: Post,
        on_state: Callable[[ConnectionRole, int, int], None],
        on_restored: Callable[[ConnectionRole, ConnectionResult], None],
        on_gave_up: Callable[[ConnectionRole, DbError | None], None],
        wait: Callable[[float], bool] | None = None,
    ) -> None:
        """Create a supervisor.

        Args:
            cset: The set whose tool connections are looked after.
            post: Runs a callable on the UI thread.
            on_state: ``(role, attempt, max_attempts)`` before each attempt.
            on_restored: A role got a new connection (UI thread; the app swaps it in).
            on_gave_up: A role could not be restored; the error is the last one.
            wait: ``wait(seconds) -> stop_requested``. Tests inject a fake.
        """
        self._cset = cset
        self._post = post
        self._on_state = on_state
        self._on_restored = on_restored
        self._on_gave_up = on_gave_up
        self._stop = threading.Event()
        self._wait = wait or self._stop.wait
        self._queue: queue.Queue[ConnectionRole | None] = queue.Queue()
        self._pending: set[ConnectionRole] = set()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    # --- Control ---

    def notify_lost(self, role: ConnectionRole) -> bool:
        """Tell the supervisor a role's connection was lost.

        Returns:
            True when a retry was scheduled (False for the Workspace role, for a
            role already being retried, or after :meth:`stop`).
        """
        if role not in SUPERVISED or self._stop.is_set():
            return False
        with self._lock:
            if role in self._pending:
                return False
            self._pending.add(role)
            if self._thread is None:
                self._thread = threading.Thread(
                    target=self._run, name="mydba-reconnect", daemon=True
                )
                self._thread.start()
        # UI first when both are lost: the queue keeps arrival order, and the
        # sampler's loss is usually noticed after the UI's, so no extra sorting.
        self._queue.put(role)
        return True

    def is_retrying(self, role: ConnectionRole) -> bool:
        """True while a role is queued or being retried."""
        with self._lock:
            return role in self._pending

    def stop(self, timeout: float = 2.0, *, wait: bool = True) -> threading.Thread | None:
        """Stop retrying (interrupts a wait, not a connect already in flight).

        With ``wait=False`` it only signals the stop and returns the thread, so the
        UI thread never waits; the caller joins it elsewhere.
        """
        self._stop.set()
        self._queue.put(None)
        thread = self._thread
        if wait and thread is not None and thread is not threading.current_thread():
            thread.join(timeout)
        return thread

    # --- Worker thread ---

    def _run(self) -> None:
        while not self._stop.is_set():
            role = self._queue.get()
            if role is None or self._stop.is_set():
                return
            try:
                self._retry(role)
            finally:
                with self._lock:
                    self._pending.discard(role)

    def _retry(self, role: ConnectionRole) -> None:
        last: DbError | None = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            delay = BACKOFF_SECONDS[min(attempt - 1, len(BACKOFF_SECONDS) - 1)]
            if self._wait(delay) or self._stop.is_set():
                return
            self._post(self._on_state, role, attempt, MAX_ATTEMPTS)
            try:
                result = self._cset.open_role(role)
            except Exception as exc:
                last = classify(exc, f"reconnect.{role.value}")
                log_event(
                    "Reconnect attempt failed: role=%s attempt=%s/%s errno=%s category=%s",
                    role.value,
                    attempt,
                    MAX_ATTEMPTS,
                    last.errno if last.errno is not None else "-",
                    last.category.value,
                )
                if last.category is ErrorCategory.ACCESS_DENIED:
                    break  # a retry cannot fix this
                continue
            if self._stop.is_set():
                # The set was replaced meanwhile: discard the new connection.
                try:
                    result.close()
                except Exception:
                    pass
                return
            log_event(
                "Reconnected: role=%s attempt=%s/%s session=%s",
                role.value,
                attempt,
                MAX_ATTEMPTS,
                result.session_id or "-",
            )
            self._post(self._on_restored, role, result)
            return
        log_event("Reconnect gave up: role=%s", role.value)
        self._post(self._on_gave_up, role, last)
