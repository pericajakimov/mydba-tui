"""Tests for the connection builder logic."""

from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from mysql.connector import errors as mysql_errors

from mydba_tui.connection.connector import ConnectionResult, _build_connect_kwargs, connect
from mydba_tui.connection.roles import TOOL_LIMITS, ConnectionRole
from mydba_tui.models.profile import Profile, SslConfig


def test_basic_kwargs() -> None:
    """Should build basic connection kwargs from profile."""
    profile = Profile(
        name="test",
        host="db.example.com",
        port=3306,
        username="admin",
    )

    kwargs = _build_connect_kwargs(profile, "secret")

    assert kwargs["host"] == "db.example.com"
    assert kwargs["port"] == 3306
    assert kwargs["username"] == "admin"
    assert kwargs["password"] == "secret"
    assert kwargs["autocommit"] is True
    assert kwargs["connection_timeout"] == 10


def test_runtime_password_overrides_profile() -> None:
    """Runtime password should take priority over profile password."""
    profile = Profile(name="test", host="db", username="u", password="stored")

    kwargs = _build_connect_kwargs(profile, "runtime")

    assert kwargs["password"] == "runtime"


def test_profile_password_used_when_no_runtime() -> None:
    """Profile password should be used when runtime password is empty."""
    profile = Profile(name="test", host="db", username="u", password="stored")

    kwargs = _build_connect_kwargs(profile, "")

    assert kwargs["password"] == "stored"


def test_no_password_if_both_empty() -> None:
    """No password key if both profile and runtime are empty."""
    profile = Profile(name="test", host="db", username="u")

    kwargs = _build_connect_kwargs(profile, "")

    assert "password" not in kwargs


def test_compression_enabled() -> None:
    """Compress flag should be passed when enabled."""
    profile = Profile(name="test", host="db", compress=True)

    kwargs = _build_connect_kwargs(profile, "")

    assert kwargs["compress"] is True


def test_compression_disabled_not_in_kwargs() -> None:
    """Compress should not be in kwargs when disabled."""
    profile = Profile(name="test", host="db", compress=False)

    kwargs = _build_connect_kwargs(profile, "")

    assert "compress" not in kwargs


def test_custom_timeout() -> None:
    """Custom connect_timeout should be passed."""
    profile = Profile(name="test", host="db", connect_timeout=30)

    kwargs = _build_connect_kwargs(profile, "")

    assert kwargs["connection_timeout"] == 30


def test_default_database() -> None:
    """Default database should be passed when set."""
    profile = Profile(name="test", host="db", default_database="payments")

    kwargs = _build_connect_kwargs(profile, "")

    assert kwargs["database"] == "payments"


def test_no_database_when_empty() -> None:
    """Database should not be in kwargs when not set."""
    profile = Profile(name="test", host="db")

    kwargs = _build_connect_kwargs(profile, "")

    assert "database" not in kwargs


def test_ssl_disabled() -> None:
    """SSL disabled mode should set ssl_disabled=True."""
    profile = Profile(name="test", host="db", ssl=SslConfig(mode="disabled"))

    kwargs = _build_connect_kwargs(profile, "")

    assert kwargs["ssl_disabled"] is True


def test_ssl_required() -> None:
    """SSL required mode should not disable SSL."""
    profile = Profile(name="test", host="db", ssl=SslConfig(mode="required"))

    kwargs = _build_connect_kwargs(profile, "")

    assert kwargs["ssl_disabled"] is False
    assert "ssl_verify_cert" not in kwargs


def test_ssl_verify_ca() -> None:
    """SSL verify_ca mode should enable cert verification."""
    profile = Profile(
        name="test",
        host="db",
        ssl=SslConfig(mode="verify_ca", ca="/path/ca.pem"),
    )

    kwargs = _build_connect_kwargs(profile, "")

    assert kwargs["ssl_verify_cert"] is True
    assert kwargs["ssl_ca"] == "/path/ca.pem"


def test_ssl_verify_identity() -> None:
    """SSL verify_identity mode should enable identity verification."""
    profile = Profile(
        name="test",
        host="db",
        ssl=SslConfig(mode="verify_identity", ca="/ca.pem"),
    )

    kwargs = _build_connect_kwargs(profile, "")

    assert kwargs["ssl_verify_cert"] is True
    assert kwargs["ssl_verify_identity"] is True


