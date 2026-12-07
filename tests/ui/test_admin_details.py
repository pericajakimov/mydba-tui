"""Administration detail dialogs, kills, and open-in-Workspace read on workers (story 5)."""

import asyncio
import threading
from collections.abc import Awaitable, Callable
from contextlib import ExitStack
from typing import Any
from unittest.mock import patch

from textual.widgets import Static, TabbedContent

from mydba_tui.services.locks import LockWait
from mydba_tui.services.metadata_locks import MetadataLockWait
from mydba_tui.services.performance import GridData, StatementDigestSample
from mydba_tui.services.transactions import TransactionRow
from mydba_tui.services.users import UserAccount
from mydba_tui.ui.screens import administration as adm
from mydba_tui.ui.screens.workspace import WorkspaceScreen
from tests.ui.test_object_browser_background import Env


def run(
    scenario: Callable[[Env, Any], Awaitable[None]], extra: Callable[[ExitStack, Env], None]
) -> Env:
    env = Env(delay=0.25)

    async def go() -> None:
        with ExitStack() as stack:
            extra(stack, env)
            async with env.app.run_test(size=(160, 50)) as pilot:
                await pilot.pause(0.3)
                env.connect()
                await env.app.push_screen("administration")
                await pilot.pause(0.8)
                await scenario(env, pilot)
                env.app.disconnect()
                await pilot.pause(0.1)

    asyncio.run(go())
    return env


def _text(widget: Any) -> str:
    return " ".join(str(s.render()) for s in widget.query(Static).results(Static))


TRX = TransactionRow("t1", 7, "u", "h", "db", "RUNNING", "now", 3, 10, "SELECT 1")
LOCK = LockWait(5, "s", "t", "RECORD", 1, "u", "h", "S", "q", 2, "u2", "h2", "X", "q2")
MDL = MetadataLockWait(5, "s", "t", 1, "u@h", "SHARED", "q", 2, "u2@h2", "EXCLUSIVE")
ACCOUNT = UserAccount("Apps", "green", "app", "%", False, False, "2026-01-01", "caching_sha2")


def test_history_modals_open_at_once_and_fill_in_from_a_worker() -> None:
    seen: list[str] = []

    def extra(stack: ExitStack, env: Env) -> None:
        def history(conn: Any, conn_id: int) -> list[Any]:
            seen.append(threading.current_thread().name)
            conn.query("history")
            return [adm.StatementHistoryEntry("SELECT 1", 2.0)]

        stack.enter_context(patch.object(adm, "fetch_statement_history", history))

    async def scenario(env: Env, pilot: Any) -> None:
        for modal in (
            adm._TransactionDetailScreen(TRX),
            adm._LockDetailScreen(LOCK),
            adm._MetadataLockDetailScreen(MDL),
        ):
            await env.app.push_screen(modal)
            await pilot.pause(0.05)
            assert "Loading" in str(modal.query_one("#detail-history", Static).render())
            await pilot.pause(0.6)
            assert "Loading" not in str(modal.query_one("#detail-history", Static).render())
            env.app.pop_screen()
            await pilot.pause(0.1)

    env = run(scenario, extra)
    assert len(seen) == 3 and threading.main_thread().name not in seen
    assert env.latent.main_thread_calls() == []


def test_user_detail_loads_grants_in_the_background_and_reports_a_failure() -> None:
    failing = {"on": False}

    def extra(stack: ExitStack, env: Env) -> None:
        def grants(conn: Any, user: str, host: str) -> list[str]:
            conn.query("grants")
            if failing["on"]:
                raise ValueError("denied")
            return ["GRANT SELECT ON *.* TO `app`@`%`"]

        stack.enter_context(patch("mydba_tui.services.users.fetch_user_grants", grants))

    async def scenario(env: Env, pilot: Any) -> None:
        modal = adm._UserDetailScreen(ACCOUNT)
        await env.app.push_screen(modal)
        await pilot.pause(0.05)
        assert "Loading" in _text(modal.query_one("#detail-grants"))
        await pilot.pause(0.6)
        assert "GRANT" in _text(modal.query_one("#detail-grants"))
        env.app.pop_screen()
        failing["on"] = True
        modal = adm._UserDetailScreen(ACCOUNT)
        await env.app.push_screen(modal)
        await pilot.pause(0.7)
        text = _text(modal.query_one("#detail-grants"))
        assert "Loading" not in text and "GRANT" not in text

    env = run(scenario, extra)
    assert env.latent.main_thread_calls() == []


