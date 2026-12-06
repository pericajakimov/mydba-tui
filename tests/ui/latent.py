"""A fake MySQL connection that adds latency and records the thread of every call."""

import threading
import time
from typing import Any


class LatentConnection:
    """Stands in for the driver connection (the guard proxy wraps it).

    Every ``query(label)`` call sleeps ``delay`` seconds (a slow link) and records
    ``(thread name, label)``, so tests can assert which thread talked to the server.
    ``cursor()`` returns a cursor that does the same for ``execute``.
    """

    def __init__(self, delay: float = 0.0) -> None:
        self.delay = delay
        self.calls: list[tuple[str, str]] = []

    def query(self, label: str, result: Any = None) -> Any:
        self.calls.append((threading.current_thread().name, label))
        if self.delay:
            time.sleep(self.delay)
        return result

    def cursor(self, *args: Any, **kwargs: Any) -> "_Cursor":
        return _Cursor(self)

    def close(self) -> None:
        pass

    def main_thread_calls(self) -> list[str]:
        """Labels of calls made on the UI (main) thread."""
        main = threading.main_thread().name
        return [label for name, label in self.calls if name == main]


class _Cursor:
    description: list[Any] = []
    rowcount = 0

    def __init__(self, conn: LatentConnection) -> None:
        self._conn = conn

    def execute(self, sql: str, *args: Any) -> None:
        self._conn.query(sql[:40])

    def fetchall(self) -> list[Any]:
        return []

    def fetchone(self) -> Any:
        return None

    def close(self) -> None:
        pass
