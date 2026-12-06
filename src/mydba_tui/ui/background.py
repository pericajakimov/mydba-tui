"""
Background reads for screens.

``BackgroundLoad`` runs one read on a worker thread over the Monitoring
connection (ADR-0008: the background connection), under that connection's guard,
and hands the result to the UI thread. The UI thread never sends the query and
never waits for it. A newer ``start`` wins: the result of an older one is dropped.

Rules (see ``docs/16-coding-standards.md``): ``fetch`` receives only the guarded
connection and must not touch widgets; ``on_done`` and ``on_fail`` run on the UI
thread, only while the widget is still attached.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from mydba_tui.logging.timing import timed


def background_connection(app: object) -> Any:
    """The Monitoring (background) connection when it can take a load, else None.

    None when there is no Monitoring connection (refused or given up) or while it
    is being reconnected.
    """
    from mydba_tui.connection import ConnectionResult, ConnectionRole

    conn = getattr(app, "monitoring_connection", None)
    if not isinstance(conn, ConnectionResult):
        return None
    is_lost = getattr(app, "is_lost", None)
    if callable(is_lost) and is_lost(ConnectionRole.MONITORING):
        return None
    return conn


class BackgroundLoad[T]:
    """Run reads for one widget on a worker thread; latest result wins.

    Args:
        widget: The widget that owns the loads (it runs the worker).
        source: Source name for the application log, the same one the SQL log uses.
    """

    def __init__(self, widget: Any, source: str) -> None:
        self._widget = widget
        self._source = source
        self._token = 0
        self._running = 0

    @property
    def running(self) -> bool:
        """True while a started load has not finished (its result may be dropped)."""
        return self._running > 0

    def cancel(self) -> None:
        """Drop the result of any load in flight (the worker still finishes)."""
        self._token += 1

    def start(
        self,
        fetch: Callable[[Any], T],
        on_done: Callable[[T], None],
        on_fail: Callable[[BaseException], None],
        *,
        rows: Callable[[T], int | None] | None = None,
        fallback_ui_connection: bool = False,
    ) -> bool:
        """Start a load on a worker thread.

        Args:
            fetch: Reads the data from the (guarded) connection. Runs on the worker.
            on_done: Gets the result, on the UI thread.
            on_fail: Gets the exception, on the UI thread.
            rows: Row count for the log line (never the rows), or None.
            fallback_ui_connection: Use the UI connection when there is no
                background connection. The UI thread then answers "connection
                busy" to its own queries while the load holds it.

        Returns:
            False when no connection can run the load (nothing was started).
        """
        from mydba_tui.connection import ConnectionResult

        widget = self._widget
        app = widget.app
        conn = background_connection(app)
        if conn is None and fallback_ui_connection:
            conn = getattr(app, "db_connection", None)
        if not isinstance(conn, ConnectionResult):
            return False

        self._token += 1
        token = self._token
        self._running += 1
        role = str(getattr(conn.role, "value", conn.role))
        source = self._source

        def finish(callback: Callable[[Any], None], payload: Any) -> None:
            self._running -= 1
            if token != self._token or not widget.is_attached:
                return
            callback(payload)

        def work() -> None:
            try:
                with conn.guard.hold(), timed(source, role) as load:
                    result = fetch(conn.connection)
                    if rows is not None:
                        load.rows = rows(result)
            except Exception as exc:
                self._deliver(app, finish, on_fail, exc)
            else:
                self._deliver(app, finish, on_done, result)

        widget.run_worker(work, name=f"load-{source}", thread=True, exit_on_error=False)
        return True

    @staticmethod
    def _deliver(app: Any, finish: Callable[..., None], callback: Any, payload: Any) -> None:
        try:
            app.call_from_thread(finish, callback, payload)
        except Exception:
            pass  # the app is shutting down
