"""The help browser: F1, the topic list, history, search, copy (``ui/screens/help_browser.py``)."""

from __future__ import annotations

import asyncio
import functools
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from textual.app import App
from textual.widgets import Input, OptionList, Static, Tree

from mydba_tui.app import MyDBAApp
from mydba_tui.helpsys.topics import HelpLibrary
from mydba_tui.ui.help_topics import HelpTarget
from mydba_tui.ui.screens.help_browser import HelpBrowser
from mydba_tui.ui.widgets.help_page import HelpPage


def sync(fn: Callable[..., Awaitable[None]]) -> Callable[..., None]:
    """Run an async test body (the project has no async pytest plugin)."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> None:
        asyncio.run(fn(*args, **kwargs))

    return wrapper


def topic_file(
    title: str, order: int, using: str = "Using text.", dba: str = "DBA text.", extra: str = ""
) -> str:
    return (
        f"---\nsummary: Summary of {title}.\norder: {order}\n{extra}---\n# {title}\n\n"
        f"## What it is\n\nAbout.\n\n## Using this view\n\n{using}\n\n## DBA notes\n\n{dba}\n"
    )


def make_library(root: Path) -> HelpLibrary:
    for area, order in (("adm", 10), ("tools", 20)):
        (root / area).mkdir(parents=True, exist_ok=True)
        (root / area / "_area.yaml").write_text(
            f"title: {area.upper()}\norder: {order}\nsummary: The {area} area.\n"
        )
    (root / "_home.md").write_text("# Help home\n\nWelcome.\n")
    (root / "adm" / "panel.md").write_text(topic_file("Panel", 1))
    (root / "adm" / "grid.md").write_text(
        topic_file(
            "Grid",
            2,
            using="The semaphore column shows waits.\n\n{keys}",
            extra="related: [tools/other]\nkeys: administration:processlist\n",
        )
    )
    (root / "tools" / "other.md").write_text(topic_file("Other Tool", 1))
    (root / "tools" / "broken.md").write_text("not a topic")
    return HelpLibrary(root)


class Host(App[None]):
    """A bare app that opens the browser on a given library."""

    def __init__(self, library: HelpLibrary, target: HelpTarget | None) -> None:
        super().__init__()
        self._library = library
        self._target = target

    async def on_mount(self) -> None:
        await self.push_screen(HelpBrowser(self._target, library=self._library))


async def settle(pilot: Any) -> None:
    await pilot.pause(0.3)


def browser(app: App[None]) -> HelpBrowser:
    assert isinstance(app.screen, HelpBrowser)
    return app.screen


@sync
async def test_opens_at_the_target_topic_and_shows_its_parts(tmp_path: Path) -> None:
    library = make_library(tmp_path)
    app = Host(library, HelpTarget("adm/grid"))
    async with app.run_test(size=(140, 40)) as pilot:
        await settle(pilot)
        screen = browser(app)
        assert screen.current_topic() is not None and screen.current_topic().id == "adm/grid"  # type: ignore[union-attr]
        title = str(screen.query_one("#help-title", Static).content)
        assert "ADM > Grid" in title and "2 of 3" in title
        text = screen._hp_text
        assert "| Key | Action |" in text  # {keys} was filled
        related = screen.query_one("#help-related", OptionList)
        assert related.display and related.option_count == 1
        # the tree cursor follows the open topic
        tree = screen.query_one("#help-tree", Tree)
        assert tree.cursor_node is not None and tree.cursor_node.data == "adm/grid"


@sync
async def test_missing_topic_falls_back_with_a_note(tmp_path: Path) -> None:
    library = make_library(tmp_path)
    app = Host(library, HelpTarget("adm/missing", fallback="adm/grid"))
    async with app.run_test(size=(140, 40)) as pilot:
        await settle(pilot)
        screen = browser(app)
        assert screen.current_topic().id == "adm/grid"  # type: ignore[union-attr]
        page = screen.query_one(HelpPage)
        assert "no help of its own yet" in page.markdown.source


@sync
async def test_unknown_area_without_panel_shows_the_home_page(tmp_path: Path) -> None:
    library = make_library(tmp_path)
    app = Host(library, HelpTarget("nowhere/x"))
    async with app.run_test(size=(140, 40)) as pilot:
        await settle(pilot)
        screen = browser(app)
        assert screen.current_topic() is None
        source = screen.query_one(HelpPage).markdown.source
        assert "Help home" in source and "no help of its own yet" in source


@sync
async def test_home_page_lists_every_topic_by_area(tmp_path: Path) -> None:
    library = make_library(tmp_path)
    app = Host(library, None)
    async with app.run_test(size=(140, 40)) as pilot:
        await settle(pilot)
        source = browser(app).query_one(HelpPage).markdown.source
        for part in (
            "## ADM",
            "## TOOLS",
            "[**Panel**](adm/panel)",
            "[**Other Tool**](tools/other)",
        ):
            assert part in source
        assert "broken" not in source  # a bad file is not listed


@sync
async def test_next_previous_and_the_ends(tmp_path: Path) -> None:
    library = make_library(tmp_path)
    app = Host(library, HelpTarget("adm/panel"))
    async with app.run_test(size=(140, 40)) as pilot:
        await settle(pilot)
        await pilot.press("p")  # first topic: stays
        await settle(pilot)
        assert browser(app).current_topic().id == "adm/panel"  # type: ignore[union-attr]
        await pilot.press("n")
        await settle(pilot)
        assert browser(app).current_topic().id == "adm/grid"  # type: ignore[union-attr]
        await pilot.press("n")  # next area
        await settle(pilot)
        assert browser(app).current_topic().id == "tools/other"  # type: ignore[union-attr]
        await pilot.press("n")  # last topic: stays
        await settle(pilot)
        assert browser(app).current_topic().id == "tools/other"  # type: ignore[union-attr]
        await pilot.press("p")
        await settle(pilot)
        assert browser(app).current_topic().id == "adm/grid"  # type: ignore[union-attr]


@sync
async def test_history_back_and_forward_and_home(tmp_path: Path) -> None:
    library = make_library(tmp_path)
    app = Host(library, HelpTarget("adm/panel"))
    async with app.run_test(size=(140, 40)) as pilot:
        await settle(pilot)
        await pilot.press("n")
        await settle(pilot)
        await pilot.press("h")
        await settle(pilot)
        assert browser(app).current_topic() is None  # the home page
        await pilot.press("left_square_bracket")
        await settle(pilot)
        assert browser(app).current_topic().id == "adm/grid"  # type: ignore[union-attr]
        await pilot.press("left_square_bracket")
        await settle(pilot)
        assert browser(app).current_topic().id == "adm/panel"  # type: ignore[union-attr]
        await pilot.press("right_square_bracket")
        await settle(pilot)
        assert browser(app).current_topic().id == "adm/grid"  # type: ignore[union-attr]
        # a new page cuts the forward part
        await pilot.press("left_square_bracket")
        await settle(pilot)
        await pilot.press("n")
        await settle(pilot)
        await pilot.press("right_square_bracket")
        await settle(pilot)
        assert browser(app).current_topic().id == "adm/grid"  # type: ignore[union-attr]


@sync
async def test_typing_in_the_search_box_does_not_navigate(tmp_path: Path) -> None:
    library = make_library(tmp_path)
    app = Host(library, HelpTarget("adm/panel"))
    async with app.run_test(size=(140, 40)) as pilot:
        await settle(pilot)
        await pilot.press("ctrl+f")
        await settle(pilot)
        search = browser(app).query_one("#help-search", Input)
        assert browser(app).focused is search
        for key in "nph":
            await pilot.press(key)
        await settle(pilot)
        assert search.value == "nph"
        assert browser(app).current_topic().id == "adm/panel"  # type: ignore[union-attr]


@sync
async def test_slash_focuses_the_search_and_esc_clears_it(tmp_path: Path) -> None:
    library = make_library(tmp_path)
    app = Host(library, HelpTarget("adm/panel"))
    async with app.run_test(size=(140, 40)) as pilot:
        await settle(pilot)
        await pilot.press("slash")
        await settle(pilot)
        screen = browser(app)
        search = screen.query_one("#help-search", Input)
        assert screen.focused is search
        for key in "sema":
            await pilot.press(key)
        await pilot.pause(0.5)
        results = screen.query_one("#help-results", OptionList)
        assert results.display and not screen.query_one("#help-tree", Tree).display
        assert results.option_count == 1
        await pilot.press("escape")  # clears the search, stays in help
        await settle(pilot)
        assert isinstance(app.screen, HelpBrowser)
        assert search.value == "" and screen.query_one("#help-tree", Tree).display
        assert not results.display


@sync
async def test_a_result_opens_its_topic_with_the_words_highlighted(tmp_path: Path) -> None:
    library = make_library(tmp_path)
    app = Host(library, HelpTarget("adm/panel"))
    async with app.run_test(size=(140, 40)) as pilot:
        await settle(pilot)
        await pilot.press("ctrl+f")
        for key in "semaphore":
            await pilot.press(key)
        await pilot.pause(0.5)
        await pilot.press("enter")  # opens the best hit from the box
        await pilot.pause(0.5)
        screen = browser(app)
        assert screen.current_topic().id == "adm/grid"  # type: ignore[union-attr]
        page = screen.query_one(HelpPage)
        assert page.match_count >= 1
        assert "match 1 of" in str(screen.query_one("#help-title", Static).content)
        assert screen.focused is page
        await pilot.press("m")
        assert page.match_at == 0 or page.match_count > 1


@sync
async def test_no_result_says_so(tmp_path: Path) -> None:
    library = make_library(tmp_path)
    app = Host(library, HelpTarget("adm/panel"))
    async with app.run_test(size=(140, 40)) as pilot:
        await settle(pilot)
        await pilot.press("ctrl+f")
        for key in "zzzq":
            await pilot.press(key)
        await pilot.pause(0.5)
        results = browser(app).query_one("#help-results", OptionList)
        assert results.option_count == 1
        assert results.get_option_at_index(0).disabled


@sync
async def test_related_topic_opens(tmp_path: Path) -> None:
    library = make_library(tmp_path)
    app = Host(library, HelpTarget("adm/grid"))
    async with app.run_test(size=(140, 40)) as pilot:
        await settle(pilot)
        await pilot.press("r")
        await settle(pilot)
        assert isinstance(browser(app).focused, OptionList)
        await pilot.press("enter")
        await settle(pilot)
        assert browser(app).current_topic().id == "tools/other"  # type: ignore[union-attr]


@sync
async def test_contents_jump_to_a_heading(tmp_path: Path) -> None:
    library = make_library(tmp_path)
    app = Host(library, HelpTarget("adm/grid"))
    async with app.run_test(size=(140, 12)) as pilot:
        await settle(pilot)
        await pilot.press("c")
        await settle(pilot)
        contents = browser(app).query_one("#help-contents", OptionList)
        assert contents.display and contents.option_count >= 2
        contents.highlighted = 1
        await pilot.press("enter")
        await settle(pilot)
        assert not contents.display
        assert browser(app).query_one(HelpPage).scroll_y >= 0


@sync
async def test_narrow_terminal_hides_the_list_and_l_shows_it(tmp_path: Path) -> None:
    library = make_library(tmp_path)
    app = Host(library, HelpTarget("adm/panel"))
    async with app.run_test(size=(80, 30)) as pilot:
        await settle(pilot)
        screen = browser(app)
        assert screen.has_class("narrow")
        assert not screen.query_one("#help-nav").display
        await pilot.press("l")
        await settle(pilot)
        assert screen.query_one("#help-nav").display
        assert not screen.query_one("#help-main").display
        assert isinstance(screen.focused, Tree)
        await pilot.press("escape")
        await settle(pilot)
        assert not screen.query_one("#help-nav").display
        assert isinstance(app.screen, HelpBrowser)


@sync
async def test_wide_terminal_shows_both_panes(tmp_path: Path) -> None:
    library = make_library(tmp_path)
    app = Host(library, HelpTarget("adm/panel"))
    async with app.run_test(size=(140, 30)) as pilot:
        await settle(pilot)
        screen = browser(app)
        assert not screen.has_class("narrow")
        assert screen.query_one("#help-nav").display and screen.query_one("#help-main").display


@sync
async def test_copy_doc_is_the_page_text(tmp_path: Path) -> None:
    library = make_library(tmp_path)
    app = Host(library, HelpTarget("adm/grid"))
    async with app.run_test(size=(140, 40)) as pilot:
        await settle(pilot)
        doc = browser(app).copy_doc()
        assert doc is not None
        assert doc.kind == "info" and doc.label == "Help: Grid"
        assert doc.text.startswith("# Grid") and "{keys}" not in doc.text
        assert "In the app" not in doc.text  # the fixed last line is not part of the copy


@sync
async def test_a_bad_file_is_shown_inside_the_page_and_help_still_works(tmp_path: Path) -> None:
    library = make_library(tmp_path)
    assert "tools/broken" in library.errors
    app = Host(library, HelpTarget("tools/broken"))
    async with app.run_test(size=(140, 40)) as pilot:
        await settle(pilot)
        screen = browser(app)
        source = screen.query_one(HelpPage).markdown.source
        assert "Help file problem" in source and "broken.md" in source
        await pilot.press("h")
        await settle(pilot)
        assert screen.current_topic() is None  # the home page, no crash


@sync
async def test_a_bad_placeholder_is_shown_inside_the_page(tmp_path: Path) -> None:
    library = make_library(tmp_path)
    (tmp_path / "adm" / "grid.md").write_text(
        topic_file("Grid", 2, using="Press {kyes}."), encoding="utf-8"
    )
    library.load()
    app = Host(library, HelpTarget("adm/grid"))
    async with app.run_test(size=(140, 40)) as pilot:
        await settle(pilot)
        source = browser(app).query_one(HelpPage).markdown.source
        assert "unknown placeholder" in source


# --- F1 in the real app ---


@sync
async def test_f1_opens_and_closes_on_the_real_screens() -> None:
    app = MyDBAApp()
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause(0.5)
        for name in (None, "administration", "monitoring", "workspace"):
            if name:
                app.push_screen(name)
                await pilot.pause(0.4)
            owner = app.screen
            await pilot.press("f1")
            await pilot.pause(0.5)
            assert isinstance(app.screen, HelpBrowser), name
            await pilot.press("f1")  # a second press closes it
            await pilot.pause(0.3)
            assert app.screen is owner, name
            await pilot.press("f1")
            await pilot.pause(0.5)
            assert isinstance(app.screen, HelpBrowser)
            await pilot.press("escape")
            await pilot.pause(0.3)
            assert app.screen is owner, name
            if name:
                app.pop_screen()
                await pilot.pause(0.2)


@sync
async def test_f1_restores_the_focus_of_the_workspace_editor() -> None:
    app = MyDBAApp()
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause(0.5)
        app.push_screen("workspace")
        await pilot.pause(0.5)
        focused = app.screen.focused
        assert focused is not None
        await pilot.press("f1")
        await pilot.pause(0.5)
        assert isinstance(app.screen, HelpBrowser)
        await pilot.press("escape")
        await pilot.pause(0.3)
        assert app.screen.focused is focused


@sync
async def test_f1_works_when_the_workspace_has_a_statement_running() -> None:
    """Opening help is not "leaving" the Workspace (its dialogs list includes the browser)."""
    from mydba_tui.ui.screens.workspace import WorkspaceScreen

    app = MyDBAApp()
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause(0.5)
        app.push_screen("workspace")
        await pilot.pause(0.5)
        workspace = app.screen
        assert isinstance(workspace, WorkspaceScreen)
        workspace._statement_running = True
        await pilot.press("f1")
        await pilot.pause(0.5)
        assert not workspace._left_notice_shown
        workspace._statement_running = False
