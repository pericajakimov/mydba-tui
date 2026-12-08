"""The SQL text area highlights with the shared tokenizer (same look as the Rich views)."""

import asyncio
import time

from textual.app import App, ComposeResult

from mydba_tui.ui.sql_theme import SQL_THEME, SQL_THEME_NAME
from mydba_tui.ui.widgets.sql_text_area import SqlTextArea
from mydba_tui.utils.sql_tokens import Kind, highlight_name


class _Host(App[None]):
    def __init__(self, text: str) -> None:
        super().__init__()
        self._text = text

    def compose(self) -> ComposeResult:
        yield SqlTextArea(self._text, id="ta")


def _names(area: SqlTextArea, row: int) -> list[tuple[int, int | None, str]]:
    return list(area._highlights[row])


def _run(text: str, scenario) -> None:  # type: ignore[no-untyped-def]
    async def go() -> None:
        app = _Host(text)
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            area = app.query_one("#ta", SqlTextArea)
            area.register_theme(SQL_THEME)
            area.theme = SQL_THEME_NAME
            await scenario(area, pilot)

    asyncio.run(go())


def test_highlights_cover_version_comments_hints_and_keywords() -> None:
    text = "select /*+ INDEX(t i) */ a from t /*!50100 PARTITION BY HASH (id) */"

    async def scenario(area: SqlTextArea, pilot) -> None:  # type: ignore[no-untyped-def]
        names = {name for _, _, name in _names(area, 0)}
        assert highlight_name(Kind.KEYWORD) in names
        assert highlight_name(Kind.HINT_MARK) in names
        assert highlight_name(Kind.HINT_NAME) in names
        assert highlight_name(Kind.VERSION_MARK) in names
        assert highlight_name(Kind.COMMENT) not in names
        # the theme knows every name the area uses
        for name in names:
            assert name in SQL_THEME.syntax_styles

    _run(text, scenario)


def test_multi_line_block_is_split_per_line() -> None:
    text = "select 1 /*!50100 a\n b\n c */"

    async def scenario(area: SqlTextArea, pilot) -> None:  # type: ignore[no-untyped-def]
        assert any(n == highlight_name(Kind.VERSION_MARK) for _, _, n in _names(area, 0))
        # the last line closes the block: its marker ends the line
        last = _names(area, 2)
        assert (len(" c "), len(" c */"), highlight_name(Kind.VERSION_MARK)) in last

    _run(text, scenario)


def test_highlights_follow_edits() -> None:
    async def scenario(area: SqlTextArea, pilot) -> None:  # type: ignore[no-untyped-def]
        assert highlight_name(Kind.COMMENT) not in {n for _, _, n in _names(area, 0)}
        area.insert("-- note ")
        await pilot.pause()
        assert highlight_name(Kind.COMMENT) in {n for _, _, n in _names(area, 0)}

    _run("select 1", scenario)


def test_highlighting_a_large_script_is_fast_enough() -> None:
    """A generous bound (the design budget is 25 ms for 100 KB; suite load can double it)."""
    text = "SELECT /*+ INDEX(t i) */ a, b FROM t WHERE x = 'y' /*!50100 AND z */;\n" * 1500
    assert len(text) > 100_000

    async def scenario(area: SqlTextArea, pilot) -> None:  # type: ignore[no-untyped-def]
        start = time.perf_counter()
        area._build_highlight_map()
        elapsed = time.perf_counter() - start
        assert elapsed < 1.0, f"highlighting took {elapsed:.3f}s"

    _run(text, scenario)
