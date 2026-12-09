"""SQL Workspace keys (keymap-review): menus, full-screen views, old keys gone."""

from __future__ import annotations

import asyncio
import functools
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from textual.app import App
from textual.widgets import Static

from mydba_tui.ui.screens.workspace import WorkspaceScreen
from mydba_tui.ui.widgets.action_menu import ActionMenu
from mydba_tui.ui.widgets.sql_editor import SQLEditor


def sync(fn: Callable[..., Awaitable[None]]) -> Callable[..., None]:
    """Run an async test body (the project has no async pytest plugin)."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> None:
        asyncio.run(fn(*args, **kwargs))

    return wrapper


class Host(App[None]):
    pass


ACTIONS = (
    "execute",
    "explain",
    "explain_json",
    "explain_analyze",
    "export_results",
    "direct_export",
    "clear_results",
    "cycle_row_limit",
    "save_log",
    "reconnect",
    "format_sql",
    "save_file",
    "load_file",
    "cancel_statement",
)


async def _open(app: Host, pilot: Any) -> tuple[WorkspaceScreen, list[str]]:
    """Mount a Workspace whose actions record their name instead of running."""
    ws = WorkspaceScreen()
    calls: list[str] = []
    for name in ACTIONS:
        setattr(ws, f"action_{name}", functools.partial(calls.append, name))
    await app.push_screen(ws)
    await pilot.pause(0.3)
    return ws, calls


def _focus_id(app: Host) -> str:
    focused = app.screen.focused
    return (focused.id or "") if focused else ""


# --- the F-key row ---------------------------------------------------------------------


@sync
async def test_f3_f5_and_f9_run_their_actions_from_the_editor_and_the_results() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        _ws, calls = await _open(app, pilot)
        await pilot.press("f5", "f3", "f9")
        await pilot.press("f4")  # to the results
        await pilot.press("f5", "f3", "f9")
        await pilot.pause()
        assert calls == ["execute", "format_sql", "cancel_statement"] * 2


@sync
async def test_ctrl_s_and_ctrl_o_still_save_and_open() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        _ws, calls = await _open(app, pilot)
        await pilot.press("ctrl+s", "ctrl+o")
        await pilot.pause()
        assert calls == ["save_file", "load_file"]


@sync
async def test_the_old_keys_do_nothing() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        _ws, calls = await _open(app, pilot)
        await pilot.press(
            "ctrl+l",
            "ctrl+r",
            "ctrl+e",
            "ctrl+shift+e",
            "ctrl+shift+s",
            "ctrl+shift+f",
            "ctrl+shift+x",
            "shift+f7",
        )
        await pilot.pause()
        assert calls == []


# --- the F6 explain menu -------------------------------------------------------------------


@sync
@pytest.mark.parametrize(
    ("key", "action"), [("t", "explain"), ("J", "explain_json"), ("a", "explain_analyze")]
)
async def test_f6_menu_letters_run_the_explains(key: str, action: str) -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        _ws, calls = await _open(app, pilot)
        await pilot.press("f6")
        await pilot.pause()
        assert isinstance(app.screen, ActionMenu)
        await pilot.press(key)
        await pilot.pause(0.2)
        assert calls == [action]
        assert isinstance(app.screen, WorkspaceScreen)


@sync
async def test_f6_menu_enter_takes_tree_and_escape_closes() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        _ws, calls = await _open(app, pilot)
        await pilot.press("f6", "enter")
        await pilot.pause(0.2)
        assert calls == ["explain"]
        await pilot.press("f6", "escape")
        await pilot.pause(0.2)
        assert calls == ["explain"]
        assert isinstance(app.screen, WorkspaceScreen)


@sync
async def test_f6_menu_opens_from_the_results_too() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        _ws, calls = await _open(app, pilot)
        await pilot.press("f4", "f6")
        await pilot.pause()
        assert isinstance(app.screen, ActionMenu)
        await pilot.press("j")
        await pilot.pause(0.2)
        assert calls == ["explain_json"]


# --- the F2 menu -----------------------------------------------------------------------------


@sync
@pytest.mark.parametrize(
    ("key", "action"),
    [
        ("e", "export_results"),
        ("D", "direct_export"),
        ("l", "clear_results"),
        ("r", "cycle_row_limit"),
        ("g", "save_log"),
        ("x", "reconnect"),
    ],
)
async def test_f2_menu_letters_run_the_actions(key: str, action: str) -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        _ws, calls = await _open(app, pilot)
        await pilot.press("f2")
        await pilot.pause()
        assert isinstance(app.screen, ActionMenu)
        await pilot.press(key)
        await pilot.pause(0.2)
        assert calls == [action]
        assert isinstance(app.screen, WorkspaceScreen)


@sync
@pytest.mark.parametrize(
    ("key", "module"),
    [("b", "browser"), ("A", "administration"), ("m", "monitoring"), ("c", "connections")],
)
async def test_f2_menu_go_to_group_uses_the_module_letters(
    monkeypatch: pytest.MonkeyPatch, key: str, module: str
) -> None:
    hops: list[str] = []
    monkeypatch.setattr(
        "mydba_tui.ui.screens.workspace.go_to_module", lambda _app, name: hops.append(name)
    )
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        await _open(app, pilot)
        await pilot.press("f2", key)
        await pilot.pause(0.3)
        assert hops == [module]


@sync
async def test_f2_menu_shows_the_current_row_limit() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws, _calls = await _open(app, pilot)
        await pilot.press("f2")
        await pilot.pause()
        lines = [str(o.prompt) for o in app.screen.query_one("OptionList").options]
        assert any("Row limit:" in line for line in lines)
        assert not any("Settings" in line for line in lines)  # not there until it exists
        assert ws._row_limit_idx == 2


@sync
async def test_f2_menu_opens_while_a_statement_runs_without_the_left_notice() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws, _calls = await _open(app, pilot)
        assert ws._begin_run()
        await pilot.press("f2")
        await pilot.pause(0.3)
        assert isinstance(app.screen, ActionMenu)
        assert len(app._notifications) == 0  # opening the menu is not leaving
        await pilot.press("escape")
        await pilot.pause(0.2)
        ws._finish_run()


# --- full-screen views ---------------------------------------------------------------------------


def _visible(ws: WorkspaceScreen) -> tuple[bool, bool]:
    editor = ws.query_one("#sql-editor", SQLEditor)
    results = ws.query_one("#results-panel")
    return editor.display, results.display


@sync
async def test_f7_toggles_the_editor_full_screen_and_back() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws, _calls = await _open(app, pilot)
        assert _visible(ws) == (True, True)
        await pilot.press("f7")
        await pilot.pause()
        assert _visible(ws) == (True, False)
        assert _focus_id(app) == "sql-editor-inner"
        assert ws.query_one("#view-hint").display
        await pilot.press("f7")
        await pilot.pause()
        assert _visible(ws) == (True, True)
        assert not ws.query_one("#view-hint").display
        assert _focus_id(app) == "sql-editor-inner"


@sync
async def test_f8_toggles_the_results_full_screen_and_back() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws, _calls = await _open(app, pilot)
        await pilot.press("f8")
        await pilot.pause()
        assert _visible(ws) == (False, True)
        assert _focus_id(app) == "results-panel"
        assert ws.query_one("#view-hint").display
        await pilot.press("f8")
        await pilot.pause()
        assert _visible(ws) == (True, True)
        assert _focus_id(app) == "results-panel"


@sync
async def test_f7_and_f8_go_straight_from_one_full_screen_to_the_other() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws, _calls = await _open(app, pilot)
        await pilot.press("f7", "f8")
        await pilot.pause()
        assert _visible(ws) == (False, True)
        await pilot.press("f7")
        await pilot.pause()
        assert _visible(ws) == (True, False)


@sync
async def test_f4_switches_focus_in_the_split_and_restores_the_split_in_full_screen() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws, _calls = await _open(app, pilot)
        assert _focus_id(app) == "sql-editor-inner"
        await pilot.press("f4")
        assert _focus_id(app) == "results-panel"
        await pilot.press("f4")
        assert _focus_id(app) == "sql-editor-inner"
        # Editor full screen: F4 restores the split and focuses the results.
        await pilot.press("f7", "f4")
        await pilot.pause()
        assert _visible(ws) == (True, True)
        assert _focus_id(app) == "results-panel"
        # Results full screen: F4 restores the split and focuses the editor.
        await pilot.press("f8", "f4")
        await pilot.pause()
        assert _visible(ws) == (True, True)
        assert _focus_id(app) == "sql-editor-inner"


@sync
async def test_a_layout_change_keeps_the_editor_text_the_undo_history_and_the_results() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws, _calls = await _open(app, pilot)
        editor = ws.query_one("#sql-editor", SQLEditor).editor
        await pilot.press(*"select 1")
        await pilot.pause()
        panel = ws.query_one("#results-panel")
        await panel.mount(Static("a result", classes="result-block"))
        before = len(panel.children)
        await pilot.press("f7", "f8", "f7", "f8", "f8")
        await pilot.pause()
        assert editor.text == "select 1"
        assert len(panel.children) == before
        await pilot.press("f7")  # focus is in the editor again
        await pilot.press("ctrl+z")
        await pilot.pause()
        assert editor.text != "select 1"  # the undo history survived the layout changes


@sync
async def test_finish_with_hidden_results_shows_a_sticky_message_and_keeps_the_layout() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws, _calls = await _open(app, pilot)
        await pilot.press("f7")
        await pilot.pause()
        assert ws._begin_run()
        ws._finish_run()
        await pilot.pause(0.2)
        done = [n for n in app._notifications if "finished" in n.message]
        assert len(done) == 1
        assert "F8" in done[0].message and "Ctrl+N" in done[0].message
        assert done[0].timeout >= 24 * 3600
        assert _visible(ws) == (True, False)  # the layout did not change by itself


@sync
async def test_finish_in_the_split_or_with_the_editor_hidden_shows_nothing() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws, _calls = await _open(app, pilot)
        for keys in ((), ("f8",)):
            if keys:
                await pilot.press(*keys)
                await pilot.pause()
            assert ws._begin_run()
            ws._finish_run()
            await pilot.pause(0.2)
            assert len(app._notifications) == 0, keys


@sync
async def test_failed_run_message_points_to_f8_when_the_results_are_hidden() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws, _calls = await _open(app, pilot)
        await pilot.press("f7")
        assert ws._begin_run()
        ws._batch_failed = 1
        ws._finish_run()
        await pilot.pause(0.2)
        failed = [n for n in app._notifications if "failed" in n.message]
        assert len(failed) == 1 and "F8" in failed[0].message


@sync
async def test_start_message_names_the_new_keys() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws, _calls = await _open(app, pilot)
        text = " ".join(str(s.render()) for s in ws.query("#results-panel Static"))
        assert "F5" in text and "F6" in text and "F1" in text
        assert "F7 for EXPLAIN" not in text
