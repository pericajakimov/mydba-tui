"""
UI-thread stall detector.

Two parts work together:

1. A heartbeat on the UI thread (a Textual interval every 0.1 s) that only stores
   a timestamp.
2. A daemon thread, ``mydba-watchdog``, that wakes every 50 ms and compares the
   clock with the last heartbeat. When the gap is longer than ``STALL_MS`` it logs
   a ``WARNING`` (stall started) and, at ``DEBUG``, the Python stack of the UI
   thread, repeated every 500 ms while the stall lasts. When the heartbeat
   resumes it logs the total stall length (stall ended).

The thread reads timestamps and the UI thread's frame. It never touches a
database connection or a widget, and this module imports nothing from
``connection``, ``services``, or ``ui``.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
import traceback
from collections.abc import Callable
from typing import Any

from mydba_tui.logging.timing import STALL_MS

_log = logging.getLogger("mydba.stall")

HEARTBEAT_S = 0.1
POLL_S = 0.05
STACK_REPEAT_S = 0.5


class StallWatchdog:
    """Detect and log stretches where the UI thread does not respond.

    Args:
        stall_ms: Gap without a heartbeat that counts as a stall.
        poll_s: How often the watchdog thread checks.
        stack_repeat_s: Interval between repeated stacks during one stall (DEBUG).
        label: Returns a short text naming the last screen and navigation.
        clock: Monotonic clock in seconds (a parameter so tests can fake it).
    """

    def __init__(
        self,
        *,
        stall_ms: float = STALL_MS,
        poll_s: float = POLL_S,
        stack_repeat_s: float = STACK_REPEAT_S,
        label: Callable[[], str] = lambda: "",
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._stall_s = stall_ms / 1000
        self._poll_s = poll_s
        self._stack_repeat_s = stack_repeat_s
        self._label = label
        self._clock = clock
        self._last_beat = clock()
        self._ui_thread_id: int | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        # State of the open stall (only the watchdog thread touches these).
        self._open_since_beat: float | None = None
        self._next_stack_at = 0.0

    # --- UI thread ---

    def beat(self) -> None:
        """Record that the UI thread is alive (called by the heartbeat timer)."""
        self._last_beat = self._clock()

    def start(self, schedule: Callable[..., Any]) -> None:
        """Start the heartbeat and the watchdog thread. Call on the UI thread.

        Args:
            schedule: ``App.set_interval``-like callable: ``schedule(seconds, callback)``.
        """
        if self._thread is not None:
            return
        self._ui_thread_id = threading.get_ident()
        self._last_beat = self._clock()
        schedule(HEARTBEAT_S, self.beat)
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="mydba-watchdog", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the watchdog thread (the heartbeat timer dies with the app)."""
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.0)

    # --- Watchdog thread ---

    def _run(self) -> None:
        while not self._stop.wait(self._poll_s):
            self.check(self._clock())

    def check(self, now: float) -> None:
        """Compare ``now`` with the last heartbeat and log stall start, stack, or end."""
        beat = self._last_beat
        gap = now - beat
        if self._open_since_beat is None:
            if gap > self._stall_s:
                self._open_since_beat = beat
                self._next_stack_at = now + self._stack_repeat_s
                _log.warning("UI stall started: gap_ms=%d %s", round(gap * 1000), self._label())
                self._log_stack()
            return
        if beat != self._open_since_beat:
            # The heartbeat came back: the stall lasted from the old beat to the new one.
            _log.warning(
                "UI stall ended: total_ms=%d", round((beat - self._open_since_beat) * 1000)
            )
            self._open_since_beat = None
            return
        if now >= self._next_stack_at:
            self._next_stack_at = now + self._stack_repeat_s
            self._log_stack()

    def _log_stack(self) -> None:
        """Log the UI thread's Python stack (``DEBUG``; formatted only when enabled)."""
        if not _log.isEnabledFor(logging.DEBUG) or self._ui_thread_id is None:
            return
        frame = sys._current_frames().get(self._ui_thread_id)
        if frame is None:
            return
        _log.debug("UI thread stack:\n%s", "".join(traceback.format_stack(frame)).rstrip())
