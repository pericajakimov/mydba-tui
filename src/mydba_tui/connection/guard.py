"""
Single-connection guard.

mydba uses one MySQL connection per process (ADR-0002). Most queries run on the
UI thread, but the SQL Workspace runs statements on a worker thread so the UI
stays responsive. The mysql-connector C extension crashes the whole process
(segmentation fault) when two threads use the same connection at the same time,
and the pure-Python driver corrupts the protocol stream.

This module serializes every use of the shared connection with one lock:

- A worker thread waits for the lock. The SQL Workspace holds it for a whole
  statement batch with :meth:`ConnectionGuard.hold`, which also covers streaming
  (unbuffered) exports where rows are read after ``execute`` returns.
- The UI thread never waits (that would freeze the interface for as long as a
  statement runs). If the lock is taken, the call raises
  :class:`ConnectionBusyError` immediately; timers skip, and manual actions show
  a "connection busy" message.

The guard wraps the connection and its cursors as thin proxies, so existing code
that calls ``connection.cursor()``, ``cursor.execute()``, ``fetchall()``, and so
on is protected without changes.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from typing import Any


class ConnectionBusyError(Exception):
    """The shared connection is in use by another thread (a running statement)."""

    def __init__(self) -> None:
        super().__init__(
            "The connection is busy: a statement is still running in the SQL Workspace."
        )


_last_used = threading.local()


def last_used_role() -> str:
    """The role of the connection this thread used last ('' when none).

    Services write a statement to the SQL log right after executing it, on the
    same thread, so this names the connection that ran it (ADR-0008).
    """
    return str(getattr(_last_used, "role", ""))


def _on_ui_thread() -> bool:
    """True on the thread that runs the Textual event loop (the main thread)."""
    return threading.current_thread() is threading.main_thread()


class ConnectionGuard:
    """Owns the lock for one shared connection."""

    def __init__(self, role: str = "") -> None:
        self._lock = threading.RLock()
        self.role = role

    def acquire(self) -> None:
        """Take the lock: wait on worker threads, never on the UI thread.

        Raises:
            ConnectionBusyError: On the UI thread when another thread holds it.
        """
        if _on_ui_thread():
            if not self._lock.acquire(blocking=False):
                raise ConnectionBusyError()
        else:
            self._lock.acquire()
        if self.role:
            _last_used.role = self.role

    def release(self) -> None:
        """Release the lock taken by :meth:`acquire`."""
        self._lock.release()

    @contextmanager
    def hold(self) -> Generator[None, None, None]:
        """Hold the lock for a block of work (re-entrant on the same thread)."""
        self.acquire()
        try:
            yield
        finally:
            self.release()

    def is_busy(self) -> bool:
        """True when another thread currently holds the lock."""
        if self._lock.acquire(blocking=False):
            self._lock.release()
            return False
        return True

    def call(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Run ``fn`` while holding the lock."""
        with self.hold():
            return fn(*args, **kwargs)


class GuardedCursor:
    """Cursor proxy: every attribute read and method call runs under the lock."""

    def __init__(self, cursor: Any, guard: ConnectionGuard) -> None:
        object.__setattr__(self, "_cursor", cursor)
        object.__setattr__(self, "_guard", guard)

    def __getattr__(self, name: str) -> Any:
        guard: ConnectionGuard = object.__getattribute__(self, "_guard")
        cursor = object.__getattribute__(self, "_cursor")
        value = guard.call(getattr, cursor, name)
        if callable(value):
            return lambda *args, **kwargs: guard.call(value, *args, **kwargs)
        return value

    def __setattr__(self, name: str, value: Any) -> None:
        guard: ConnectionGuard = object.__getattribute__(self, "_guard")
        guard.call(setattr, object.__getattribute__(self, "_cursor"), name, value)

    def __iter__(self) -> Iterator[Any]:
        """Iterate rows, taking the lock for each fetch (unbuffered cursors read lazily)."""
        while True:
            row = self.fetchone()
            if row is None:
                return
            yield row


class GuardedConnection:
    """Connection proxy: attribute reads, calls, and cursors run under the lock.

    Property reads are guarded too, because some (for example ``database`` on the
    C extension) send a query to the server.
    """

    def __init__(self, connection: Any, guard: ConnectionGuard) -> None:
        object.__setattr__(self, "_connection", connection)
        object.__setattr__(self, "_guard", guard)

    @property
    def raw(self) -> Any:
        """The unwrapped driver connection (for diagnostics and tests only)."""
        return object.__getattribute__(self, "_connection")

    def cursor(self, *args: Any, **kwargs: Any) -> GuardedCursor:
        """Create a cursor (the driver checks the connection, so this is guarded)."""
        guard: ConnectionGuard = object.__getattribute__(self, "_guard")
        connection = object.__getattribute__(self, "_connection")
        return GuardedCursor(guard.call(connection.cursor, *args, **kwargs), guard)

    def __getattr__(self, name: str) -> Any:
        guard: ConnectionGuard = object.__getattribute__(self, "_guard")
        connection = object.__getattribute__(self, "_connection")
        value = guard.call(getattr, connection, name)
        if callable(value):
            return lambda *args, **kwargs: guard.call(value, *args, **kwargs)
        return value

    def __setattr__(self, name: str, value: Any) -> None:
        guard: ConnectionGuard = object.__getattribute__(self, "_guard")
        guard.call(setattr, object.__getattribute__(self, "_connection"), name, value)
