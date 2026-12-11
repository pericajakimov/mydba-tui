"""Copy in the SQL Workspace: G and F on the results, the F2 menu for both parts."""

from __future__ import annotations

import asyncio
import functools
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any

from textual.app import App
from textual.widgets import OptionList

from mydba_tui.ui.screens.workspace import WorkspaceScreen
from mydba_tui.ui.widgets.action_menu import ActionMenu
from mydba_tui.ui.widgets.sql_editor import SQLEditor


def sync(fn: Callable[..., Awaitable[None]]) -> Callable[..., None]:
    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> None:
        asyncio.run(fn(*args, **kwargs))

    return wrapper


class Host(App[None]):
    def __init__(self, result_format: str = "mysql") -> None:
        super().__init__()
        self.settings = SimpleNamespace(clipboard="off", result_format=result_format)


async def _open(app: Host, pilot: Any) -> WorkspaceScreen:
    ws = WorkspaceScreen()
    await app.push_screen(ws)
    await pilot.pause(0.3)
    return ws


def _editor(ws: WorkspaceScreen) -> Any:
    return ws.query_one("#sql-editor", SQLEditor).editor


async def _results(ws: WorkspaceScreen, pilot: Any) -> None:
    ws._append_result_set("SELECT id, name FROM t", ["id", "name"], [(1, "a"), (22, "b")], 0.01)
    await pilot.pause(0.2)


def _messages(app: App[None]) -> list[str]:
    return [n.message for n in app._notifications]


@sync
async def test_g_on_the_results_copies_statement_table_and_summary() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws = await _open(app, pilot)
        await _results(ws, pilot)
        await pilot.press("f4")  # focus the results
        await pilot.press("g")
        await pilot.pause(0.1)
        text = app.clipboard
        assert "SELECT id, name FROM t;" in text
        assert "| id | name |" in text and "| 22 | b    |" in text
        assert "2 rows" in text
        assert "F5 runs SQL" not in text  # the placeholder is not copied
        assert _messages(app)[-1].startswith("Copied Workspace results")


@sync
async def test_the_table_is_copied_in_the_result_format_setting() -> None:
    app = Host("simple")
    async with app.run_test(size=(120, 40)) as pilot:
        ws = await _open(app, pilot)
        await _results(ws, pilot)
        await pilot.press("f4", "g")
        await pilot.pause(0.1)
        assert "| id |" not in app.clipboard
        assert "id  name" in app.clipboard


@sync
async def test_g_in_the_editor_types_a_letter_and_copies_nothing() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws = await _open(app, pilot)
        _editor(ws).focus()
        await pilot.press("g", "f")
        await pilot.pause(0.1)
        assert _editor(ws).text == "gf"
        assert app.clipboard == ""


@sync
async def test_g_with_no_results_says_so() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws = await _open(app, pilot)
        await _results(ws, pilot)
        ws.action_clear_results()
        await pilot.pause(0.1)
        await pilot.press("f4", "g")
        await pilot.pause(0.1)
        assert _messages(app) == ["No results to copy."]


async def _menu_items(app: Host) -> list[str]:
    menu = app.screen
    assert isinstance(menu, ActionMenu)
    options = menu.query_one(OptionList)
    return [str(options.get_option_at_index(i).prompt) for i in range(options.option_count)]


@sync
async def test_the_menu_copies_the_sql_when_the_editor_had_focus() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws = await _open(app, pilot)
        await _results(ws, pilot)
        _editor(ws).text = "SELECT 1;\nSELECT 2"
        _editor(ws).focus()
        await pilot.press("f2")
        await pilot.pause(0.1)
        items = await _menu_items(app)
        assert any("Copy SQL" in i for i in items) and any("Save SQL to a file" in i for i in items)
        await pilot.press("y")
        await pilot.pause(0.2)
        assert app.clipboard == "SELECT 1;\nSELECT 2"  # exactly as typed, no ; added
        assert _messages(app)[-1].startswith("Copied SQL Editor contents (")


