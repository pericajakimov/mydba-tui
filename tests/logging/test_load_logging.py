"""Loads and ticks write start/finish lines with source, role, rows, and thread."""

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

from mysql.connector import errors as me

from mydba_tui.connection import ConnectionResult, ConnectionRole
from mydba_tui.services.monitoring import Snapshot
from mydba_tui.services.monitoring_sampler import MonitoringSampler
from mydba_tui.ui.screens.administration import _start_load


def _view(monitoring: bool) -> Any:
    ui = ConnectionResult(MagicMock(), None, ConnectionRole.UI, 2)
    mon = ConnectionResult(MagicMock(), None, ConnectionRole.MONITORING, 3) if monitoring else None
    app = SimpleNamespace(
        db_connection=ui,
        monitoring_connection=mon,
        is_lost=lambda role: False,
        call_from_thread=lambda fn, *a: fn(*a),
    )
    return SimpleNamespace(
        app=app,
        id_prefix="process",
        _loading=False,
        is_attached=True,
        run_worker=lambda fn, **kw: fn(),
    )


def test_inline_load_ok(applog: Callable[[], str]) -> None:
    done: list[Any] = []
    assert _start_load(_view(False), lambda: [1, 2, 3], done.append, done.append) is True
    text = applog()
    assert done == [[1, 2, 3]]
    assert "load start source=administration.process role=ui" in text
    assert "load ok source=administration.process role=ui rows=3" in text


def test_worker_load_empty(applog: Callable[[], str]) -> None:
    done: list[Any] = []
    _start_load(_view(True), lambda: [], done.append, done.append)
    text = applog()
    assert "load empty source=administration.process role=monitoring rows=0" in text


def test_load_error_is_info_and_still_reported(applog: Callable[[], str]) -> None:
    failed: list[Any] = []

    def boom() -> Any:
        raise me.DatabaseError("nope")

    _start_load(_view(False), boom, lambda r: None, failed.append, source="administration.x")
    assert len(failed) == 1
    assert "[INFO]" in applog() and "load error source=administration.x" in applog()


def test_sampler_tick_timing(applog: Callable[[], str]) -> None:
    snap = Snapshot(status={"queries": 1.0}, variables={}, taken_at=1.0)
    conn = ConnectionResult(MagicMock(), None, ConnectionRole.MONITORING, 9)
    with (
        patch("mydba_tui.services.monitoring_sampler.fetch_snapshot", return_value=snap),
        patch("mydba_tui.services.replication.fetch_replication", return_value=MagicMock()),
        patch("mydba_tui.services.locks.fetch_lock_waits", return_value=[]),
    ):
        assert MonitoringSampler().sample_once(conn)
    text = applog()
    assert "load ok source=monitoring.tick role=monitoring" in text
    assert "[INFO]" not in text


def test_worker_span_logs_start_and_finish(applog: Callable[[], str]) -> None:
    from mydba_tui.logging.timing import worker_span

    with worker_span("app.connect"):
        pass
    text = applog()
    assert "worker start name=app.connect" in text
    assert "worker finish name=app.connect ms=" in text
