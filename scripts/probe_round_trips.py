#!/usr/bin/env python3
"""Read-only round-trip probe (spec ``remote-connection-speed``, task 1).

Connects with a stored profile through the application's own ``connect()``
(so the SSH tunnel is used), then times the statements the design proposes and
prints what runs, what fails (error number and text), and how long each takes.
It changes nothing on the server: only ``SELECT`` and ``SHOW`` statements, plus
one ``SET SESSION`` on the probe's own connection.

Usage (from the project root, with the project virtualenv)::

    .venv/bin/python scripts/probe_round_trips.py PROFILE_NAME [--runs 10] [--ask-password]

It asks for the password when the profile has none; ``--ask-password`` asks even
when the profile stores one (a stored password that is out of date is refused by
the server).

A profile is one endpoint (ADR-0006), so run it once for the writer and once
for a reader. The output has no password and no SQL result data beyond the
detection facts (version, host name, user), so it is safe to paste.

The statements are copies of the ones in ``design.md`` (sections 4.2 and 5);
the application files ``sql/monitoring/tick.sql`` and
``sql/server/detection.sql`` replace them in tasks 5 and 7.
"""

from __future__ import annotations

import argparse
import getpass
import statistics
import sys
import time
from pathlib import Path
from typing import Any

from mydba_tui.config.profiles import load_profiles
from mydba_tui.connection.connector import connect
from mydba_tui.connection.roles import ConnectionRole

_TICK_VARIABLES = "'max_connections', 'innodb_buffer_pool_size', 'innodb_page_size'"

_TICK_VARIABLES_PART = f"""
SELECT 'v' AS kind, VARIABLE_NAME AS name, VARIABLE_VALUE AS value
  FROM performance_schema.global_variables
 WHERE VARIABLE_NAME IN ({_TICK_VARIABLES})
"""
_TICK_HISTORY_PART = """
SELECT 'm' AS kind, NAME AS name, CAST(`COUNT` AS CHAR) AS value
  FROM information_schema.innodb_metrics WHERE NAME = 'trx_rseg_history_len'
"""
_TICK_LOCKS_PART = """
SELECT 'l' AS kind, 'waits' AS name, CAST(COUNT(*) AS CHAR) AS value
  FROM sys.innodb_lock_waits
UNION ALL
SELECT 'l', 'longest', CAST(IFNULL(MAX(wait_age_secs), 0) AS CHAR)
  FROM sys.innodb_lock_waits
"""
_TICK_SELECT = f"""
SELECT 'v' AS kind, VARIABLE_NAME AS name, VARIABLE_VALUE AS value
  FROM performance_schema.global_variables
 WHERE VARIABLE_NAME IN ({_TICK_VARIABLES})
UNION ALL
SELECT 'm', NAME, CAST(`COUNT` AS CHAR)
  FROM information_schema.innodb_metrics WHERE NAME = 'trx_rseg_history_len'
UNION ALL
SELECT 'l', 'waits', CAST(COUNT(*) AS CHAR) FROM sys.innodb_lock_waits
UNION ALL
SELECT 'l', 'longest', CAST(IFNULL(MAX(wait_age_secs), 0) AS CHAR) FROM sys.innodb_lock_waits
"""

_DETECTION_VARIABLE_NAMES = (
    "'aurora_version', 'aurora_server_id', 'innodb_version', 'wsrep_cluster_name', "
    "'wsrep_node_name', 'innodb_read_only', 'lower_case_table_names'"
)
_DETECTION_VARIABLES_PART = f"""
SELECT VARIABLE_NAME AS k, VARIABLE_VALUE AS v
  FROM performance_schema.global_variables
 WHERE VARIABLE_NAME IN ({_DETECTION_VARIABLE_NAMES})
"""
_DETECTION_CHANNELS = """
SELECT 'replica_channels', COUNT(*)
  FROM performance_schema.replication_connection_configuration
"""
_DETECTION_HOSTS = """
SELECT 'replica_hosts',
       GROUP_CONCAT(DISTINCT PROCESSLIST_HOST ORDER BY PROCESSLIST_HOST SEPARATOR ',')
  FROM performance_schema.threads WHERE PROCESSLIST_COMMAND LIKE 'Binlog Dump%'
"""
_DETECTION_SELECT = f"""
SELECT VARIABLE_NAME AS k, VARIABLE_VALUE AS v
  FROM performance_schema.global_variables
 WHERE VARIABLE_NAME IN ({_DETECTION_VARIABLE_NAMES})
UNION ALL SELECT 'version', @@version
UNION ALL SELECT 'version_comment', @@version_comment
UNION ALL SELECT 'hostname', @@hostname
UNION ALL SELECT 'port', @@port
UNION ALL SELECT 'current_user', CURRENT_USER()
UNION ALL SELECT 'database', DATABASE()
UNION ALL SELECT 'connection_id', CONNECTION_ID()
UNION ALL SELECT 'replica_channels', COUNT(*)
  FROM performance_schema.replication_connection_configuration
UNION ALL SELECT 'replica_hosts',
       GROUP_CONCAT(DISTINCT PROCESSLIST_HOST ORDER BY PROCESSLIST_HOST SEPARATOR ',')
  FROM performance_schema.threads WHERE PROCESSLIST_COMMAND LIKE 'Binlog Dump%'
"""

