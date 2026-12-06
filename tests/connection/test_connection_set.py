"""Tests for the ConnectionSet (open order, modes, close, shared tunnel)."""

from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from mysql.connector import errors as me

from mydba_tui.connection import ConnectionBusyError, ConnectionMode, ConnectionSet
from mydba_tui.connection.connector import ConnectionResult
from mydba_tui.connection.roles import ConnectionRole
from mydba_tui.models.profile import Profile

R = ConnectionRole


class Fakes:
    """Patches connect() and create_tunnel() and records what happens."""

    def __init__(self, fail: dict[ConnectionRole, Exception] | None = None) -> None:
        self.fail = fail or {}
        self.calls: list[tuple[ConnectionRole, str, int | None]] = []
        self.results: dict[ConnectionRole, ConnectionResult] = {}
        self.closed: list[ConnectionRole] = []
        self.tunnel: MagicMock | None = None
        self.next_id = 100

    def connect(
        self, profile: Profile, password: str, role: ConnectionRole, tunnel_port: int | None
    ) -> ConnectionResult:
        self.calls.append((role, password, tunnel_port))
        if role in self.fail:
            raise self.fail[role]
        self.next_id += 1
        raw = MagicMock()
        result = ConnectionResult(raw, None, role, self.next_id)
        original = result.close

        def close() -> None:
            self.closed.append(role)
            original()

        result.close = close  # type: ignore[method-assign]
        self.results[role] = result
        return result


def _open(fakes: Fakes, profile: Profile | None = None, password: str = "pw") -> ConnectionSet:
    profile = profile or Profile(name="t", host="db", username="u")
    tunnel = fakes.tunnel
    with (
        patch("mydba_tui.connection.connection_set.connect", fakes.connect),
        patch("mydba_tui.connection.connection_set.create_tunnel", return_value=tunnel),
    ):
        return ConnectionSet.open(profile, password)


def test_opens_three_connections_in_order() -> None:
    fakes = Fakes()
    cset = _open(fakes)
    assert [c[0] for c in fakes.calls] == [R.WORKSPACE, R.UI, R.MONITORING]
    assert cset.mode is ConnectionMode.THREE
    assert cset.workspace and cset.ui and cset.monitoring
    assert cset.tool_connection() is cset.ui
    assert cset.session_ids() == {R.WORKSPACE: 101, R.UI: 102, R.MONITORING: 103}
    assert cset.notices == []


def test_password_comes_from_the_vault_and_falls_back_to_profile() -> None:
    fakes = Fakes()
    _open(fakes, password="typed")
    assert {c[1] for c in fakes.calls} == {"typed"}
    fakes = Fakes()
    _open(fakes, Profile(name="t", host="db", password="stored"), password="")
    assert {c[1] for c in fakes.calls} == {"stored"}


def test_workspace_failure_fails_everything_and_opens_nothing_else() -> None:
    fakes = Fakes(fail={R.WORKSPACE: me.DatabaseError(msg="denied", errno=1045)})
    with pytest.raises(me.DatabaseError):
        _open(fakes)
    assert [c[0] for c in fakes.calls] == [R.WORKSPACE]


def test_workspace_failure_stops_the_tunnel() -> None:
    fakes = Fakes(fail={R.WORKSPACE: me.DatabaseError(msg="x", errno=2003)})
    fakes.tunnel = MagicMock(local_port=40001)
    with pytest.raises(me.DatabaseError):
        _open(fakes)
    fakes.tunnel.stop.assert_called_once()


@pytest.mark.parametrize("errno", [1203, 1040, 2003])
def test_ui_refused_means_single_mode_without_monitoring_attempt(errno: int) -> None:
    fakes = Fakes(fail={R.UI: me.DatabaseError(msg="too many", errno=errno)})
    cset = _open(fakes)
    assert cset.mode is ConnectionMode.SINGLE
    assert cset.ui is None and cset.monitoring is None
    assert cset.tool_connection() is cset.workspace
    assert [c[0] for c in fakes.calls] == [R.WORKSPACE, R.UI]
    assert len(cset.notices) == 1 and "single-connection mode" in cset.notices[0]


def test_monitoring_refused_keeps_three_mode() -> None:
    fakes = Fakes(fail={R.MONITORING: me.DatabaseError(msg="too many", errno=1203)})
    cset = _open(fakes)
    assert cset.mode is ConnectionMode.THREE
    assert cset.ui is not None and cset.monitoring is None
    assert cset.notices == []


def test_one_tunnel_shared_by_all_connections_and_stopped_last() -> None:
    fakes = Fakes()
    fakes.tunnel = MagicMock(local_port=40123)
    order: list[str] = []
    fakes.tunnel.stop.side_effect = lambda: order.append("tunnel")
    cset = _open(fakes, Profile(name="t", host="db", username="u"))
    assert {c[2] for c in fakes.calls} == {40123}
    fakes.tunnel.start.assert_called_once()
    cset.close()
    # Tunnel stopped once, after every connection.
    fakes.tunnel.stop.assert_called_once()
    assert fakes.closed == [R.MONITORING, R.UI, R.WORKSPACE]
    assert order == ["tunnel"]
    assert cset.workspace is None and cset.tunnel is None


def test_close_refuses_while_a_statement_runs_and_closes_nothing() -> None:
    fakes = Fakes()
    cset = _open(fakes)
    with patch.object(ConnectionResult, "is_busy", return_value=True):
        with pytest.raises(ConnectionBusyError):
            cset.close()
    assert fakes.closed == []
    cset.close(raise_if_busy=False)
    assert fakes.closed == [R.MONITORING, R.UI, R.WORKSPACE]


def test_replace_and_fall_back_to_single() -> None:
    fakes = Fakes()
    cset = _open(fakes)
    old_ui = cset.ui
    assert cset.fall_back_to_single() is old_ui
    assert cset.mode is ConnectionMode.SINGLE and cset.tool_connection() is cset.workspace
    new_ui: Any = MagicMock()
    cset.replace(R.UI, new_ui)
    assert cset.mode is ConnectionMode.THREE and cset.tool_connection() is new_ui


def test_reopen_after_single_mode_goes_back_to_three() -> None:
    """A manual reconnect is close() plus a new open(); it leaves single mode."""
    fakes = Fakes(fail={R.UI: me.DatabaseError(msg="too many", errno=1203)})
    cset = _open(fakes)
    assert cset.mode is ConnectionMode.SINGLE
    cset.close()
    fakes = Fakes()
    cset = _open(fakes)
    assert cset.mode is ConnectionMode.THREE


def test_connect_events_are_logged_without_credentials(caplog: pytest.LogCaptureFixture) -> None:
    """The app log names each connection (role, program, session) and never a password."""
    import logging

    fakes = Fakes()
    with caplog.at_level(logging.INFO, logger="mydba.app"):
        _open(fakes, Profile(name="t", host="db", username="u", password="S3cr3t!"), "T0pS3cret!")
    text = caplog.text
    assert "role=workspace program=mydba [sql workspace]" in text
    assert "role=ui program=mydba [tui]" in text
    assert "role=monitoring program=mydba [monitoring]" in text
    assert "S3cr3t!" not in text and "T0pS3cret!" not in text


def test_single_mode_switch_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    import logging

    fakes = Fakes(fail={R.UI: me.DatabaseError(msg="too many", errno=1203)})
    with caplog.at_level(logging.INFO, logger="mydba.app"):
        _open(fakes)
    assert "single-connection mode" in caplog.text and "errno=1203" in caplog.text
