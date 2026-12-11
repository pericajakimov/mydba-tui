"""Copy text of the Administration SQL-focused views (golden text)."""

from __future__ import annotations

from mydba_tui.renderers.copy_text import CopyDoc
from mydba_tui.services.errors import DbError, ErrorCategory
from mydba_tui.services.innodb_status import DeadlockInfo
from mydba_tui.services.locks import LockWait
from mydba_tui.services.metadata_locks import MetadataLockWait
from mydba_tui.services.performance import StatementDigestSample
from mydba_tui.services.processlist import ProcessRow
from mydba_tui.services.transactions import StatementHistoryEntry, TransactionRow
from mydba_tui.services.users import UserAccount
from mydba_tui.ui import copy_docs as cd

PROC = ProcessRow(4217, "app", "10.0.0.1", "shop", "Query", 12, "Sending data", "api", "SELECT 1")
TRX = TransactionRow(
    "421", 100, "app", "10.0.0.1", "shop", "RUNNING", "2026-01-01", 30, 5, "UPDATE t"
)
LOCK = LockWait(
    8,
    "shop",
    "orders",
    "RECORD",
    101,
    "app",
    "h",
    "X",
    "UPDATE o SET a=1",
    202,
    "rep",
    "h2",
    "S",
    "",
)
MDL = MetadataLockWait(
    20,
    "shop",
    "orders",
    101,
    "app@h",
    "EXCLUSIVE",
    "ALTER TABLE o ADD x INT",
    202,
    "rep@h2",
    "SHARED_READ",
)
ACCOUNT = UserAccount(
    "Apps", "green", "app", "%", False, True, "2026-01-01", "caching_sha2_password"
)


def _statements(doc: CopyDoc) -> list[str]:
    """Everything that is not a comment line or blank (what would run)."""
    return [ln for ln in doc.text.split("\n") if ln.strip() and not ln.startswith("--")]


def test_process_list_session() -> None:
    doc = cd.session_doc(PROC)
    assert doc.kind == "sql" and doc.label == "Process List session 4217" and doc.complete
    assert doc.text == (
        "-- Process List: session 4217\n"
        "-- Connection Id: 4217\n"
        "-- User: app\n"
        "-- Host: 10.0.0.1\n"
        "-- DB: shop\n"
        "-- Command: Query\n"
        "-- Time: 12 (12s)\n"
        "-- State: Sending data\n"
        "-- Program: api\n"
        "\n"
        "SELECT 1;"
    )


def test_process_list_session_of_the_tool_names_itself_and_idle_has_no_query() -> None:
    idle = ProcessRow(5, "app", "h", "", "Sleep", 3, "", "", "")
    doc = cd.session_doc(idle, "your SQL Workspace session")
    assert "-- Session: your SQL Workspace session" in doc.text
    assert "-- DB: None" in doc.text
    assert doc.text.endswith("-- No active query.")
    assert _statements(doc) == []


def test_a_query_with_a_trailing_comment_stays_runnable() -> None:
    proc = ProcessRow(1, "a", "h", "d", "Query", 1, "s", "p", "SELECT 1 -- why")
    assert cd.session_doc(proc).text.endswith("SELECT 1 -- why\n;")


def test_transaction_with_history() -> None:
    history = [StatementHistoryEntry("SELECT 1", 0.4), StatementHistoryEntry("UPDATE t SET a=1", 0)]
    doc = cd.transaction_doc(TRX, "", history)
    assert doc.complete
    assert doc.text.split("\n\n")[1:] == [
        "-- Current statement\nUPDATE t;",
        "-- Statement history",
        "-- #1  0.4 ms\nSELECT 1;",
        "-- #2  -\nUPDATE t SET a=1;",
    ]
    assert "-- Rows locked: 5 (InnoDB estimate)" in doc.text


def test_transaction_idle_in_transaction() -> None:
    trx = TransactionRow("1", 9, "u", "h", "d", "RUNNING", "now", 1, 0, "")
    doc = cd.transaction_doc(trx, "mydba UI session", [])
    assert "-- Connection Id: 9 (mydba UI session)" in doc.text
    assert "-- None (idle in transaction)." in doc.text
    assert "-- No recent statements." in doc.text


def test_history_that_did_not_load_makes_the_copy_incomplete() -> None:
    err = DbError(ErrorCategory.OTHER, 1064, "42000", "boom", "", "test", "Error")
    for history in (err, None, cd.NOT_READ):
        doc = cd.transaction_doc(TRX, "", history)
        assert not doc.complete
        assert "-- Statement history" in doc.text


