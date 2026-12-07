"""
InnoDB status service.

Builds the concise operational summary shown in the Administration InnoDB
Status tab: history list length (purge lag), active transaction summary, and
the latest detected deadlock. Each data source is read independently and fails
independently, so a missing privilege or disabled counter only affects its own
part. All SQL is written to the SQL log for transparency.
"""

from __future__ import annotations

import re
import time
import weakref
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from mysql.connector import errors as mysql_errors

from mydba_tui.logging import log_sql
from mydba_tui.services.errors import classify
from mydba_tui.services.sql_loader import load_sql, tag_sql

if TYPE_CHECKING:
    from mysql.connector.abstracts import MySQLConnectionAbstract
    from mysql.connector.pooling import PooledMySQLConnection

# Fixed thresholds (configurability is deferred; see the spec design).
HLL_WARN = 100_000
HLL_ERROR = 1_000_000
TRX_AGE_WARN_SECONDS = 60
TRX_AGE_ERROR_SECONDS = 600

_LOG_SOURCE = "administration.innodb_status"

_SQL_FILE_TRX_SUMMARY = "admin/innodb_trx_summary.sql"
_SQL_FILE_COUNTERS = "admin/innodb_status_counters.sql"

# Connections that cannot run the combined counters select (no PROCESS privilege,
# for example); they use one statement per part from then on. Weak keys: a closed
# connection is forgotten with its object, and a reconnect is a new object.
_COMBINED_UNSUPPORTED: weakref.WeakSet[Any] = weakref.WeakSet()
_SQL_HLL_METRIC = (
    "SELECT COUNT FROM information_schema.innodb_metrics WHERE NAME = 'trx_rseg_history_len'"
)
_SQL_DEADLOCK_METRIC = (
    "SELECT COUNT FROM information_schema.innodb_metrics WHERE NAME = 'lock_deadlocks'"
)
_SQL_ENGINE_STATUS = "SHOW ENGINE INNODB STATUS"

# Statement sent to the SQL Workspace (user-facing, so it is not tagged).
WORKSPACE_STATEMENT = _SQL_ENGINE_STATUS

_MAX_REASON_LEN = 120


def _str(val: Any) -> str:
    """Coerce a possibly-None/bytes value to a display string."""
    if val is None:
        return ""
    if isinstance(val, (bytes, bytearray)):
        try:
            return val.decode("utf-8", "replace")
        except Exception:
            return str(val)
    return str(val)


def _int(val: Any) -> int:
    """Coerce a possibly-None numeric value to int (0 on failure)."""
    if val is None:
        return 0
    try:
        return int(val)
    except (ValueError, TypeError):
        return 0


def _reason(exc: BaseException) -> str:
    """Turn a server exception into a short, single-line reason.

    Built on the shared classifier: the hint when there is one (for example
    "Needs the PROCESS privilege."), otherwise the original message.
    """
    err = classify(exc, "administration.innodb_status")
    if err.hint.startswith("Needs the PROCESS privilege"):
        return "requires the PROCESS privilege"
    if err.category.value == "access_denied" and not err.hint:
        return "access denied"
    return err.short_reason()


def _raise_if_connection_lost(exc: BaseException) -> None:
    """Re-raise a lost-connection error so the view can report it.

    Every other failure only affects its own part of the summary.
    """
    if classify(exc, "administration.innodb_status").is_connection_lost:
        raise exc


def is_privilege_reason(reason: str) -> bool:
    """Return True if a reason string means a privilege problem."""
    return reason in ("requires the PROCESS privilege", "access denied")


@dataclass(slots=True)
class HistoryListInfo:
    """History list length (undo records not yet purged).

    Attributes:
        length: The value, or None when unavailable.
        source: Where it came from ("innodb_metrics" or "innodb status").
        error: Short reason when ``length`` is None.
    """

    length: int | None = None
    source: str = ""
    error: str = ""


@dataclass(slots=True)
class TrxSummary:
    """Summary of active InnoDB transactions.

    Attributes:
        available: False when the summary could not be read.
        total: Number of active transactions.
        lock_wait: How many are in LOCK WAIT.
        oldest_age_seconds: Age of the oldest transaction (0 when none).
        oldest_conn_id: Connection id of the oldest transaction (0 when none).
        error: Short reason when unavailable.
    """

    available: bool = False
    total: int = 0
    lock_wait: int = 0
    oldest_age_seconds: int = 0
    oldest_conn_id: int = 0
    error: str = ""


