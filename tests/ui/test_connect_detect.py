"""Server detection runs on the connect worker, not on the UI thread."""

import asyncio
import threading
from typing import Any
from unittest.mock import patch

from mydba_tui.app import MyDBAApp
from mydba_tui.connection import ConnectionResult, ConnectionRole, ConnectionSet
from mydba_tui.models.profile import Profile
from mydba_tui.server import ServerInfo
from tests.ui.latent import LatentConnection


def _cset(latent: LatentConnection) -> ConnectionSet:
    cset = ConnectionSet(Profile(name="t", host="h", username="u"))
    cset.workspace = ConnectionResult(latent, None, ConnectionRole.WORKSPACE, 1)
    cset.ui = ConnectionResult(latent, None, ConnectionRole.UI, 2)
    cset.monitoring = ConnectionResult(latent, None, ConnectionRole.MONITORING, 3)
    return cset


def test_open_and_detect_runs_detection_on_the_calling_thread() -> None:
    latent = LatentConnection()
    seen: list[str] = []

    def fake_detect(conn: Any) -> ServerInfo:
        seen.append(threading.current_thread().name)
        return ServerInfo(vendor="aurora", version="8.0.44")

    result: list[Any] = []

    def worker() -> None:
        with (
            patch.object(ConnectionSet, "open", return_value=_cset(latent)),
            patch("mydba_tui.server.detect", fake_detect),
        ):
            result.append(MyDBAApp.open_and_detect(Profile(name="t", host="h", username="u"), "pw"))

    thread = threading.Thread(target=worker, name="connect-worker")
    thread.start()
    thread.join()
    cset, info = result[0]
    assert seen == ["connect-worker"]
    assert info is not None and info.vendor == "aurora"
    assert cset.tool_connection() is cset.ui


def test_apply_connection_with_server_info_sends_no_statement_on_the_ui_thread() -> None:
    latent = LatentConnection()
    calls: list[str] = []

    async def go() -> None:
        app = MyDBAApp()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause(0.3)
            with patch("mydba_tui.server.detect", side_effect=lambda c: calls.append("detect")):
                app.apply_connection(
                    Profile(name="t", host="h", username="u"),
                    _cset(latent),
                    ServerInfo(vendor="oracle", version="8.4.0", role="replica"),
                )
            assert app.server_info is not None and app.server_info.role == "replica"
            assert "Replica" in app.connection_status
            app.disconnect()
            await pilot.pause(0.1)

    asyncio.run(go())
    assert calls == []
    assert latent.main_thread_calls() == []


def test_apply_connection_without_server_info_still_detects() -> None:
    latent = LatentConnection()
    calls: list[str] = []

    def fake_detect(conn: Any) -> ServerInfo:
        calls.append("detect")
        return ServerInfo(vendor="oracle", version="8.4.0")

    async def go() -> None:
        app = MyDBAApp()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause(0.3)
            with patch("mydba_tui.server.detect", fake_detect):
                app.apply_connection(Profile(name="t", host="h", username="u"), _cset(latent))
            app.disconnect()
            await pilot.pause(0.1)

    asyncio.run(go())
    assert calls == ["detect"]
