"""Tests for server vendor identification logic."""

from mydba_tui.server.detection import ServerInfo, _identify_vendor


def test_identify_oracle_mysql() -> None:
    """Should identify Oracle MySQL from version_comment."""
    info = ServerInfo(version="8.4.0", version_comment="MySQL Community Server - GPL")
    _identify_vendor(info)
    assert info.vendor == "oracle"


def test_identify_percona_server() -> None:
    """Should identify Percona Server from version_comment."""
    info = ServerInfo(version="8.0.35-27", version_comment="Percona Server (GPL)")
    _identify_vendor(info)
    assert info.vendor == "percona"


def test_identify_aurora() -> None:
    """Should identify Aurora when aurora_version is set."""
    info = ServerInfo(
        version="8.0.35",
        version_comment="Source distribution",
        aurora_version="3.04.3",
    )
    _identify_vendor(info)
    assert info.vendor == "aurora"


def test_identify_pxc() -> None:
    """Should identify PXC when wsrep_cluster_name is set."""
    info = ServerInfo(
        version="8.0.35-27",
        version_comment="Percona XtraDB Cluster",
        wsrep_cluster_name="my_cluster",
    )
    _identify_vendor(info)
    assert info.vendor == "pxc"


def test_identify_mariadb() -> None:
    """Should identify MariaDB from version string."""
    info = ServerInfo(version="11.4.2-MariaDB", version_comment="MariaDB Server")
    _identify_vendor(info)
    assert info.vendor == "mariadb"


def test_aurora_takes_priority_over_percona() -> None:
    """Aurora detection should take priority (Aurora uses Percona patches)."""
    info = ServerInfo(
        version="8.0.35",
        version_comment="Source distribution",
        aurora_version="3.04.3",
        wsrep_cluster_name="",
    )
    _identify_vendor(info)
    assert info.vendor == "aurora"


def test_pxc_takes_priority_over_percona_comment() -> None:
    """PXC detection should take priority over generic Percona comment."""
    info = ServerInfo(
        version="8.0.35",
        version_comment="Percona XtraDB Cluster binary",
        wsrep_cluster_name="production_cluster",
    )
    _identify_vendor(info)
    assert info.vendor == "pxc"


def test_unknown_defaults_to_oracle() -> None:
    """Unknown version_comment should default to oracle."""
    info = ServerInfo(version="8.0.35", version_comment="Custom Build")
    _identify_vendor(info)
    assert info.vendor == "oracle"


# --- One-select detection (remote-connection-speed) ---

from typing import Any  # noqa: E402

from mysql.connector import errors as me  # noqa: E402

from mydba_tui.server.detection import detect  # noqa: E402


class _Cursor:
    def __init__(self, conn: "_Conn") -> None:
        self._conn = conn
        self._rows: list[tuple[Any, ...]] = []

    def execute(self, sql: str) -> None:
        self._conn.sent.append(sql)
        for key, value in self._conn.script.items():
            if key in sql:
                if isinstance(value, Exception):
                    raise value
                self._rows = value
                return
        self._rows = []

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows

    def close(self) -> None:
        pass


class _Conn:
    def __init__(self, script: dict[str, Any]) -> None:
        self.script = script
        self.sent: list[str] = []

    def cursor(self, buffered: bool = False) -> _Cursor:
        return _Cursor(self)


def _rows(**facts: Any) -> list[tuple[Any, Any]]:
    base: dict[str, Any] = {
        "version": "8.4.10",
        "version_comment": "MySQL Community Server - GPL",
        "hostname": "db1",
        "port": "3306",
        "current_user": "dba@%",
        "database": None,
        "connection_id": "42",
        "replica_channels": "0",
        "replica_hosts": None,
        "innodb_read_only": "OFF",
        "lower_case_table_names": "0",
    }
    base.update(facts)
    return list(base.items())


_COMBINED = "performance_schema.global_variables"


def test_one_statement_for_a_standalone_server() -> None:
    conn = _Conn({_COMBINED: _rows()})
    info = detect(conn)  # type: ignore[arg-type]
    assert len(conn.sent) == 1
    assert info.detection_mode == "combined"
    assert (info.version, info.hostname, info.port, info.connection_id) == (
        "8.4.10",
        "db1",
        3306,
        42,
    )
    assert info.current_user == "dba@%" and info.current_database == ""
    assert info.vendor == "oracle" and info.role == ""
    assert info.replica_channels == 0 and info.replica_hosts == ()


