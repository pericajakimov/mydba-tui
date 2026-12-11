"""
Details and copy text of the Administration SQL-focused views.

The Process List, Transactions, InnoDB Locks, Metadata Locks, the deadlock, an
account's grants and a statement digest are views about SQL: the statements come
first and everything else is a ``-- `` comment above them, so a copy can be pasted
into the SQL Workspace and run (``docs/09-rendering.md``, Copy Text).

The ``*_details`` functions return the ``(label, value)`` pairs that both the detail
modal (as markup, ``details_markup``) and the copy text (as comments) are built from,
so the two cannot drift apart. The ``*_doc`` functions take plain model objects (and
the phrase that names one of the tool's own sessions), so they are tested without a
screen. Also home of the small text helpers the Administration views share.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Literal

from rich.markup import escape as rich_escape

from mydba_tui.renderers.copy_text import (
    CopyDoc,
    Part,
    info_document,
    markup_to_plain,
    sql_document,
    terminate,
)
from mydba_tui.renderers.table import table_text
from mydba_tui.services.errors import DbError
from mydba_tui.services.innodb_status import DeadlockInfo, split_deadlock_blocks
from mydba_tui.services.locks import LockWait
from mydba_tui.services.metadata_locks import MetadataLockWait
from mydba_tui.services.performance import GridData, StatementDigestSample
from mydba_tui.services.processlist import ProcessRow
from mydba_tui.services.transactions import StatementHistoryEntry, TransactionRow
from mydba_tui.services.users import UserAccount
from mydba_tui.ui.errors import error_markup

Pairs = list[tuple[str, str]]

NOT_READ: Literal["not_read"] = "not_read"
"""A load the copy did not wait for (it timed out): the document says so."""

History = Sequence[StatementHistoryEntry] | DbError | None | Literal["not_read"]
"""Statement history: the entries, the error, ``None`` (not connected) or ``NOT_READ``."""

Grants = Sequence[str] | DbError | None | Literal["not_read"]


# --- Small text helpers shared with the Administration views -------------------


def meta_value(val: object) -> str:
    """A metadata value for display; empty or ``None`` shows as ``None``.

    Mirrors the MySQL client and Workbench (an unset DB or State shows as ``None``).
    """
    s = "" if val is None else str(val)
    return s if s.strip() else "None"


def format_seconds(seconds: int) -> str:
    """A whole-second duration in human-readable form.

    Examples: 42 -> "42s", 95 -> "1m 35s", 11760 -> "3h 16m 0s".
    """
    if seconds < 60:
        return f"{seconds}s"
    minutes, secs = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m {secs}s"
    hours, mins = divmod(minutes, 60)
    if hours < 24:
        return f"{hours}h {mins}m {secs}s"
    days, hrs = divmod(hours, 24)
    return f"{days}d {hrs}h {mins}m {secs}s"


def format_time_field(seconds: int) -> str:
    """The Time field as raw seconds plus a human-readable form."""
    return f"{seconds} ({format_seconds(seconds)})"


def explain_mode(mode: str) -> str:
    """A lock mode or type as ``CODE (Explanation)`` for the detail views."""
    from mydba_tui.renderers.table import explain_lock_mode

    code = (mode or "").strip()
    if not code:
        return "None"
    explanation = explain_lock_mode(code)
    return f"{code} ({explanation})" if explanation and explanation != code else code


def details_markup(pairs: Iterable[tuple[str, str]]) -> str:
    """``[bold]Label:[/bold] value`` lines for a detail modal (values escaped)."""
    return "\n".join(f"[bold]{label}:[/bold] {rich_escape(value)}" for label, value in pairs)


def _with_phrase(value: object, phrase: str) -> str:
    return f"{value} ({phrase})" if phrase else str(value)


def _error_text(err: DbError) -> str:
    return markup_to_plain(error_markup(err))


# --- Statement history ---------------------------------------------------------


def history_parts(title: str, history: History) -> tuple[list[Part], bool]:
    """The statement-history blocks of a document, and whether they are complete.

    Each statement is a numbered comment with its duration, then the statement.
    """
    if isinstance(history, str):
        return [Part(title, note="Not read: the data did not load in time.")], False
    if isinstance(history, DbError):
        return [Part(title, note=f"Could not be read: {_error_text(history)}")], False
    if history is None:
        return [Part(title, note="Not connected to a database.")], False
    entries = list(history)
    if not entries:
        return [Part(title, note="No recent statements.")], True
    parts = [Part(title)]
    for index, entry in enumerate(entries, 1):
        duration = f"{entry.duration_ms:.1f} ms" if entry.duration_ms else "-"
        parts.append(Part(f"#{index}  {duration}", sql=entry.sql))
    return parts, True


# --- Process List --------------------------------------------------------------


def session_details(proc: ProcessRow, phrase: str = "") -> Pairs:
    """The fields of a Process List session (``phrase`` names the tool's own sessions)."""
    pairs: Pairs = [("Connection Id", str(proc.id))]
    if phrase:
        pairs.append(("Session", phrase))
    pairs += [
        ("User", meta_value(proc.user)),
        ("Host", meta_value(proc.host)),
        ("DB", meta_value(proc.db)),
        ("Command", meta_value(proc.command)),
        ("Time", format_time_field(proc.time)),
        ("State", meta_value(proc.state)),
        ("Program", meta_value(proc.program)),
    ]
    return pairs


def session_doc(proc: ProcessRow, phrase: str = "") -> CopyDoc:
    """Copy text of a Process List session: the details, then its query."""
    query = (proc.info or "").strip()
    part = Part(sql=query) if query else Part(note="No active query.")
    text = sql_document(f"Process List: session {proc.id}", session_details(proc, phrase), [part])
    return CopyDoc(text, "sql", f"Process List session {proc.id}")


# --- Transactions --------------------------------------------------------------


def transaction_details(trx: TransactionRow, phrase: str = "") -> Pairs:
    """The fields of an InnoDB transaction."""
    return [
        ("Trx ID", str(trx.trx_id)),
        ("Connection Id", _with_phrase(trx.conn_id, phrase)),
        ("User", meta_value(trx.user)),
        ("Host", meta_value(trx.host)),
        ("DB", meta_value(trx.db)),
        ("State", meta_value(trx.state)),
        ("Started", meta_value(trx.started)),
        ("Age", format_time_field(trx.age_seconds)),
        ("Rows locked", f"{trx.rows_locked} (InnoDB estimate)"),
    ]


def transaction_doc(trx: TransactionRow, phrase: str, history: History) -> CopyDoc:
    """Copy text of a transaction: details, the current statement, the statement history."""
    query = (trx.query or "").strip()
    current = (
        Part("Current statement", sql=query)
        if query
        else Part("Current statement", note="None (idle in transaction).")
    )
    hist, complete = history_parts("Statement history", history)
    text = sql_document(
        f"Transaction {trx.trx_id}", transaction_details(trx, phrase), [current, *hist]
    )
    return CopyDoc(text, "sql", f"Transaction {trx.trx_id}", complete)


# --- InnoDB Locks and Metadata Locks -------------------------------------------


def lock_wait_details(lw: LockWait) -> Pairs:
    """The top fields of an InnoDB lock wait."""
    table = f"{lw.locked_schema}.{lw.locked_table}".strip(".")
    return [
        ("Locked table", meta_value(table)),
        ("Lock type", meta_value(lw.locked_type)),
        ("Wait age", format_time_field(lw.wait_age_secs)),
    ]


def lock_wait_doc(
    lw: LockWait, waiting_phrase: str, blocking_phrase: str, history: History
) -> CopyDoc:
    """Copy text of a lock wait: both statements, then the blocker's statement history."""
    waiting = (lw.waiting_query or "").strip()
    blocking = (lw.blocking_query or "").strip()
    waiting_head = (
        f"Waiting: session {_with_phrase(lw.waiting_pid, waiting_phrase)} "
        f"(user {meta_value(lw.waiting_user)}, mode {explain_mode(lw.waiting_lock_mode)})"
    )
    blocking_head = (
        f"Blocking: session {_with_phrase(lw.blocking_pid, blocking_phrase)} "
        f"(user {meta_value(lw.blocking_user)}, mode {explain_mode(lw.blocking_lock_mode)})"
    )
    hist, complete = history_parts("Blocking session statement history", history)
    parts = [
        Part(waiting_head, sql=waiting or None, note=None if waiting else "None."),
        Part(
            blocking_head,
            sql=blocking or None,
            note=None if blocking else "None (blocking session is idle).",
        ),
        *hist,
    ]
    text = sql_document("Lock wait", lock_wait_details(lw), parts)
    table = f"{lw.locked_schema}.{lw.locked_table}".strip(".")
    return CopyDoc(text, "sql", f"Lock wait {table}".strip(), complete)


def metadata_lock_details(m: MetadataLockWait) -> Pairs:
    """The top fields of a metadata-lock wait."""
    obj = f"{m.object_schema}.{m.object_name}".strip(".")
    return [("Object", meta_value(obj)), ("Wait age", format_time_field(m.wait_age_secs))]


def metadata_lock_doc(
    m: MetadataLockWait, waiting_phrase: str, blocking_phrase: str, history: History
) -> CopyDoc:
    """Copy text of a metadata-lock wait: the waiting statement, the blocker's history."""
    waiting = (m.waiting_query or "").strip()
    waiting_head = (
        f"Waiting: session {_with_phrase(m.waiting_pid, waiting_phrase)} "
        f"({meta_value(m.waiting_account)}, lock {explain_mode(m.waiting_lock_type)})"
    )
    blocking_head = (
        f"Blocking: session {_with_phrase(m.blocking_pid, blocking_phrase)} "
        f"({meta_value(m.blocking_account)}, lock {explain_mode(m.blocking_lock_type)})"
    )
    hist, complete = history_parts("Blocking session statement history", history)
    parts = [
        Part(waiting_head, sql=waiting or None, note=None if waiting else "None."),
        Part(blocking_head),
        *hist,
    ]
    text = sql_document("Metadata lock wait", metadata_lock_details(m), parts)
    obj = f"{m.object_schema}.{m.object_name}".strip(".")
    return CopyDoc(text, "sql", f"Metadata lock wait {obj}".strip(), complete)


# --- Deadlock ------------------------------------------------------------------


def deadlock_details(dl: DeadlockInfo) -> Pairs:
    """The summary fields of the latest detected deadlock."""
    pairs: Pairs = [("Detected", meta_value(dl.timestamp))]
    if dl.transactions:
        pairs.append(("Transactions involved", str(dl.transactions)))
    if dl.rolled_back is not None:
        pairs.append(("Rolled back", f"transaction ({dl.rolled_back})"))
    if dl.total_since_startup is not None:
        pairs.append(("Deadlocks since startup", f"{dl.total_since_startup:,}"))
    return pairs


def deadlock_doc(dl: DeadlockInfo) -> CopyDoc:
    """Copy text of the deadlock: its text as comments, its statements as SQL."""
    parts: list[Part] = []
    for kind, chunk in split_deadlock_blocks(dl.text):
        chunk = chunk.strip()
        if not chunk:
            continue
        parts.append(Part(sql=chunk) if kind == "sql" else Part(note=chunk))
    text = sql_document("Latest Detected Deadlock", deadlock_details(dl), parts)
    return CopyDoc(text, "sql", "Latest detected deadlock")


# --- Users ---------------------------------------------------------------------


def user_details(acc: UserAccount) -> Pairs:
    """The summary fields of an account."""
    return [
        ("Group", meta_value(acc.group)),
        ("User", meta_value(acc.user)),
        ("Host", meta_value(acc.host)),
        ("Locked", "yes" if acc.locked else "no"),
        ("Password expired", "yes" if acc.password_expired else "no"),
        ("Password last changed", meta_value(acc.password_last_changed)),
        ("Auth plugin", meta_value(acc.plugin)),
    ]


def user_doc(acc: UserAccount, grants: Grants) -> CopyDoc:
    """Copy text of an account: the summary as comments, then each grant closed with ``;``."""
    complete = True
    if isinstance(grants, str):
        part = Part("Grants", note="Not read: the data did not load in time.")
        complete = False
    elif isinstance(grants, DbError):
        part = Part("Grants", note=f"Could not be read: {_error_text(grants)}")
        complete = False
    elif grants is None:
        part = Part("Grants", note="Unable to read grants for this account.")
        complete = False
    elif not list(grants):
        part = Part("Grants", note="No grants.")
    else:
        part = Part("Grants", sql="\n".join(terminate(g) for g in grants))
    text = sql_document(f"{acc.user}@{acc.host}", user_details(acc), [part])
    return CopyDoc(text, "sql", f"Account {acc.user}@{acc.host}", complete)


# --- Performance: statement digest ---------------------------------------------


def digest_details(digest: str, sample: StatementDigestSample | None) -> Pairs:
    """The fields of a statement digest (more when the sample was read)."""
    pairs: Pairs = [("Digest", meta_value(digest))]
    if sample is not None:
        pairs += [
            ("Schema", meta_value(sample.schema_name)),
            ("Executions", meta_value(sample.exec_count)),
            ("First seen", meta_value(sample.first_seen)),
            ("Last seen", meta_value(sample.last_seen)),
        ]
    return pairs


def digest_doc(digest: str, fallback_query: str, sample: StatementDigestSample | None) -> CopyDoc:
    """Copy text of a digest: the normalized statement and the sample statement."""
    normalized = (sample.digest_text if sample is not None else "") or fallback_query
    parts = [Part("Normalized statement", sql=normalized if normalized.strip() else None)]
    if sample is not None:
        if sample.sample_text.strip():
            parts.append(Part("Sample statement", sql=sample.sample_text))
        else:
            parts.append(Part("Sample statement", note="No sample captured."))
    text = sql_document("Statement digest", digest_details(digest, sample), parts)
    return CopyDoc(text, "sql", "Statement digest")


# --- Performance: breakdown detail views -----------------------------------------


def breakdown_doc(
    title: str, label: str, grid: GridData | DbError | None, fmt: str = "mysql"
) -> CopyDoc:
    """Copy text of one sub-tab of a breakdown detail view: its table, as shown.

    The table is drawn with the ``result_format`` setting (``fmt``), like the view.
    A table with a ``sql_drop_index`` column (Redundant Indexes) is a view about
    SQL: the table becomes comments and the statements follow, closed with ``;``.
    """
    heading = f"{title}: {label}"
    doc_label = f"{title}: {label}"
    if isinstance(grid, DbError):
        text = info_document(heading, f"Could not be read: {_error_text(grid)}")
        return CopyDoc(text, "info", doc_label, complete=False)
    if grid is None:
        return CopyDoc(info_document(heading, "Not loaded."), "info", doc_label, complete=False)
    if grid.empty:
        return CopyDoc(info_document(heading, "No data."), "info", doc_label)
    table = table_text(grid.columns, grid.rows, fmt)
    if "sql_drop_index" in grid.columns:
        index = grid.columns.index("sql_drop_index")
        drops = [row[index] for row in grid.rows if index < len(row) and row[index].strip()]
        parts = [Part("Table", note=table)]
        if drops:
            parts.append(Part("Statements", sql="\n".join(terminate(d) for d in drops)))
        return CopyDoc(sql_document(heading, [], parts), "sql", doc_label)
    return CopyDoc(info_document(heading, table), "info", doc_label)


# --- Variables and Status ------------------------------------------------------


def key_value_doc(name: str, value: str) -> CopyDoc:
    """A variable or status counter as ``name = value`` (nothing else)."""
    return CopyDoc(f"{name} = {value}", "info", name)
