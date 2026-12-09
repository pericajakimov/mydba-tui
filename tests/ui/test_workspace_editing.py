"""SQL editor editing keys and undo (keymap-review)."""

from __future__ import annotations

import asyncio
import functools
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from textual.app import App, ComposeResult

from mydba_tui.ui.screens.workspace import WorkspaceScreen
from mydba_tui.ui.widgets.sql_editor import SQLEditor
from mydba_tui.ui.widgets.sql_text_area import SqlTextArea


def sync(fn: Callable[..., Awaitable[None]]) -> Callable[..., None]:
    """Run an async test body (the project has no async pytest plugin)."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> None:
        asyncio.run(fn(*args, **kwargs))

    return wrapper


class Host(App[None]):
    pass


async def _open(app: Host, pilot: Any) -> tuple[WorkspaceScreen, Any]:
    ws = WorkspaceScreen()
    await app.push_screen(ws)
    await pilot.pause(0.3)
    return ws, ws.query_one("#sql-editor", SQLEditor).editor


@sync
async def test_ctrl_a_selects_all_and_home_still_goes_to_line_start() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        _ws, editor = await _open(app, pilot)
        await pilot.press(*"select 1")
        await pilot.press("enter", *"from t")
        await pilot.press("ctrl+a")
        await pilot.pause()
        assert editor.selected_text == "select 1\nfrom t"
        await pilot.press("home")
        await pilot.pause()
        assert editor.cursor_location == (1, 0)
        assert editor.selected_text == ""


@sync
async def test_cut_copy_paste_undo_redo_keys_work_in_the_editor() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        _ws, editor = await _open(app, pilot)
        await pilot.press(*"select 1")
        await pilot.press("ctrl+a", "ctrl+x")
        await pilot.pause()
        assert editor.text == ""
        await pilot.press("ctrl+v")
        await pilot.pause()
        assert editor.text == "select 1"  # pasted from the app's own clipboard
        await pilot.press("ctrl+z")
        await pilot.pause()
        assert editor.text == ""
        await pilot.press("ctrl+y")
        await pilot.pause()
        assert editor.text == "select 1"


@sync
async def test_f6_and_f7_do_not_select_in_a_plain_sql_area() -> None:
    """Textual's select-line / select-all keys are off, so F-keys stay free for screens."""

    class AreaApp(App[None]):
        def compose(self) -> ComposeResult:
            yield SqlTextArea("one\ntwo", id="area")

    app = AreaApp()
    async with app.run_test(size=(80, 20)) as pilot:
        area = app.query_one("#area", SqlTextArea)
        area.focus()
        await pilot.press("f6")
        assert area.selected_text == ""
        await pilot.press("f7")
        assert area.selected_text == ""
        await pilot.press("ctrl+a")
        assert area.selected_text == "one\ntwo"


@sync
async def test_tab_inserts_indentation_in_the_editor() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        _ws, editor = await _open(app, pilot)
        await pilot.press("tab", *"x")
        await pilot.pause()
        assert editor.text.endswith("x") and editor.text.startswith(" ")
        assert app.screen.focused is editor


@sync
async def test_format_is_one_undo_step_and_undo_restores_the_text() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws, editor = await _open(app, pilot)
        original = "select a,b from t where a=1"
        await pilot.press(*original)
        await pilot.pause()
        assert editor.text == original
        await pilot.press("f3")
        await pilot.pause(0.3)
        formatted = editor.text
        assert formatted != original and "SELECT" in formatted
        await pilot.press("ctrl+z")
        await pilot.pause()
        assert editor.text == original  # one step, not two
        await pilot.press("ctrl+y")
        await pilot.pause()
        assert editor.text == formatted
        assert ws is not None


@sync
async def test_loading_a_file_is_one_undo_step(tmp_path: Path) -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws, editor = await _open(app, pilot)
        await pilot.press(*"select 1")
        await pilot.pause()
        path = tmp_path / "q.sql"
        path.write_text("SELECT 2;\nSELECT 3;\n", encoding="utf-8")
        ws._do_load(str(path))
        await pilot.pause()
        assert editor.text == "SELECT 2;\nSELECT 3;\n"
        await pilot.press("ctrl+z")
        await pilot.pause()
        assert editor.text == "select 1"


@sync
async def test_a_query_sent_from_another_screen_keeps_the_undo_history() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws, editor = await _open(app, pilot)
        await pilot.press(*"select 1")
        await pilot.pause()
        ws.load_query("-- from Administration\nSELECT 9")
        await pilot.pause()
        assert editor.text.startswith("select 1")
        assert editor.text.endswith("SELECT 9")
        await pilot.press("ctrl+z")
        await pilot.pause()
        assert editor.text == "select 1"  # the history was not wiped, one step back


@sync
async def test_a_query_sent_to_an_empty_editor_replaces_it_and_is_undoable() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws, editor = await _open(app, pilot)
        ws.load_query("SELECT 5")
        await pilot.pause()
        assert editor.text == "SELECT 5"
        assert editor.cursor_location == (0, len("SELECT 5"))
        await pilot.press("ctrl+z")
        await pilot.pause()
        assert editor.text == ""