def test_role_replica_from_configured_channels() -> None:
    conn = _Conn({_COMBINED: _rows(replica_channels="2")})
    info = detect(conn)  # type: ignore[arg-type]
    assert info.role == "replica" and info.replica_channels == 2
    assert len(conn.sent) == 1


def test_role_primary_from_binlog_dump_hosts() -> None:
    conn = _Conn({_COMBINED: _rows(replica_hosts="10.0.0.5,10.0.0.6")})
    info = detect(conn)  # type: ignore[arg-type]
    assert info.role == "primary"
    assert info.replica_hosts == ("10.0.0.5", "10.0.0.6")


def test_aurora_writer_and_reader() -> None:
    aurora = {
        "aurora_version": "3.12.0",
        "aurora_server_id": "instance-1",
        "innodb_version": "8.0.44",
        "version": "8.0.44",
        "version_comment": "43bedfc0",
        "replica_hosts": "10.26.51.35",
    }
    writer = detect(_Conn({_COMBINED: _rows(**aurora)}))  # type: ignore[arg-type]
    assert writer.vendor == "aurora" and writer.role == "writer"
    assert writer.aurora_server_id == "instance-1" and writer.innodb_version == "8.0.44"
    assert writer.replica_hosts == ("10.26.51.35",)  # a binlog consumer; role stays writer
    reader = detect(_Conn({_COMBINED: _rows(**{**aurora, "innodb_read_only": "ON"})}))  # type: ignore[arg-type]
    assert reader.role == "reader"


def test_pxc_and_lower_case_names() -> None:
    conn = _Conn(
        {
            _COMBINED: _rows(
                version="8.0.35-27",
                version_comment="Percona XtraDB Cluster",
                wsrep_cluster_name="c1",
                wsrep_node_name="n1",
                lower_case_table_names="1",
            )
        }
    )
    info = detect(conn)  # type: ignore[arg-type]
    assert info.vendor == "pxc" and info.wsrep_node_name == "n1"
    assert info.lower_case_names == 1


def _fallback_script(**extra: Any) -> dict[str, Any]:
    script: dict[str, Any] = {
        _COMBINED: me.ProgrammingError(msg="no table", errno=1146),
        "SELECT @@version": [
            ("8.4.10", "MySQL Community Server - GPL", "db1", "3306", "dba@%", "app", "7")
        ],
        "SHOW GLOBAL VARIABLES": [("innodb_read_only", "OFF"), ("lower_case_table_names", "2")],
    }
    script.update(extra)
    return script


def test_fallback_standalone_uses_four_statements_and_same_result() -> None:
    conn = _Conn(_fallback_script())
    info = detect(conn)  # type: ignore[arg-type]
    assert info.detection_mode == "separate"
    # The failed one-select attempt, then select, variables, replica status, replicas.
    assert len(conn.sent) == 5
    assert "SHOW REPLICA STATUS" in conn.sent[3] and "SHOW REPLICAS" in conn.sent[4]
    assert (info.version, info.current_database, info.connection_id) == ("8.4.10", "app", 7)
    assert info.role == "" and info.lower_case_names == 2


def test_fallback_replica_and_primary() -> None:
    replica = detect(_Conn(_fallback_script(**{"SHOW REPLICA STATUS": [("Waiting",)]})))  # type: ignore[arg-type]
    assert replica.role == "replica"
    primary = detect(  # type: ignore[arg-type]
        _Conn(_fallback_script(**{"SHOW REPLICAS": [("2", "", "3306", "1", "uuid")]}))
    )
    assert primary.role == "primary" and primary.replica_hosts == ("unknown",)


def test_fallback_old_version_uses_slave_forms() -> None:
    script = _fallback_script()
    script["SELECT @@version"] = [("8.0.21", "MySQL", "db1", "3306", "u", "", "1")]
    conn = _Conn(script)
    detect(conn)  # type: ignore[arg-type]
    assert any("SHOW SLAVE STATUS" in s for s in conn.sent)
    assert not any("SHOW REPLICA STATUS" in s for s in conn.sent)


def test_fallback_aurora_sends_no_replication_statement() -> None:
    script = _fallback_script()
    script["SHOW GLOBAL VARIABLES"] = [("aurora_version", "3.12.0"), ("innodb_read_only", "ON")]
    conn = _Conn(script)
    info = detect(conn)  # type: ignore[arg-type]
    assert len(conn.sent) == 3 and info.role == "reader"  # failed attempt + 2


def test_detection_never_raises() -> None:
    gone = me.OperationalError(msg="gone", errno=2013)
    conn = _Conn({"": gone})
    info = detect(conn)  # type: ignore[arg-type]
    assert info.version == "" and info.role == ""
