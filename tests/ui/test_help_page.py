"""The help page widget: callouts, highlight, headings, links (``ui/widgets/help_page.py``)."""

from __future__ import annotations

import asyncio

from textual.app import App, ComposeResult
from textual.content import Content
from textual.widgets._markdown import MarkdownBlockQuote, MarkdownParagraph

from mydba_tui.ui.widgets.help_page import CALLOUTS, HelpPage, block_text, callout_of

PAGE = """# Title

## Using this view

Plain paragraph about locks.

- **Tip:** press `G` to copy.
- **Watch for:** long lock waits.
- **Why it matters:** blocking.
- **Do:** kill the blocker.
- **Note:** it is a note.
- **Tipp:** a typo.

> **Note:** inside a quote.

| Column | Meaning |
|---|---|
| a | lock thing |

## DBA notes

### Locks

Text with a lock word and another lock word.

[Process list](administration/process-list) and [web](https://example.com).
"""


class PageApp(App[None]):
    def __init__(self) -> None:
        super().__init__()
        self.opened: list[str] = []

    def compose(self) -> ComposeResult:
        yield HelpPage(id="page")

    def on_help_page_open_topic(self, event: HelpPage.OpenTopic) -> None:
        self.opened.append(event.topic_id)


def run(factory):  # type: ignore[no-untyped-def]
    asyncio.run(factory())


def test_callout_of() -> None:
    assert callout_of("Tip: x") == "callout-tip"
    assert callout_of("Watch for: x") == "callout-watch"
    assert callout_of("Why it matters: x") == "callout-why"
    assert callout_of("Do: x") == "callout-do"
    assert callout_of("Note: x") == "callout-note"
    assert callout_of("Tipp: x") is None
    assert callout_of("A Tip: later") is None
    assert set(CALLOUTS.values()) == {
        "callout-tip",
        "callout-watch",
        "callout-why",
        "callout-do",
        "callout-note",
    }


def test_textual_still_gives_the_block_text() -> None:
    """Risk: callouts and highlight read ``MarkdownBlock._content`` (a private name)."""

    async def go() -> None:
        app = PageApp()
        async with app.run_test() as pilot:
            page = app.query_one(HelpPage)
            await page.show("Hello **world**")
            await pilot.pause()
            block = next(iter(page.markdown.query(MarkdownParagraph)))
            assert isinstance(getattr(block, "_content", None), Content)
            assert block_text(block) == "Hello world"

    run(go)


def test_callouts_get_classes_and_a_typo_does_not() -> None:
    async def go() -> None:
        app = PageApp()
        async with app.run_test() as pilot:
            page = app.query_one(HelpPage)
            await page.show(PAGE)
            await pilot.pause()
            found: dict[str, set[str]] = {}
            for block in page.markdown.query(MarkdownParagraph):
                text = block_text(block) or ""
                found[text.split(":")[0]] = {c for c in block.classes if c.startswith("callout")}
            assert found["Tip"] == {"callout", "callout-tip"}
            assert found["Watch for"] == {"callout", "callout-watch"}
            assert found["Why it matters"] == {"callout", "callout-why"}
            assert found["Do"] == {"callout", "callout-do"}
            assert found["Note"] == {"callout", "callout-note"}  # also the one in the quote
            assert found["Tipp"] == set()
            plain = [
                b
                for b in page.markdown.query(MarkdownParagraph)
                if (block_text(b) or "").startswith("Plain")
            ]
            assert plain and not plain[0].has_class("callout")
            quote = next(iter(page.markdown.query(MarkdownBlockQuote)))
            assert quote.query(".callout-note")

    run(go)


def test_callout_word_is_styled() -> None:
    async def go() -> None:
        app = PageApp()
        async with app.run_test() as pilot:
            page = app.query_one(HelpPage)
            await page.show("- **Tip:** press G\n")
            await pilot.pause()
            block = next(iter(page.markdown.query(MarkdownParagraph)))
            content = block._content  # type: ignore[attr-defined]
            assert block_text(block) == "Tip: press G"
            assert content.spans, "the callout word has a style"

    run(go)


def test_highlight_and_next_match() -> None:
    async def go() -> None:
        app = PageApp()
        async with app.run_test(size=(80, 20)) as pilot:
            page = app.query_one(HelpPage)
            await page.show(PAGE, words=("lock",))
            await pilot.pause(0.3)
            # paragraph, bullet, table cell is not a block we mark, the DBA paragraph
            assert page.match_count >= 3
            assert page.match_at == 0
            assert page.next_match()
            assert page.match_at == 1
            for _ in range(page.match_count):
                page.next_match()
            assert 0 <= page.match_at < page.match_count
            assert page.highlight(()) == 0
            assert not page.next_match()

    run(go)


def test_headings_and_scroll_to_heading() -> None:
    async def go() -> None:
        app = PageApp()
        async with app.run_test(size=(80, 12)) as pilot:
            page = app.query_one(HelpPage)
            await page.show(PAGE)
            await pilot.pause()
            assert page.headings() == [
                (2, "Using this view"),
                (2, "DBA notes"),
                (3, "Locks"),
            ]
            assert page.scroll_to_heading("dba notes")
            await pilot.pause()
            assert page.scroll_y > 0
            assert not page.scroll_to_heading("missing")

    run(go)


def test_show_with_a_heading_scrolls_there() -> None:
    async def go() -> None:
        app = PageApp()
        async with app.run_test(size=(80, 12)) as pilot:
            page = app.query_one(HelpPage)
            await page.show(PAGE, heading="Locks")
            await pilot.pause(0.3)
            assert page.scroll_y > 0

    run(go)


def test_a_topic_link_opens_the_topic_and_a_web_link_is_only_text() -> None:
    async def go() -> None:
        app = PageApp()
        async with app.run_test() as pilot:
            page = app.query_one(HelpPage)
            await page.show(PAGE)
            await pilot.pause()
            md = page.markdown
            page.post_message(md.LinkClicked(md, "administration/process-list"))
            page.post_message(md.LinkClicked(md, "https://example.com"))
            await pilot.pause()
            assert app.opened == ["administration/process-list"]

    run(go)