@dataclass(slots=True)
class DeadlockInfo:
    """The latest detected deadlock, as reported by InnoDB.

    Attributes:
        available: False when the status output could not be read.
        found: True when a deadlock section with content exists.
        text: The raw section text (without the dashed section header).
        timestamp: Detection timestamp as InnoDB printed it, or "".
        transactions: Number of transaction blocks in the section.
        rolled_back: Number of the transaction rolled back, if known.
        total_since_startup: Cumulative deadlock count, if known.
        error: Short reason when unavailable.
    """

    available: bool = False
    found: bool = False
    text: str = ""
    timestamp: str = ""
    transactions: int = 0
    rolled_back: int | None = None
    total_since_startup: int | None = None
    error: str = ""


@dataclass(slots=True)
class InnoDbStatus:
    """Everything shown by the InnoDB Status tab for one refresh."""

    history_list: HistoryListInfo
    transactions: TrxSummary
    deadlock: DeadlockInfo
    fetched_at: float = 0.0


@dataclass(slots=True)
class Verdict:
    """Overall health verdict (level is healthy, warn, error, or info)."""

    level: str
    text: str


# --- Pure helpers -----------------------------------------------------------


def threshold_level(value: int, warn: int, error: int) -> str:
    """Classify a value against warn/error thresholds ("ok", "warn", "error")."""
    if value >= error:
        return "error"
    if value >= warn:
        return "warn"
    return "ok"


_SECTION_RE = re.compile(
    r"-{5,}\s*\n\s*LATEST DETECTED DEADLOCK\s*\n-{5,}\s*\n"
    r"(?P<body>.*?)"
    r"(?=\n-{5,}\s*\n[A-Z][A-Z /]+\n-{5,}\s*(?:\n|$)|\Z)",
    re.DOTALL,
)
_TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")
_TRX_BLOCK_RE = re.compile(r"^\*\*\* \(\d+\) TRANSACTION:", re.MULTILINE)
_ROLLBACK_RE = re.compile(r"WE ROLL BACK TRANSACTION \((\d+)\)")
_HLL_RE = re.compile(r"History list length\s+(\d+)")


def parse_history_list_length(status_text: str) -> int | None:
    """Extract the history list length from ``SHOW ENGINE INNODB STATUS`` text."""
    match = _HLL_RE.search(status_text or "")
    return int(match.group(1)) if match else None


def parse_deadlock(status_text: str) -> DeadlockInfo:
    """Extract the latest deadlock section and its summary fields.

    Never raises. When there is no deadlock section, ``found`` is False.
    Unrecognized layouts yield fewer summary fields; the raw text is kept.
    """
    match = _SECTION_RE.search(status_text or "")
    if match is None:
        return DeadlockInfo(available=True, found=False)
    body = match.group("body").strip("\n").rstrip()
    if not body.strip():
        return DeadlockInfo(available=True, found=False)

    timestamp = ""
    for line in body.splitlines():
        if line.strip():
            ts = _TIMESTAMP_RE.match(line.strip())
            timestamp = ts.group(0) if ts else ""
            break

    rollback = _ROLLBACK_RE.search(body)
    return DeadlockInfo(
        available=True,
        found=True,
        text=body,
        timestamp=timestamp,
        transactions=len(_TRX_BLOCK_RE.findall(body)),
        rolled_back=int(rollback.group(1)) if rollback else None,
    )


def split_deadlock_blocks(text: str) -> list[tuple[str, str]]:
    """Split deadlock text into ("text" | "sql", chunk) pairs.

    After a ``MySQL thread id`` line, the lines up to the next ``***`` line are
    the transaction's statement and are marked "sql" so the UI can highlight
    them. If no such line exists the whole text is one "text" chunk.
    """
    blocks: list[tuple[str, str]] = []
    current: list[str] = []
    kind = "text"

    def flush() -> None:
        if current:
            blocks.append((kind, "\n".join(current)))
            current.clear()

    for line in (text or "").splitlines():
        if kind == "sql":
            if line.startswith("***"):
                flush()
                kind = "text"
                current.append(line)
            else:
                current.append(line)
            continue
        current.append(line)
        if line.startswith("MySQL thread id"):
            flush()
            kind = "sql"
    flush()
    return [(k, c) for k, c in blocks if c.strip()]


