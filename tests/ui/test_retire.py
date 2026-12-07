"""Stopping and closing the old connections never freezes the UI thread."""

import asyncio
import threading
import time
from typing import Any
from unittest.mock import MagicMock, patch

from mysql.connector import errors as me

from mydba_tui.app import MyDBAApp
from mydba_tui.connection import ConnectionResult, ConnectionRole, ConnectionSet
from mydba_tui.models.profile import Profile
from mydba_tui.server import ServerInfo
from mydba_tui.services.monitoring_sampler import MonitoringSampler
from tests.ui.latent import LatentConnection


def test_sampler_stop_without_wait_returns_at_once_and_a_late_failure_reports_nothing() -> None:
    gate = threading.Event()
    in_tick = threading.Event()
    lost: list[Any] = []
    updates: list[int] = []

    def slow_snapshot(raw: Any, caps: Any = None) -> Any:
        in_tick.set()
        gate.wait(3)
        raise me.OperationalError(msg="Lost connection", errno=2013)  # the old one was closed

    sampler = MonitoringSampler(
        on_lost=lambda err, role: lost.append(err), on_update=lambda: updates.append(1)
    )
    conn = ConnectionResult(MagicMock(), None, ConnectionRole.MONITORING, 9)
    with patch("mydba_tui.services.monitoring_sampler.fetch_snapshot", slow_snapshot):
        sampler.start(conn, 5)
        assert in_tick.wait(2)
        started = time.perf_counter()
        thread = sampler.stop(wait=False)
        assert time.perf_counter() - started < 0.1  # did not wait for the tick
        assert sampler.stopped and thread is not None and thread.is_alive()
        gate.set()
        thread.join(3)
    assert lost == [] and updates == []  # a stopped sampler reports nothing


def _cset(latent: LatentConnection) -> ConnectionSet:
    cset = ConnectionSet(Profile(name="t", host="h", username="u"))
    cset.workspace = ConnectionResult(latent, None, ConnectionRole.WORKSPACE, 1)
    cset.ui = ConnectionResult(latent, None, ConnectionRole.UI, 2)
    cset.monitoring = ConnectionResult(latent, None, ConnectionRole.MONITORING, 3)
    return cset


def test_disconnect_returns_at_once_and_the_retire_thread_closes_after_the_tick() -> None:
    latent = LatentConnection()
    old = _cset(latent)
    timings: dict[str, float] = {}

    async def go() -> None:
        app = MyDBAApp()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause(0.3)
            app.apply_connection(old.profile, old, ServerInfo(vendor="oracle", version="8.4.0"))
            # A worker is using the Monitoring connection (a slow tick or a load).
            assert old.monitoring is not None
            guard = old.monitoring.guard
            held = threading.Event()
            release = threading.Event()

            def hold() -> None:
                with guard.hold():
                    held.set()
                    release.wait(3)

            holder = threading.Thread(target=hold)
            holder.start()
            assert held.wait(2)
            started = time.perf_counter()
            app.disconnect()
            timings["disconnect"] = time.perf_counter() - started
            assert old.monitoring is not None  # not closed yet: the connection is in use
            release.set()
            holder.join(3)
            for _ in range(100):
                if old.monitoring is None:
                    break
                await asyncio.sleep(0.05)
            timings["closed"] = 1.0 if old.monitoring is None else 0.0
            await pilot.pause(0.1)

    asyncio.run(go())
    assert timings["disconnect"] < 0.2  # the UI thread did not wait for the worker
    assert timings["closed"] == 1.0  # the retire thread closed the old set afterwards
    assert not any(t.name == "mydba-retire" and t.is_alive() for t in threading.enumerate())