@sync
async def test_the_menu_copies_the_selection_when_there_is_one() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws = await _open(app, pilot)
        editor = _editor(ws)
        editor.text = "SELECT 1; SELECT 2"
        editor.focus()
        editor.select_all()
        editor.selection = type(editor.selection)((0, 0), (0, 8))
        await pilot.press("f2")
        await pilot.pause(0.1)
        await pilot.press("y")
        await pilot.pause(0.2)
        assert app.clipboard == "SELECT 1"
        assert _messages(app)[-1].startswith("Copied SQL Editor selection (")


@sync
async def test_the_menu_copies_the_results_when_the_results_had_focus() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws = await _open(app, pilot)
        await _results(ws, pilot)
        await pilot.press("f4")
        await pilot.press("f2")
        await pilot.pause(0.1)
        assert any("Copy results" in i for i in await _menu_items(app))
        await pilot.press("y")
        await pilot.pause(0.2)
        assert "| 22 | b    |" in app.clipboard


@sync
async def test_the_menu_save_opens_the_file_prompt() -> None:
    from mydba_tui.ui.widgets.file_prompt import FilePromptScreen

    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws = await _open(app, pilot)
        _editor(ws).text = "SELECT 1"
        _editor(ws).focus()
        await pilot.press("f2")
        await pilot.pause(0.1)
        await pilot.press("f")
        await pilot.pause(0.3)
        screen = app.screen
        assert isinstance(screen, FilePromptScreen)
        value = screen.query_one("#file-path-input").value  # type: ignore[attr-defined]
        assert "mydba-sql-editor-contents-" in value and value.endswith(".sql")


@sync
async def test_ctrl_c_in_the_editor_still_copies_the_selection() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws = await _open(app, pilot)
        editor = _editor(ws)
        editor.text = "SELECT 7"
        editor.focus()
        await pilot.press("ctrl+a", "ctrl+c")
        await pilot.pause(0.1)
        assert app.clipboard == "SELECT 7"


@sync
async def test_results_are_copied_with_the_blank_lines_they_have_on_screen() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws = await _open(app, pilot)
        await _results(ws, pilot)
        ws._append_result_set("SELECT 2", ["n"], [(2,)], 0.02)
        await pilot.pause(0.2)
        await pilot.press("f4", "g")
        await pilot.pause(0.1)
        lines = app.clipboard.split("\n")
        # inside a result: one blank line between the statement, the table and the summary
        first = lines.index("SELECT id, name FROM t;")
        assert lines[first + 1] == "" and lines[first + 2].startswith("+")
        # between two results: two blank lines, as drawn
        summary = next(i for i, ln in enumerate(lines) if ln.startswith("2 rows"))
        assert lines[summary + 1 : summary + 3] == ["", ""]
        assert lines[summary + 3].startswith("── ")


@sync
async def test_the_statement_in_a_result_block_is_highlighted() -> None:
    from textual.widgets import Static

    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws = await _open(app, pilot)
        await _results(ws, pilot)
        header = ws.query(".result-block").first(Static)
        spans = header.content.spans  # type: ignore[union-attr]
        assert any("keyword" in str(span.style) or span.style for span in spans)
        assert header.content.plain.splitlines()[1] == "SELECT id, name FROM t;"  # type: ignore[union-attr]
        keyword_styles = {str(span.style) for span in spans}
        assert len(keyword_styles) > 1  # not one flat gray


# --- Ctrl+G, Ctrl+F and Ctrl+S in the Workspace ----------------------------------------


@sync
async def test_ctrl_g_copies_the_sql_in_the_editor_and_g_copies_the_results_on_the_results() -> (
    None
):
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws = await _open(app, pilot)
        await _results(ws, pilot)
        _editor(ws).text = "SELECT 1"
        _editor(ws).focus()
        await pilot.press("ctrl+g")
        await pilot.pause(0.1)
        assert app.clipboard == "SELECT 1"
        assert _editor(ws).text == "SELECT 1"  # nothing was typed
        app.copy_to_clipboard("")
        await pilot.press("f4", "ctrl+g")  # Ctrl+G is the editor's key only
        await pilot.pause(0.1)
        assert app.clipboard == ""
        await pilot.press("g")
        await pilot.pause(0.1)
        assert "| 22 | b    |" in app.clipboard