def test_lock_wait_has_both_statements_and_the_blockers_history() -> None:
    doc = cd.lock_wait_doc(LOCK, "", "", [StatementHistoryEntry("SELECT 2", 1.5)])
    blocks = doc.text.split("\n\n")
    assert blocks[0].startswith("-- Lock wait\n-- Locked table: shop.orders")
    assert blocks[1] == "-- Waiting: session 101 (user app, mode X (Exclusive))\nUPDATE o SET a=1;"
    assert blocks[2].startswith("-- Blocking: session 202 (user rep, mode S")
    assert blocks[2].endswith("-- None (blocking session is idle).")
    assert blocks[-1] == "-- #1  1.5 ms\nSELECT 2;"
    assert doc.label == "Lock wait shop.orders"


def test_metadata_lock_wait() -> None:
    doc = cd.metadata_lock_doc(MDL, "", "", [])
    assert "-- Waiting: session 101 (app@h, lock EXCLUSIVE" in doc.text
    assert "ALTER TABLE o ADD x INT;" in doc.text
    assert "-- Blocking: session 202 (rep@h2, lock SHARED_READ" in doc.text
    assert "-- No recent statements." in doc.text
    assert doc.label == "Metadata lock wait shop.orders"


def test_deadlock_text_is_comments_and_statements_are_sql() -> None:
    dl = DeadlockInfo(
        available=True,
        found=True,
        text="*** (1) TRANSACTION:\nTRANSACTION 1, ACTIVE 2 sec\nUPDATE t SET a = 1\n"
        "*** WE ROLL BACK TRANSACTION (1)\n",
        timestamp="2026-01-01 10:00:00",
        transactions=2,
        rolled_back=1,
        total_since_startup=1234,
    )
    doc = cd.deadlock_doc(dl)
    assert doc.text.startswith("-- Latest Detected Deadlock\n-- Detected: 2026-01-01 10:00:00")
    assert "-- Deadlocks since startup: 1,234" in doc.text
    assert all(
        ln.startswith("--") or ln.rstrip().endswith(";") or not ln.strip()
        for ln in doc.text.split("\n")
    )


def test_user_grants_are_closed_and_the_summary_is_comments() -> None:
    doc = cd.user_doc(
        ACCOUNT, ["GRANT USAGE ON *.* TO `app`@`%`", "GRANT SELECT ON `shop`.* TO `app`@`%`;"]
    )
    assert doc.text == (
        "-- app@%\n"
        "-- Group: Apps\n-- User: app\n-- Host: %\n-- Locked: no\n"
        "-- Password expired: yes\n-- Password last changed: 2026-01-01\n"
        "-- Auth plugin: caching_sha2_password\n\n"
        "-- Grants\n"
        "GRANT USAGE ON *.* TO `app`@`%`;\n"
        "GRANT SELECT ON `shop`.* TO `app`@`%`;"
    )


def test_user_without_grants_or_with_a_failed_read() -> None:
    assert "-- No grants." in cd.user_doc(ACCOUNT, []).text
    failed = cd.user_doc(ACCOUNT, None)
    assert not failed.complete and "-- Unable to read grants" in failed.text
    assert not cd.user_doc(ACCOUNT, cd.NOT_READ).complete


def test_statement_digest_with_and_without_the_sample() -> None:
    sample = StatementDigestSample("SELECT ?", "SELECT 42", "shop", "3", "a", "b")
    doc = cd.digest_doc("abc123", "SELECT ... (cut)", sample)
    assert doc.text.split("\n\n")[1:] == [
        "-- Normalized statement\nSELECT ?;",
        "-- Sample statement\nSELECT 42;",
    ]
    assert "-- Schema: shop" in doc.text and "-- Executions: 3" in doc.text
    bare = cd.digest_doc("abc123", "SELECT 1", None)
    assert "-- Normalized statement\nSELECT 1;" in bare.text
    assert "Sample" not in bare.text


def test_every_sql_document_runs_after_its_comments_are_removed() -> None:
    docs = [
        cd.session_doc(PROC),
        cd.transaction_doc(TRX, "", [StatementHistoryEntry("SELECT 1", 1)]),
        cd.lock_wait_doc(LOCK, "", "", None),
        cd.metadata_lock_doc(MDL, "", "", []),
        cd.user_doc(ACCOUNT, ["GRANT USAGE ON *.* TO `a`@`%`"]),
        cd.digest_doc("d", "SELECT 1", None),
    ]
    for doc in docs:
        assert all(s.rstrip().endswith(";") for s in _statements(doc)), doc.label
