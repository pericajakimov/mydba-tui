"""
Background reads for screens.

``BackgroundLoad`` runs one read on a worker thread over the Monitoring
connection (ADR-0008: the background connection), under that connection's guard,
and hands the result to the UI thread. The UI thread never sends the query and
never waits for it. A newer ``start`` wins: the result of an older one is dropped.

Loads can run on the Monitoring connection (``use="background"``: graph, schema
merge, grids) or on the UI connection (``use="ui"``: what the user just asked for:
opening an object, expanding a node, a detail dialog, a kill). The UI thread uses
neither: it never sends a statement (the detector in ``log_sql`` reports one).

Rules (see ``docs/16-coding-standards.md``): ``fetch`` receives only the guarded
connection and must not touch widgets; ``on_done`` and ``on_fail`` run on the UI
thread, only while the widget is still attached.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Hashable
from typing import Any, Literal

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


LOADING = "[cyan]⟳ Loading…[/cyan]"
"""The loading note shown where data is on its way (same text as Administration)."""


def loading(what: str = "", *, waiting: bool = False) -> str:
    """Loading note, optionally naming what loads and that it waits for a statement.

    Args:
        what: What is being loaded (for example ``shop.orders``).
        waiting: True when the connection is busy with the user's SQL Workspace
            statement (single-connection mode), so the load waits for it.
    """
    text = f"[cyan]⟳ Loading {what}…[/cyan]" if what else LOADING
    if waiting:
        text += "\n[dim]Waiting for the running SQL Workspace statement to finish.[/dim]"
    return text


class LoadCancelled(Exception):
    """A newer load with the same key started; the fetch stopped at a checkpoint."""

    log_result = "cancelled"


_local = threading.local()


def checkpoint() -> None:
    """Call inside a fetch between statements: stop early when it has been replaced.

    Raises:
        LoadCancelled: A newer load with the same key has started. The worker
            releases the connection and delivers nothing.
    """
    is_current = getattr(_local, "is_current", None)
    if is_current is not None and not is_current():
        raise LoadCancelled


class BackgroundLoad[T]:
    """Run reads for one widget on a worker thread; latest result wins.

    Args:
        widget: The widget that owns the loads (it runs the worker).
        source: Source name for the application log, the same one the SQL log uses.
    """

    def __init__(self, widget: Any, source: str) -> None:
        self._widget = widget
        self._source = source
        self._tokens: dict[Hashable, int] = {}
        self._running = 0
        self._role: Any = None
        self._waiting = False

    @property
    def running(self) -> bool:
        """True while a started load has not finished (its result may be dropped)."""
        return self._running > 0

    @property
    def role(self) -> Any:
        """Connection role (``ConnectionRole``) of the last started load, or None."""
        return self._role

    @property
    def waiting(self) -> bool:
        """True when the last load started while its connection was busy."""
        return self._waiting

    def cancel(self, key: Hashable = None) -> None:
        """Drop the result of the load in flight for ``key`` (its fetch may still finish)."""
        self._tokens[key] = self._tokens.get(key, 0) + 1

    def start(
        self,
        fetch: Callable[[Any], T],
        on_done: Callable[[T], None],
        on_fail: Callable[[BaseException], None],
        *,
        rows: Callable[[T], int | None] | None = None,
        use: Literal["background", "ui"] = "background",
        fallback_ui_connection: bool = False,
        key: Hashable = None,
    ) -> bool:
        """Start a load on a worker thread.

        Args:
            fetch: Reads the data from the (guarded) connection. Runs on the worker.
            on_done: Gets the result, on the UI thread.
            on_fail: Gets the exception, on the UI thread.
            rows: Row count for the log line (never the rows), or None.
            use: ``"background"`` for the Monitoring connection, ``"ui"`` for the
                UI connection (what the user just asked for).
            key: Loads with the same key replace each other (latest wins); loads
                with different keys are independent (for example tree nodes).
            fallback_ui_connection: Use the UI connection when there is no
                background connection. The UI thread then answers "connection
                busy" to its own queries while the load holds it.

        Returns:
            False when no connection can run the load (nothing was started).
        """
        from mydba_tui.connection import ConnectionResult

        widget = self._widget
        app = widget.app
        if use == "ui":
            conn = getattr(app, "db_connection", None)
        else:
            conn = background_connection(app)
            if conn is None and fallback_ui_connection:
                conn = getattr(app, "db_connection", None)
        if not isinstance(conn, ConnectionResult):
            return False

        token = self._tokens.get(key, 0) + 1
        self._tokens[key] = token
        self._running += 1
        self._role = conn.role
        self._waiting = conn.guard.is_busy()

        def is_current() -> bool:
            return self._tokens.get(key) == token

        role = str(getattr(conn.role, "value", conn.role))
        source = self._source

        def finish(callback: Callable[[Any], None], payload: Any) -> None:
            self._running -= 1
            if not is_current() or not widget.is_attached:
                return
            callback(payload)

        def work() -> None:
            _local.is_current = is_current
            try:
                with conn.guard.hold(), timed(source, role) as load:
                    result = fetch(conn.connection)
                    if rows is not None:
                        load.rows = rows(result)
            except LoadCancelled:
                logging.getLogger("mydba.load").debug("Load cancelled: source=%s", source)
                self._deliver(app, finish, lambda _: None, None)
            except Exception as exc:
                self._deliver(app, finish, on_fail, exc)
            else:
                self._deliver(app, finish, on_done, result)
            finally:
                _local.is_current = None

        widget.run_worker(work, name=f"load-{source}", thread=True, exit_on_error=False)
        return True

    @staticmethod
    def _deliver(app: Any, finish: Callable[..., None], callback: Any, payload: Any) -> None:
        try:
            app.call_from_thread(finish, callback, payload)
        except Exception:
            pass  # the app is shutting down