def compute_verdict(status: InnoDbStatus) -> Verdict:
    """Compute the overall health verdict from a fetched status."""
    hll = status.history_list.length
    trx = status.transactions
    hll_level = threshold_level(hll, HLL_WARN, HLL_ERROR) if hll is not None else "ok"
    age_level = (
        threshold_level(trx.oldest_age_seconds, TRX_AGE_WARN_SECONDS, TRX_AGE_ERROR_SECONDS)
        if trx.available and trx.total > 0
        else "ok"
    )

    errors: list[str] = []
    warns: list[str] = []
    if hll_level == "error":
        errors.append("History list length very high")
    elif hll_level == "warn":
        warns.append("History list length high")
    if age_level == "error":
        errors.append(f"Transaction open for {_short_duration(trx.oldest_age_seconds)}")
    elif age_level == "warn":
        warns.append(f"Transaction open for {_short_duration(trx.oldest_age_seconds)}")
    if trx.available and trx.lock_wait > 0:
        warns.append(f"{trx.lock_wait} transaction(s) waiting on locks")

    if errors:
        return Verdict("error", "; ".join(errors + warns))
    if warns:
        return Verdict("warn", "; ".join(warns))

    reasons = [
        status.history_list.error,
        trx.error,
        status.deadlock.error,
    ]
    if any(is_privilege_reason(r) for r in reasons if r):
        return Verdict("info", "Limited: PROCESS privilege required for some data")
    return Verdict("healthy", "InnoDB looks healthy")


def _short_duration(seconds: int) -> str:
    """Format seconds compactly (e.g. 45s, 12m, 3h 5m)."""
    if seconds < 60:
        return f"{seconds}s"
    minutes, secs = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m {secs}s" if secs else f"{minutes}m"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes}m" if minutes else f"{hours}h"


# --- Queries ----------------------------------------------------------------


def _run(
    connection: MySQLConnectionAbstract | PooledMySQLConnection,
    sql: str,
) -> tuple[list[str], list[Any]]:
    """Execute one statement, log it, and return (column names, rows).

    Raises whatever the server raises; callers decide how to degrade.
    """
    start = time.perf_counter()
    cursor = connection.cursor(buffered=True)
    try:
        cursor.execute(sql)
        description = cursor.description or []
        names = [str(d[0]).lower() for d in description]
        rows = list(cursor.fetchall())
        return names, rows
    finally:
        duration = time.perf_counter() - start
        log_sql(sql, duration, _LOG_SOURCE)
        cursor.close()


def _fetch_metric(
    connection: MySQLConnectionAbstract | PooledMySQLConnection, sql: str
) -> int | None:
    """Read a single innodb_metrics COUNT, or None if absent or unreadable."""
    try:
        _, rows = _run(connection, tag_sql(sql))
    except mysql_errors.Error as exc:
        _raise_if_connection_lost(exc)
        return None
    if rows and rows[0] and rows[0][0] is not None:
        try:
            return int(rows[0][0])
        except (ValueError, TypeError):
            return None
    return None


def _fetch_trx_summary(
    connection: MySQLConnectionAbstract | PooledMySQLConnection,
) -> TrxSummary:
    """Read the active transaction summary."""
    try:
        names, rows = _run(connection, load_sql(_SQL_FILE_TRX_SUMMARY))
    except mysql_errors.Error as exc:
        _raise_if_connection_lost(exc)
        return TrxSummary(available=False, error=_reason(exc))
    if not rows:
        return TrxSummary(available=True)
    row: Any = rows[0]
    idx = {n: i for i, n in enumerate(names)}

    def get(key: str, pos: int) -> Any:
        i = idx.get(key, pos)
        return row[i] if i < len(row) else None

    return TrxSummary(
        available=True,
        total=_int(get("total", 0)),
        lock_wait=_int(get("lock_wait", 1)),
        oldest_age_seconds=_int(get("oldest_age_seconds", 2)),
        oldest_conn_id=_int(get("oldest_conn_id", 3)),
    )