def test_ssl_cert_and_key() -> None:
    """SSL client cert and key should be passed."""
    profile = Profile(
        name="test",
        host="db",
        ssl=SslConfig(mode="required", cert="~/client.pem", key="~/client-key.pem"),
    )

    kwargs = _build_connect_kwargs(profile, "")

    assert "ssl_cert" in kwargs
    assert "ssl_key" in kwargs


def test_option_file_used(tmp_path: Path) -> None:
    """Option file should be passed when it exists."""
    cnf = tmp_path / "custom.cnf"
    cnf.write_text("[client]\nuser=file_user\n", encoding="utf-8")
    profile = Profile(name="test", host="db", option_file=str(cnf))

    kwargs = _build_connect_kwargs(profile, "")

    assert kwargs["option_files"] == str(cnf)


def test_option_group_builds_groups(tmp_path: Path) -> None:
    """Option group should build [client, client<suffix>] groups."""
    cnf = tmp_path / "custom.cnf"
    cnf.write_text("[client]\nuser=u\n[client_pay]\npassword=p\n", encoding="utf-8")
    profile = Profile(name="test", host="db", option_file=str(cnf), option_group="_pay")

    kwargs = _build_connect_kwargs(profile, "")

    assert kwargs["option_groups"] == ["client", "client_pay"]


def test_mycnf_fallback(tmp_path: Path) -> None:
    """Should fall back to ~/.my.cnf when no option_file or login_path."""
    profile = Profile(name="test", host="db")

    with patch("mydba_tui.connection.connector.Path.home", return_value=tmp_path):
        cnf = tmp_path / ".my.cnf"
        cnf.write_text("[client]\nuser=home_user\n", encoding="utf-8")

        kwargs = _build_connect_kwargs(profile, "")

    assert kwargs["option_files"] == str(cnf)


def test_no_mycnf_fallback_when_missing(tmp_path: Path) -> None:
    """Should not add option_files when ~/.my.cnf doesn't exist."""
    profile = Profile(name="test", host="db")

    with patch("mydba_tui.connection.connector.Path.home", return_value=tmp_path):
        kwargs = _build_connect_kwargs(profile, "")

    assert "option_files" not in kwargs


def test_username_not_overridden_when_empty() -> None:
    """Username should not be in kwargs when not provided."""
    profile = Profile(name="test", host="db", username="")

    kwargs = _build_connect_kwargs(profile, "")

    assert "username" not in kwargs


def test_sets_program_name_conn_attr() -> None:
    """The default (Workspace) connection reports its own program name."""
    profile = Profile(name="test", host="db")

    kwargs = _build_connect_kwargs(profile, "")

    assert kwargs["conn_attrs"] == {"program_name": "mydba [sql workspace]"}


@pytest.mark.parametrize(
    ("role", "name"),
    [
        (ConnectionRole.WORKSPACE, "mydba [sql workspace]"),
        (ConnectionRole.UI, "mydba [tui]"),
        (ConnectionRole.MONITORING, "mydba [monitoring]"),
    ],
)
def test_program_name_per_role(role: ConnectionRole, name: str) -> None:
    """Each role identifies itself in the process list."""
    profile = Profile(name="test", host="db")
    kwargs = _build_connect_kwargs(profile, "", None, role)
    assert kwargs["conn_attrs"] == {"program_name": name}


def test_roles_share_every_other_setting() -> None:
    """The three connections differ only in program_name."""
    profile = Profile(name="test", host="db", username="u", password="p", default_database="d")
    a = _build_connect_kwargs(profile, "", None, ConnectionRole.WORKSPACE)
    b = _build_connect_kwargs(profile, "", None, ConnectionRole.MONITORING)
    a.pop("conn_attrs")
    b.pop("conn_attrs")
    assert a == b


class _FakeCursor:
    def __init__(self, log: list[str], fail_on: str = "") -> None:
        self._log = log
        self._fail_on = fail_on

    def execute(self, sql: str) -> None:
        if self._fail_on and self._fail_on in sql:
            raise mysql_errors.DatabaseError(msg="Unknown system variable", errno=1193)
        self._log.append(sql)

    def close(self) -> None:
        pass


class _FakeDriverConnection:
    def __init__(self, fail_on: str = "", connection_id: int = 42) -> None:
        self.log: list[str] = []
        self._fail_on = fail_on
        self.connection_id = connection_id
        self.closed = False

    def cursor(self, *args: object, **kwargs: object) -> _FakeCursor:
        return _FakeCursor(self.log, self._fail_on)

    def close(self) -> None:
        self.closed = True