@sync
async def test_f_saves_the_results_only_while_they_have_focus_and_ctrl_s_saves_the_sql() -> None:
    from mydba_tui.ui.widgets.file_prompt import FilePromptScreen

    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws = await _open(app, pilot)
        await _results(ws, pilot)
        _editor(ws).text = "SELECT 1"
        _editor(ws).focus()
        await pilot.press("ctrl+f")  # not a key of ours: left free for a future search
        await pilot.press("f")  # in the editor it types a letter
        await pilot.pause(0.3)
        assert not isinstance(app.screen, FilePromptScreen)
        assert _editor(ws).text == "fSELECT 1"  # typed at the cursor; Ctrl+F did nothing
        await pilot.press("ctrl+s")
        await pilot.pause(0.3)
        assert isinstance(app.screen, FilePromptScreen)  # the SQL file dialog
        await pilot.press("escape")
        await pilot.pause(0.2)
        await pilot.press("f4", "f")  # results focused
        await pilot.pause(0.3)
        screen = app.screen
        assert isinstance(screen, FilePromptScreen)
        value = screen.query_one("#file-path-input").value  # type: ignore[attr-defined]
        assert "mydba-workspace-results-" in value and value.endswith(".txt")


@sync
async def test_the_full_screen_results_hint_names_the_save_keys() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws = await _open(app, pilot)
        await pilot.press("f8")
        await pilot.pause(0.1)
        hint = str(ws.query_one("#view-hint").render())
        assert "F saves the results" in hint and "^S saves the SQL" in hint


@sync
async def test_the_footer_offers_ctrl_g_in_the_editor_and_g_and_f_on_the_results() -> None:
    app = Host()
    async with app.run_test(size=(140, 40)) as pilot:
        ws = await _open(app, pilot)
        footer = ws.query_one("KeyFooter")
        text = footer.render().plain  # type: ignore[attr-defined]
        assert "^G Copy" in text and "^S Save SQL" in text
        assert " G Copy" not in text and "F Save results" not in text
        await pilot.press("f4")
        await pilot.pause(0.2)
        text = footer.render().plain  # type: ignore[attr-defined]
        assert " G Copy" in text and " F Save results" in text and "^S Save SQL" in text
        assert "^G" not in text and "^F" not in text


# --- focus -------------------------------------------------------------------------------


@sync
async def test_the_editor_has_focus_again_when_the_workspace_is_shown_again() -> None:
    from textual.screen import Screen

    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws = await _open(app, pilot)
        await pilot.press("f4")  # to the results
        assert ws.focused is not None and ws.focused.id == "results-panel"
        await app.push_screen(Screen())  # another module on top
        await pilot.pause(0.1)
        app.pop_screen()
        await pilot.pause(0.3)
        assert ws.focused is not None and ws.focused.id == "sql-editor-inner"
        await pilot.press("f4")  # one press goes to the results, as it says
        assert ws.focused.id == "results-panel"
        await pilot.press("f4")
        assert ws.focused.id == "sql-editor-inner"


@sync
async def test_a_dialog_gives_focus_back_to_the_part_that_had_it() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws = await _open(app, pilot)
        await pilot.press("f4")  # results
        await pilot.press("f2")
        await pilot.pause(0.2)
        await pilot.press("escape")
        await pilot.pause(0.3)
        assert ws.focused is not None and ws.focused.id == "results-panel"


@sync
async def test_the_results_panel_has_a_frame_like_the_editor_and_both_are_titled() -> None:
    app = Host()
    async with app.run_test(size=(120, 40)) as pilot:
        ws = await _open(app, pilot)
        results = ws.query_one("#results-panel")
        editor = _editor(ws)
        assert results.border_title == "Results" and editor.border_title == "SQL editor"
        editor.focus()
        await pilot.pause(0.1)
        blurred = results.styles.border_top
        editor_focused = editor.styles.border_top
        await pilot.press("f4")
        await pilot.pause(0.1)
        focused = results.styles.border_top
        assert focused[0] == "tall" and blurred[0] == "tall"
        assert focused[1] != blurred[1]  # the frame colour changes with focus
        assert focused == editor_focused  # and it is the editor's frame, whatever the theme