def _fetch_counters(
    connection: MySQLConnectionAbstract | PooledMySQLConnection,
) -> tuple[int | None, int | None, TrxSummary] | None:
    """History list length, deadlocks and the transaction summary in one select.

    Returns None when the server or account cannot run it (remembered for the
    connection), so the caller reads each part separately with its own error.

    Raises:
        Exception: Only when the connection is lost.
    """
    if _remembered_unsupported(connection):
        return None
    try:
        names, rows = _run(connection, load_sql(_SQL_FILE_COUNTERS))
    except mysql_errors.Error as exc:
        _raise_if_connection_lost(exc)
        _remember_unsupported(connection)
        return None
    if not rows or "hll_count" not in names:
        return None
    row: Any = rows[0]
    idx = {n: i for i, n in enumerate(names)}

    def get(key: str) -> Any:
        i = idx.get(key)
        return row[i] if i is not None and i < len(row) else None

    def optional_int(value: Any) -> int | None:
        if value is None:
            return None
        try:
            return int(value)
        except (ValueError, TypeError):
            return None

    trx = TrxSummary(
        available=True,
        total=_int(get("total")),
        lock_wait=_int(get("lock_wait")),
        oldest_age_seconds=_int(get("oldest_age_seconds")),
        oldest_conn_id=_int(get("oldest_conn_id")),
    )
    return optional_int(get("hll_count")), optional_int(get("deadlock_count")), trx


def _remembered_unsupported(connection: Any) -> bool:
    try:
        return connection in _COMBINED_UNSUPPORTED
    except TypeError:
        return False


def _remember_unsupported(connection: Any) -> None:
    try:
        _COMBINED_UNSUPPORTED.add(connection)
    except TypeError:
        pass  # not weak-referenceable (a test fake); retried next load


def _fetch_status_text(
    connection: MySQLConnectionAbstract | PooledMySQLConnection,
) -> tuple[str, str]:
    """Run SHOW ENGINE INNODB STATUS; return (text, error)."""
    try:
        names, rows = _run(connection, tag_sql(_SQL_ENGINE_STATUS))
    except mysql_errors.Error as exc:
        _raise_if_connection_lost(exc)
        return "", _reason(exc)
    if not rows:
        return "", "no output"
    row: Any = rows[0]
    pos = names.index("status") if "status" in names else len(row) - 1
    return _str(row[pos]), ""


def fetch_innodb_status(
    connection: MySQLConnectionAbstract | PooledMySQLConnection,
) -> InnoDbStatus:
    """Fetch the InnoDB status summary.

    ``SHOW ENGINE INNODB STATUS`` runs once per call; its text feeds the
    deadlock parser and the history list length fallback.

    Args:
        connection: Active MySQL connection.

    Returns:
        The summary; each part carries its own error when unavailable.

    Raises:
        Exception: Only when the connection is lost (every other failure is
            recorded on its own part).
    """
    # Two statements when the counters select works (the normal case): the
    # counters, then SHOW ENGINE INNODB STATUS. Four when it does not.
    combined = _fetch_counters(connection)
    if combined is not None:
        hll_value, deadlocks, trx = combined
    else:
        hll_value = _fetch_metric(connection, _SQL_HLL_METRIC)
        trx = _fetch_trx_summary(connection)
    status_text, status_error = _fetch_status_text(connection)

    if hll_value is not None:
        history = HistoryListInfo(length=hll_value, source="innodb_metrics")
    else:
        parsed = parse_history_list_length(status_text) if status_text else None
        if parsed is not None:
            history = HistoryListInfo(length=parsed, source="innodb status")
        else:
            history = HistoryListInfo(error=status_error or "counter not available")

    if status_error:
        deadlock = DeadlockInfo(available=False, error=status_error)
    else:
        deadlock = parse_deadlock(status_text)
        deadlock.total_since_startup = (
            deadlocks if combined is not None else _fetch_metric(connection, _SQL_DEADLOCK_METRIC)
        )

    return InnoDbStatus(
        history_list=history,
        transactions=trx,
        deadlock=deadlock,
        fetched_at=time.time(),
    )