def test_statement_detail_shows_the_grids_text_then_the_sample() -> None:
    def extra(stack: ExitStack, env: Env) -> None:
        def sample(conn: Any, digest: str) -> StatementDigestSample:
            conn.query("sample")
            return StatementDigestSample("SELECT ?", "SELECT 42", "shop", 3, "a", "b")

        stack.enter_context(patch.object(adm, "fetch_statement_digest_sample", sample))

    async def scenario(env: Env, pilot: Any) -> None:
        modal = adm._StatementDetailScreen("abc", "SELECT fallback")
        await env.app.push_screen(modal)
        await pilot.pause(0.05)
        early = _text(modal)
        assert "Loading" in early and "fallback" in early
        await pilot.pause(0.6)
        late = _text(modal)
        assert "Loading" not in late and "42" in late and "shop" in late

    env = run(scenario, extra)
    assert env.latent.main_thread_calls() == []


def test_breakdown_modal_reads_each_sub_tab_when_it_is_shown() -> None:
    reads: list[str] = []

    def extra(stack: ExitStack, env: Env) -> None:
        def view(conn: Any, sql_file: str, source: str) -> GridData:
            reads.append(sql_file)
            conn.query("view")
            return GridData(["a"], [["1"]])

        stack.enter_context(patch.object(adm, "fetch_view", view))

    async def scenario(env: Env, pilot: Any) -> None:
        specs = [
            adm._BreakdownSpec("One", "one.sql", "x.one", keyed=False),
            adm._BreakdownSpec("Two", "two.sql", "x.two", keyed=False),
        ]
        modal = adm._BreakdownDetailScreen("Detail", ("k",), specs)
        await env.app.push_screen(modal)
        await pilot.pause(0.7)
        assert reads == ["one.sql"]  # only the shown sub-tab was read
        modal.query_one("#detail-tabs", TabbedContent).active = "detail-bd-1"
        await pilot.pause(0.7)
        assert reads == ["one.sql", "two.sql"]

    env = run(scenario, extra)
    assert env.latent.main_thread_calls() == []


def test_kill_runs_on_a_worker_then_refreshes_and_reports_a_failure() -> None:
    killed: list[tuple[int, bool, str]] = []
    failing = {"on": False}

    def extra(stack: ExitStack, env: Env) -> None:
        def kill(conn: Any, pid: int, *, query_only: bool, source: str = "") -> None:
            conn.query("kill")
            killed.append((pid, query_only, threading.current_thread().name))
            if failing["on"]:
                raise ValueError("unknown thread id")

        stack.enter_context(patch.object(adm, "kill_session", kill))

    async def scenario(env: Env, pilot: Any) -> None:
        view = env.app.screen.query_one(adm.ProcessListView)
        refreshed: list[int] = []
        with patch.object(adm.ProcessListView, "action_refresh", lambda self: refreshed.append(1)):
            view._run_kill(42, query_only=True)
            await pilot.pause(0.6)
            assert refreshed == [1]
            failing["on"] = True
            view._run_kill(43, query_only=False)
            await pilot.pause(0.6)
            assert refreshed == [1]  # a failed kill does not refresh

    env = run(scenario, extra)
    assert [(p, q) for p, q, _ in killed] == [(42, True), (43, False)]
    assert threading.main_thread().name not in {t for _, _, t in killed}
    assert env.latent.main_thread_calls() == []


def test_top_queries_open_in_workspace_reads_the_sample_on_a_worker() -> None:
    loaded: list[str] = []

    def extra(stack: ExitStack, env: Env) -> None:
        def sample(conn: Any, digest: str) -> StatementDigestSample:
            conn.query("sample")
            return StatementDigestSample("SELECT ?", "SELECT 42", "shop", 3, "a", "b")

        stack.enter_context(patch.object(adm, "fetch_statement_digest_sample", sample))
        stack.enter_context(
            patch.object(WorkspaceScreen, "load_query", lambda self, text: loaded.append(text))
        )

    async def scenario(env: Env, pilot: Any) -> None:
        view = env.app.screen.query_one(adm.TopQueriesView)
        with (
            patch.object(view, "_selected_item", return_value=object()),
            patch.object(view, "_row_dict", return_value={"digest": "d", "query": "SELECT ?"}),
        ):
            view.action_open_in_workspace()
            assert loaded == []  # the UI thread did not wait for the read
            await pilot.pause(0.7)
        assert loaded and "SELECT 42" in loaded[0]

    env = run(scenario, extra)
    assert env.latent.main_thread_calls() == []
