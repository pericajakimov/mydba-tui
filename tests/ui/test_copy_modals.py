"""G and F in the Administration detail views (modals about SQL)."""

from __future__ import annotations

from contextlib import ExitStack
from typing import Any
from unittest.mock import patch

from mydba_tui.services.innodb_status import DeadlockInfo
from mydba_tui.services.performance import StatementDigestSample
from mydba_tui.ui import copy_docs
from mydba_tui.ui.screens import administration as adm
from mydba_tui.ui.widgets.file_prompt import FilePromptScreen
from tests.ui.test_admin_details import ACCOUNT, LOCK, MDL, TRX, run
from tests.ui.test_object_browser_background import Env


def _nothing(stack: ExitStack, env: Env) -> None:
    return None


def _history(stack: ExitStack, env: Env) -> None:
    def history(conn: Any, conn_id: int) -> list[Any]:
        conn.query("history")
        return [adm.StatementHistoryEntry("SELECT 1", 2.0)]

    stack.enter_context(patch.object(adm, "fetch_statement_history", history))


def test_transaction_modal_copies_after_the_history_arrives() -> None:
    async def scenario(env: Env, pilot: Any) -> None:
        modal = adm._TransactionDetailScreen(TRX)
        await env.app.push_screen(modal)
        await pilot.pause(0.05)
        await pilot.press("g")  # the history is still loading (0.25 s latency)
        await pilot.pause(0.05)
        assert env.app.clipboard == ""
        assert "Waiting for the data" in [n.message for n in env.app._notifications][-1]
        await pilot.pause(1.0)
        expected = copy_docs.transaction_doc(
            TRX, "", [adm.StatementHistoryEntry("SELECT 1", 2.0)]
        ).text
        assert env.app.clipboard == expected
        assert "-- #1  2.0 ms\nSELECT 1;" in env.app.clipboard
        assert env.app.screen is modal  # a copy does not close the modal

    env = run(scenario, _history)
    assert env.latent.main_thread_calls() == []


def test_lock_and_metadata_lock_modals_copy_their_statements() -> None:
    async def scenario(env: Env, pilot: Any) -> None:
        for modal, needle in (
            (adm._LockDetailScreen(LOCK), "-- Lock wait"),
            (adm._MetadataLockDetailScreen(MDL), "-- Metadata lock wait"),
        ):
            await env.app.push_screen(modal)
            await pilot.pause(0.8)
            await pilot.press("G")
            await pilot.pause(0.1)
            assert env.app.clipboard.startswith(needle)
            assert "-- Blocking session statement history" in env.app.clipboard
            env.app.pop_screen()
            await pilot.pause(0.1)

    run(scenario, _history)


def test_user_modal_copies_the_grants() -> None:
    def extra(stack: ExitStack, env: Env) -> None:
        def grants(conn: Any, user: str, host: str) -> list[str]:
            conn.query("grants")
            return ["GRANT SELECT ON *.* TO `app`@`%`"]

        stack.enter_context(patch("mydba_tui.services.users.fetch_user_grants", grants))

    async def scenario(env: Env, pilot: Any) -> None:
        await env.app.push_screen(adm._UserDetailScreen(ACCOUNT))
        await pilot.pause(0.8)
        await pilot.press("g")
        await pilot.pause(0.1)
        assert env.app.clipboard.endswith("-- Grants\nGRANT SELECT ON *.* TO `app`@`%`;")

    run(scenario, extra)


def test_statement_modal_copies_the_normalized_and_the_sample_statement() -> None:
    def extra(stack: ExitStack, env: Env) -> None:
        def sample(conn: Any, digest: str) -> StatementDigestSample:
            conn.query("sample")
            return StatementDigestSample("SELECT ?", "SELECT 42", "shop", "3", "a", "b")

        stack.enter_context(patch.object(adm, "fetch_statement_digest_sample", sample))

    async def scenario(env: Env, pilot: Any) -> None:
        await env.app.push_screen(adm._StatementDetailScreen("abc", "SELECT ... cut"))
        await pilot.pause(0.05)
        await pilot.press("g")
        await pilot.pause(1.0)
        assert "-- Sample statement\nSELECT 42;" in env.app.clipboard

    run(scenario, extra)


def test_session_and_deadlock_modals_copy_at_once() -> None:
    dl = DeadlockInfo(
        available=True,
        found=True,
        text="*** (1) TRANSACTION:\nUPDATE t SET a = 1\n",
        timestamp="2026-01-01 10:00:00",
    )

    async def scenario(env: Env, pilot: Any) -> None:
        proc = adm.ProcessRow(7, "app", "h", "shop", "Query", 1, "s", "p", "SELECT 1")
        await env.app.push_screen(adm._SessionDetailScreen(proc))
        await pilot.pause(0.1)
        await pilot.press("g")
        await pilot.pause(0.1)
        assert env.app.clipboard == copy_docs.session_doc(proc).text
        env.app.pop_screen()
        await pilot.pause(0.1)
        await env.app.push_screen(adm._DeadlockDetailScreen(dl))
        await pilot.pause(0.1)
        await pilot.press("g")
        await pilot.pause(0.1)
        assert env.app.clipboard == copy_docs.deadlock_doc(dl).text

    run(scenario, _nothing)


def test_f_in_a_modal_opens_the_file_prompt_with_a_sql_name() -> None:
    async def scenario(env: Env, pilot: Any) -> None:
        proc = adm.ProcessRow(7, "app", "h", "shop", "Query", 1, "s", "p", "SELECT 1")
        await env.app.push_screen(adm._SessionDetailScreen(proc))
        await pilot.pause(0.1)
        await pilot.press("f")
        await pilot.pause(0.2)
        screen = env.app.screen
        assert isinstance(screen, FilePromptScreen)
        value = screen.query_one("#file-path-input").value  # type: ignore[attr-defined]
        assert "mydba-process-list-session-7-" in value and value.endswith(".sql")

    run(scenario, _nothing)


def test_the_modal_shows_the_keys_it_answers_to() -> None:
    from mydba_tui.ui.widgets.copy_hint import copy_hint_text

    assert (
        copy_hint_text()
        == "[bold]G[/bold] Copy   [bold]F[/bold] Save copy   [bold]Esc[/bold] Close"
    )
