"""
Replication statement forms by server version.

MySQL renamed its replication statements over time, and the old forms were
removed. The right form is known from the server version, so the application
sends only that one and never tries a form that is expected to fail (a failed
probe still costs a network round trip; ``docs/16-coding-standards.md``, SQL
Round Trips).

- ``SHOW REPLICA STATUS`` and ``SHOW REPLICAS`` from MySQL 8.0.22; before that
  ``SHOW SLAVE STATUS`` and ``SHOW SLAVE HOSTS``.
- ``SHOW BINARY LOG STATUS`` from MySQL 8.2.0; before that ``SHOW MASTER STATUS``
  (removed in 8.4).
- MariaDB (best effort) accepts the ``SLAVE`` and ``MASTER`` forms in every
  version, so those are used.
- Percona and Aurora report the MySQL version they are based on. Aurora MySQL 3
  reports ``8.0.mysql_aurora.3.x.y`` (based on 8.0.23 or later); Aurora MySQL 2
  reports ``5.7.mysql_aurora.2.x.y``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_VERSION_RE = re.compile(r"^\s*(\d+)\.(\d+)(?:\.(\d+))?")

# Aurora MySQL 3 reports no numeric patch level; it is based on MySQL 8.0.23 or later.
_AURORA_8_0_PATCH = 23


@dataclass(frozen=True, slots=True)
class ReplicationSyntax:
    """The replication statement forms for one server.

    Attributes:
        replica_status: ``SHOW REPLICA STATUS`` or ``SHOW SLAVE STATUS``.
        replicas: ``SHOW REPLICAS`` or ``SHOW SLAVE HOSTS``.
        binlog_status: ``SHOW BINARY LOG STATUS`` or ``SHOW MASTER STATUS``.
        guessed: True when the version could not be read, so the newest forms
            were chosen without evidence. A statement of a guessed syntax may
            be retried once in the older form if the server rejects it.
    """

    replica_status: str = "SHOW REPLICA STATUS"
    replicas: str = "SHOW REPLICAS"
    binlog_status: str = "SHOW BINARY LOG STATUS"
    guessed: bool = False

    def legacy(self) -> ReplicationSyntax:
        """The old forms (``SLAVE`` and ``MASTER``), used to retry a guessed syntax."""
        return ReplicationSyntax(
            replica_status="SHOW SLAVE STATUS",
            replicas="SHOW SLAVE HOSTS",
            binlog_status="SHOW MASTER STATUS",
            guessed=False,
        )


NEWEST_SYNTAX = ReplicationSyntax(guessed=True)
"""Used when the server version is unknown."""


def parse_version(version: str, vendor: str = "") -> tuple[int, int, int] | None:
    """Read ``(major, minor, patch)`` from a version string.

    Handles ``8.4.0``, ``8.0.35-27`` (Percona), ``11.4.2-MariaDB`` and the
    Aurora forms ``8.0.mysql_aurora.3.05.2`` and ``5.7.mysql_aurora.2.11.2``
    (no numeric patch level).

    Returns:
        The three numbers, or None when the text does not start with a version.
    """
    match = _VERSION_RE.match(version or "")
    if match is None:
        return None
    major, minor = int(match.group(1)), int(match.group(2))
    if match.group(3) is not None:
        return major, minor, int(match.group(3))
    if vendor == "aurora" and (major, minor) == (8, 0):
        return major, minor, _AURORA_8_0_PATCH
    return major, minor, 0


def replication_syntax(version: str, vendor: str = "") -> ReplicationSyntax:
    """Choose the replication statement forms for a server.

    Args:
        version: The server version string (``ServerInfo.version``).
        vendor: The detected vendor (``mariadb`` uses the old forms).

    Returns:
        The syntax for the server; the newest forms, marked as guessed, when the
        version cannot be read.
    """
    if vendor == "mariadb" or "mariadb" in (version or "").lower():
        return ReplicationSyntax(
            replica_status="SHOW SLAVE STATUS",
            replicas="SHOW SLAVE HOSTS",
            binlog_status="SHOW MASTER STATUS",
        )
    parsed = parse_version(version, vendor)
    if parsed is None:
        return NEWEST_SYNTAX
    major, minor, patch = parsed
    new_names = (major, minor, patch) >= (8, 0, 22)
    new_binlog = (major, minor) >= (8, 2)
    return ReplicationSyntax(
        replica_status="SHOW REPLICA STATUS" if new_names else "SHOW SLAVE STATUS",
        replicas="SHOW REPLICAS" if new_names else "SHOW SLAVE HOSTS",
        binlog_status="SHOW BINARY LOG STATUS" if new_binlog else "SHOW MASTER STATUS",
    )