_SET_SESSION = (
    "SET SESSION lock_wait_timeout = 5, innodb_lock_wait_timeout = 5, max_execution_time = 10000"
)


def _error_text(exc: Exception) -> str:
    """Error number and text of a driver error, never more."""
    errno = getattr(exc, "errno", None)
    message = getattr(exc, "msg", None) or str(exc)
    return f"error {errno if errno is not None else '-'}: {message}"


class Probe:
    """Runs statements on one connection and prints one result line each."""

    def __init__(self, raw: Any, runs: int) -> None:
        self._raw = raw
        self._runs = runs

    def run(
        self, label: str, sql: str, *, show_rows: bool = False, runs: int | None = None
    ) -> None:
        """Run ``sql`` several times; print rows, time (median and worst), or the error."""
        count = runs if runs is not None else self._runs
        timings: list[float] = []
        rows: list[Any] = []
        for _ in range(count):
            start = time.perf_counter()
            cursor = self._raw.cursor(buffered=True)
            try:
                cursor.execute(sql)
                rows = cursor.fetchall() if cursor.description else []
            except Exception as exc:
                print(f"  {label}: FAILED, {_error_text(exc)}")
                return
            finally:
                cursor.close()
            timings.append(time.perf_counter() - start)
        median = statistics.median(timings) * 1000
        worst = max(timings) * 1000
        print(f"  {label}: ok, rows={len(rows)}, median={median:.0f} ms, worst={worst:.0f} ms")
        if show_rows:
            for row in rows:
                print("      " + " | ".join("NULL" if v is None else str(v) for v in row))


def _find_profile(name: str) -> Any:
    for profile in load_profiles():
        if profile.name == name:
            return profile
    names = ", ".join(p.name for p in load_profiles()) or "(none)"
    print(f"No profile named {name!r}. Profiles: {names}", file=sys.stderr)
    raise SystemExit(2)


def main() -> None:
    """Entry point."""
    parser = argparse.ArgumentParser(description="Read-only round-trip probe.")
    parser.add_argument("profile", help="Name of a stored connection profile")
    parser.add_argument("--runs", type=int, default=10, help="Runs per statement (default 10)")
    parser.add_argument(
        "--ask-password",
        action="store_true",
        help="Prompt for the password even when the profile stores one",
    )
    args = parser.parse_args()

    profile = _find_profile(args.profile)
    password = ""
    # connect() reads ~/.my.cnf on its own when the profile has no login path, so a
    # profile without a password is not a reason to ask when that file exists.
    has_credentials = bool(
        profile.password
        or profile.login_path
        or profile.option_file
        or (Path.home() / ".my.cnf").exists()
    )
    if args.ask_password or not has_credentials:
        who = profile.username or "(user from option files)"
        password = getpass.getpass(f"Password for {who}@{profile.host}: ")

    print(f"Connecting to profile {profile.name!r} (tunnel: {profile.ssh_tunnel is not None}) ...")
    result = connect(profile, password, role=ConnectionRole.MONITORING)
    raw = result.connection
    probe = Probe(raw, args.runs)
    try:
        print("\n1. Server")
        probe.run(
            "performance_schema, version, lower_case_table_names",
            "SELECT @@performance_schema, @@version, @@lower_case_table_names",
            show_rows=True,
            runs=1,
        )
        probe.run(
            "aurora variables",
            "SHOW GLOBAL VARIABLES LIKE 'aurora%'",
            show_rows=True,
            runs=1,
        )

        print("\n2. Round trip floor")
        probe.run("SELECT 1", "SELECT 1")

        print("\n3. Monitoring tick (design 4.2)")
        probe.run("SHOW GLOBAL STATUS", "SHOW GLOBAL STATUS")
        probe.run("tick select (all parts)", _TICK_SELECT, show_rows=True, runs=1)
        probe.run("tick select (timing)", _TICK_SELECT)
        probe.run("  part: global_variables", _TICK_VARIABLES_PART)
        probe.run("  part: innodb_metrics", _TICK_HISTORY_PART)
        probe.run("  part: sys.innodb_lock_waits", _TICK_LOCKS_PART)

        print("\n4. Server detection (design 5)")
        probe.run("detection select (rows)", _DETECTION_SELECT, show_rows=True, runs=1)
        probe.run("detection select (timing)", _DETECTION_SELECT)
        probe.run("  part: global_variables", _DETECTION_VARIABLES_PART)
        probe.run(
            "  part: replication_connection_configuration",
            _DETECTION_CHANNELS,
        )
        probe.run("  part: threads (Binlog Dump)", _DETECTION_HOSTS)

        print("\n5. Session setup in one statement (design 6)")
        probe.run("SET SESSION a, b, c", _SET_SESSION, runs=1)

        print("\n6. Replication statements")
        for label, sql in (
            ("SHOW REPLICA STATUS", "SHOW REPLICA STATUS"),
            ("SHOW SLAVE STATUS", "SHOW SLAVE STATUS"),
            ("SHOW REPLICAS", "SHOW REPLICAS"),
            ("SHOW SLAVE HOSTS", "SHOW SLAVE HOSTS"),
            ("SHOW BINARY LOG STATUS", "SHOW BINARY LOG STATUS"),
            ("SHOW MASTER STATUS", "SHOW MASTER STATUS"),
        ):
            probe.run(label, sql, runs=1)
    finally:
        result.close()
    print("\nDone. Nothing was changed on the server.")


if __name__ == "__main__":
    main()
