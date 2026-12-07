"""A statement sent on the UI thread is reported (ui-thread-free, story 1)."""

import threading
from collections.abc import Callable

from mydba_tui.logging import log_sql
from mydba_tui.logging.nav import reset_nav


def test_main_thread_statement_is_a_warning_with_source_and_screen(
    applog: Callable[[], str], ui_thread_queries: list[str]
) -> None:
    reset_nav()
    log_sql("SELECT secret FROM payroll", 0.321, "browser.tables")
    text = applog()
    assert "[WARNING]" in text
    assert "Query on UI thread: source=browser.tables ms=321 screen=-" in text
    assert "payroll" not in text and "SELECT" not in text  # never SQL in app.log
    assert ui_thread_queries == ["browser.tables"]


def test_worker_thread_statement_is_not_reported(
    applog: Callable[[], str], ui_thread_queries: list[str]
) -> None:
    thread = threading.Thread(target=lambda: log_sql("SELECT 1", 0.01, "browser.tables"))
    thread.start()
    thread.join()
    assert "Query on UI thread" not in applog()
    assert ui_thread_queries == []


def test_stack_is_written_at_debug(applog: Callable[[], str]) -> None:
    log_sql("SELECT 1", 0.0, "x.y")
    text = applog()
    assert "Stack of the UI-thread query" in text
    assert "test_stack_is_written_at_debug" in text


def test_the_hook_is_removed_after_the_fixture(ui_thread_queries: list[str]) -> None:
    from mydba_tui.logging import sql_log

    assert len(sql_log.ui_thread_query_hook) == 1
