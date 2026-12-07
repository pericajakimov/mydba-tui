"""Tests for the version-based replication statement forms."""

import pytest

from mydba_tui.server.syntax import NEWEST_SYNTAX, parse_version, replication_syntax

NEW_NAMES = ("SHOW REPLICA STATUS", "SHOW REPLICAS")
OLD_NAMES = ("SHOW SLAVE STATUS", "SHOW SLAVE HOSTS")


def _names(version: str, vendor: str = "") -> tuple[str, str, str]:
    s = replication_syntax(version, vendor)
    return s.replica_status, s.replicas, s.binlog_status


@pytest.mark.parametrize(
    ("version", "vendor", "names", "binlog"),
    [
        ("5.7.44", "oracle", OLD_NAMES, "SHOW MASTER STATUS"),
        ("8.0.21", "oracle", OLD_NAMES, "SHOW MASTER STATUS"),
        ("8.0.22", "oracle", NEW_NAMES, "SHOW MASTER STATUS"),
        ("8.0.35", "oracle", NEW_NAMES, "SHOW MASTER STATUS"),
        ("8.1.0", "oracle", NEW_NAMES, "SHOW MASTER STATUS"),
        ("8.2.0", "oracle", NEW_NAMES, "SHOW BINARY LOG STATUS"),
        ("8.4.10", "oracle", NEW_NAMES, "SHOW BINARY LOG STATUS"),
        ("9.7.0", "oracle", NEW_NAMES, "SHOW BINARY LOG STATUS"),
        ("8.0.35-27", "percona", NEW_NAMES, "SHOW MASTER STATUS"),
        ("8.4.2-2", "percona", NEW_NAMES, "SHOW BINARY LOG STATUS"),
        ("8.0.mysql_aurora.3.05.2", "aurora", NEW_NAMES, "SHOW MASTER STATUS"),
        ("5.7.mysql_aurora.2.11.2", "aurora", OLD_NAMES, "SHOW MASTER STATUS"),
        ("8.0.35", "aurora", NEW_NAMES, "SHOW MASTER STATUS"),
        ("11.4.2-MariaDB", "mariadb", OLD_NAMES, "SHOW MASTER STATUS"),
        ("10.5.0-MariaDB", "", OLD_NAMES, "SHOW MASTER STATUS"),
    ],
)
def test_forms_by_version(version: str, vendor: str, names: tuple[str, str], binlog: str) -> None:
    assert _names(version, vendor) == (names[0], names[1], binlog)
    assert replication_syntax(version, vendor).guessed is False


@pytest.mark.parametrize("version", ["", "unknown", "x.y.z"])
def test_unparseable_version_is_guessed_newest(version: str) -> None:
    syntax = replication_syntax(version)
    assert syntax == NEWEST_SYNTAX
    assert syntax.guessed is True
    assert syntax.replica_status == "SHOW REPLICA STATUS"
    assert syntax.binlog_status == "SHOW BINARY LOG STATUS"


def test_legacy_forms_for_the_one_retry() -> None:
    legacy = NEWEST_SYNTAX.legacy()
    assert legacy.replica_status == "SHOW SLAVE STATUS"
    assert legacy.replicas == "SHOW SLAVE HOSTS"
    assert legacy.binlog_status == "SHOW MASTER STATUS"
    assert legacy.guessed is False


def test_parse_version() -> None:
    assert parse_version("8.4.10") == (8, 4, 10)
    assert parse_version("8.0.35-27") == (8, 0, 35)
    assert parse_version("8.0.mysql_aurora.3.05.2", "aurora") == (8, 0, 23)
    assert parse_version("5.7.mysql_aurora.2.11.2", "aurora") == (5, 7, 0)
    assert parse_version("nonsense") is None