def _connect(
    role: ConnectionRole, fake: _FakeDriverConnection, **profile_kwargs: Any
) -> ConnectionResult:
    profile = Profile(name="t", host="db", **profile_kwargs)
    with patch("mydba_tui.connection.connector.mysql.connector.connect", return_value=fake):
        return connect(profile, "pw", role)


def test_limits_applied_on_ui_and_monitoring_only() -> None:
    """The fixed tool limits go on the UI and Monitoring connections, not the user's."""
    for role in (ConnectionRole.UI, ConnectionRole.MONITORING):
        fake = _FakeDriverConnection()
        _connect(role, fake)
        assert len(fake.log) == 1  # one SET SESSION for all limits (one round trip)
        assert len(TOOL_LIMITS) == 3 and fake.log[0].count(" = ") == len(TOOL_LIMITS)
        assert any("lock_wait_timeout = 5" in s for s in fake.log)
        assert any("max_execution_time = 10000" in s for s in fake.log)
    fake = _FakeDriverConnection()
    _connect(ConnectionRole.WORKSPACE, fake)
    assert fake.log == []


def test_init_command_runs_before_limits_on_every_role() -> None:
    """The init command runs on every connection and the limits come after it."""
    fake = _FakeDriverConnection()
    _connect(ConnectionRole.UI, fake, init_command="SET NAMES utf8mb4")
    assert fake.log[0] == "SET NAMES utf8mb4"
    assert "lock_wait_timeout" in fake.log[1]

    fake = _FakeDriverConnection()
    _connect(ConnectionRole.WORKSPACE, fake, init_command="SET NAMES utf8mb4")
    assert fake.log == ["SET NAMES utf8mb4"]


def test_missing_limit_variable_does_not_stop_the_others() -> None:
    """A server without max_execution_time (error 1193) still gets the lock limits."""
    fake = _FakeDriverConnection(fail_on="max_execution_time")
    _connect(ConnectionRole.MONITORING, fake)
    # The combined SET fails, then one per variable: the two others are set.
    assert len(fake.log) == len(TOOL_LIMITS) - 1
    assert not any("max_execution_time" in s for s in fake.log)
    assert any("SET SESSION lock_wait_timeout = 5" in s for s in fake.log)
    assert any("SET SESSION innodb_lock_wait_timeout = 5" in s for s in fake.log)


def test_setup_statement_count_in_the_sql_log() -> None:
    """One sql.log line per statement that reached the server: 1 normally, 4 on fallback."""
    from mydba_tui.logging.sql_log import statement_count

    before = statement_count()
    _connect(ConnectionRole.UI, _FakeDriverConnection())
    assert statement_count() - before == 1
    before = statement_count()
    _connect(ConnectionRole.UI, _FakeDriverConnection(fail_on="max_execution_time"))
    assert statement_count() - before == 1 + len(TOOL_LIMITS)


def test_session_id_and_role_stored() -> None:
    """The result carries the role and the MySQL session ID."""
    result = _connect(ConnectionRole.UI, _FakeDriverConnection(connection_id=777))
    assert result.role is ConnectionRole.UI
    assert result.session_id == 777


def test_shared_tunnel_port_is_used_and_not_owned() -> None:
    """With a shared tunnel port the result neither creates nor owns a tunnel."""
    profile = Profile(name="t", host="db.internal", port=3306)
    fake = _FakeDriverConnection()
    with (
        patch("mydba_tui.connection.connector.mysql.connector.connect", return_value=fake) as m,
        patch("mydba_tui.connection.tunnel.create_tunnel") as create,
    ):
        result = connect(profile, "pw", ConnectionRole.UI, tunnel_port=40123)
    create.assert_not_called()
    assert m.call_args.kwargs["host"] == "127.0.0.1"
    assert m.call_args.kwargs["port"] == 40123
    assert result.tunnel is None


def test_setup_failure_closes_the_connection() -> None:
    """An init command that fails must not leave a half-open connection."""
    fake = _FakeDriverConnection(fail_on="BOOM")
    profile = Profile(name="t", host="db", init_command="BOOM")
    with (
        patch("mydba_tui.connection.connector.mysql.connector.connect", return_value=fake),
        pytest.raises(mysql_errors.DatabaseError),
    ):
        connect(profile, "pw", ConnectionRole.UI)
    assert fake.closed
