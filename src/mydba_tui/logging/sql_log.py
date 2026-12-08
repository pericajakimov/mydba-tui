"""
SQL log.

Records every SQL statement executed against the database server.
Each entry contains a timestamp, execution duration, source module,
and the SQL text collapsed to a single line.

The SQL log is intentionally separate from the application log.
It exists for transparency, debugging, and query optimization.
"""

import logging
import re
import threading
import traceback
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from mydba_tui.config.paths import get_config_dir
from mydba_tui.utils.sql_tokens import SpanKind, scan_comments

SQL_LOG_FILENAME = "sql.log"
"""Default SQL log filename."""

_WHITESPACE_PATTERN = re.compile(r"\s+")
"""Pattern matching consecutive whitespace characters."""

LINE_COMMENT_END_MARKER = "///"
"""Written where a ``--`` or ``#`` comment ends in a collapsed log line."""


def get_sql_log_path() -> Path:
    """Return the path to the SQL log file.

    Returns:
        Path to sql.log inside the logs directory.
    """
    return get_config_dir() / "logs" / SQL_LOG_FILENAME


def collapse_sql(sql: str) -> str:
    """Collapse a multi-line SQL statement into a single line.

    Nothing is removed: the log shows the statement as it was sent, including
    comments, executable comments (``/*!80000 ... */``) and optimizer hints
    (``/*+ ... */``), which change what runs. Newlines, tabs, and consecutive
    spaces become a single space so every entry occupies exactly one line.
    Where a ``--`` or ``#`` comment ends, ``///`` is written after it, so the
    reader sees where the comment stops and the SQL goes on.

    Args:
        sql: Raw SQL text, possibly multi-line with comments.

    Returns:
        Single-line SQL string.
    """
    pieces: list[str] = []
    position = 0
    for span in scan_comments(sql):
        if span.kind != SpanKind.LINE:
            continue
        # A comment that ends the text needs no marker.
        if not sql[span.end :].strip():
            continue
        pieces.append(sql[position : span.end])
        pieces.append(f" {LINE_COMMENT_END_MARKER} ")
        position = span.end
    pieces.append(sql[position:])
    return _WHITESPACE_PATTERN.sub(" ", "".join(pieces)).strip()


_statements = threading.local()
"""Per-thread count of statements written to the SQL log (one per round trip)."""


def statement_count() -> int:
    """Statements logged so far on the calling thread.

    ``log_sql`` is called once for every statement that reaches the server, so
    the difference between two readings on the same thread is the number of
    round trips in between. ``timed`` and ``worker_span`` use it to write
    ``statements=N`` to ``app.log``. It is only a number, never SQL text.
    """
    return int(getattr(_statements, "count", 0))


ui_thread_query_hook: list[Callable[[str], None]] = []
"""Test hooks, called with the source name of a statement sent on the UI thread."""


def _report_ui_thread_query(source: str, duration_seconds: float) -> None:
    """Warn that a statement ran on the UI thread (``docs/16-coding-standards.md``).

    The UI thread must never talk to the database: on a slow link one statement
    freezes the interface for a round trip. The line has the source name, the
    duration, and the screen, never SQL text. At ``DEBUG`` it adds the stack.
    """
    from mydba_tui.logging.nav import current_screen_name

    log = logging.getLogger("mydba.ui")
    log.warning(
        "Query on UI thread: source=%s ms=%d screen=%s",
        source,
        round(duration_seconds * 1000),
        current_screen_name(),
    )
    if log.isEnabledFor(logging.DEBUG):
        # File, line, and function only: the source lines of a call site can hold SQL.
        frames = traceback.extract_stack()[:-2]
        text = "\n".join(f"  {f.filename}:{f.lineno} in {f.name}" for f in frames)
        log.debug("Stack of the UI-thread query:\n%s", text)
    for hook in list(ui_thread_query_hook):
        hook(source)


def log_sql(sql: str, duration_seconds: float, source: str) -> None:
    """Write a SQL statement to the SQL log.

    Each log entry has the format:
        2024-01-15 10:23:45 | 0.023s | browser.tables | SELECT ...

    Args:
        sql: The SQL statement that was executed.
        duration_seconds: Execution time in seconds.
        source: Identifier for the originating module (e.g. "browser.tables",
            "server.detection", "workspace.execute").
    """
    from mydba_tui.connection.guard import _on_ui_thread, last_used_role

    _statements.count = statement_count() + 1
    if _on_ui_thread():
        _report_ui_thread_query(source, duration_seconds)

    # Name the connection that ran the statement (workspace, ui, monitoring) unless
    # the source already says it, so the log shows which of the three sessions it was.
    role = last_used_role()
    if role and not source.startswith(role):
        source = f"{source}@{role}"
    log_path = get_sql_log_path()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    duration = f"{duration_seconds:.3f}s"
    collapsed = collapse_sql(sql)

    line = f"{timestamp} | {duration} | {source} | {collapsed}\n"

    with log_path.open("a", encoding="utf-8") as f:
        f.write(line)
