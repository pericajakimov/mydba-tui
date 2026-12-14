"""
One help page: Markdown drawn in the theme's colours, with styled callouts.

``HelpPage`` holds a Textual ``Markdown`` widget. After a page is drawn it finds the
callout paragraphs (``**Tip:** ...``, ``**Watch for:** ...`` and the other fixed
words) and gives each a CSS class, so the theme colours them. While a search is
active it highlights the search words and can jump from one matching block to the next.

The callout and highlight passes read the block text from Textual's private
``MarkdownBlock._content``. They are isolated here and do nothing when it is missing
(the page then shows plain bold text), and a test fails when a Textual upgrade
removes it, so the change is noticed.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.content import Content
from textual.message import Message
from textual.widgets import Markdown
from textual.widgets._markdown import MarkdownBlock, MarkdownHeader, MarkdownParagraph

# The fixed callout words: the text of a bullet or paragraph starts with one of them.
CALLOUTS: dict[str, str] = {
    "Tip:": "callout-tip",
    "Watch for:": "callout-watch",
    "Why it matters:": "callout-why",
    "Do:": "callout-do",
    "Note:": "callout-note",
}
# Colour of the callout word itself (theme variables).
CALLOUT_STYLE: dict[str, str] = {
    "callout-tip": "bold $success",
    "callout-watch": "bold $warning",
    "callout-why": "bold $primary",
    "callout-do": "bold $success",
    "callout-note": "bold $secondary",
}
HIGHLIGHT_STYLE = "reverse bold"


def block_text(block: MarkdownBlock) -> str | None:
    """The plain text of a Markdown block, or ``None`` when Textual does not give it."""
    content = getattr(block, "_content", None)
    if isinstance(content, Content):
        return content.plain
    return None


def callout_of(text: str) -> str | None:
    """The CSS class of the callout a text starts with, if any."""
    for word, css in CALLOUTS.items():
        if text.startswith(word):
            return css
    return None


class HelpPage(VerticalScroll):
    """The page pane of the help browser."""

    class OpenTopic(Message):
        """A link to another topic was clicked (mouse)."""

        def __init__(self, topic_id: str) -> None:
            super().__init__()
            self.topic_id = topic_id

    DEFAULT_CSS = """
    HelpPage {
        padding: 0 2;
        background: $surface;
    }
    HelpPage Markdown {
        padding: 0;
        margin: 0;
        background: $surface;
    }
    HelpPage MarkdownH1 {
        color: $accent;
        text-style: bold;
        background: $surface;
        border-bottom: heavy $accent;
        margin: 1 0 1 0;
        padding: 0;
    }
    HelpPage MarkdownH2 {
        color: $primary;
        text-style: bold;
        background: $surface;
        border-bottom: solid $primary 50%;
        margin: 1 0 1 0;
        padding: 0;
    }
    HelpPage MarkdownH3 {
        color: $secondary;
        text-style: bold;
        background: $surface;
        margin: 1 0 0 0;
        padding: 0;
    }
    HelpPage MarkdownParagraph.callout {
        padding-left: 1;
        background: $boost;
        border-left: thick $primary;
    }
    HelpPage MarkdownParagraph.callout-tip { border-left: thick $success; }
    HelpPage MarkdownParagraph.callout-do { border-left: thick $success; }
    HelpPage MarkdownParagraph.callout-watch { border-left: thick $warning; }
    HelpPage MarkdownParagraph.callout-why { border-left: thick $primary; }
    HelpPage MarkdownParagraph.callout-note { border-left: thick $secondary; }
    """

    def __init__(self, **kwargs: object) -> None:
        super().__init__(**kwargs)  # type: ignore[arg-type]
        self._hp_words: tuple[str, ...] = ()
        self._hp_matches: list[MarkdownBlock] = []
        self._hp_match_at = -1

    def compose(self) -> ComposeResult:
        yield Markdown(id="help-markdown", open_links=False)

    @property
    def markdown(self) -> Markdown:
        return self.query_one("#help-markdown", Markdown)

    # --- Showing a page ---

    async def show(self, text: str, words: Sequence[str] = (), heading: str | None = None) -> None:
        """Draw ``text`` (Markdown), style the callouts, highlight ``words``.

        With ``heading`` the page scrolls to that heading; with no heading and words it
        scrolls to the first match; otherwise it starts at the top.
        """
        await self.markdown.update(text)
        self.style_callouts()
        self._hp_words = tuple(w for w in words if w)
        self.highlight(self._hp_words)
        self.scroll_home(animate=False)
        # The new blocks have no size until the next refresh, so scroll after it.
        self.call_after_refresh(self._hp_place, heading)

    def _hp_place(self, heading: str | None) -> None:
        """Scroll to the wanted heading, else to the first match, else stay at the top."""
        if heading and self.scroll_to_heading(heading):
            return
        if self._hp_matches:
            self.next_match()

    # --- Callouts ---

    def style_callouts(self) -> int:
        """Give each callout paragraph its CSS class and colour its word; return the count."""
        count = 0
        for block in self.markdown.query(MarkdownParagraph):
            text = block_text(block)
            if text is None:
                return count
            css = callout_of(text)
            if css is None:
                continue
            block.add_class("callout", css)
            self._style_word(block, text, css)
            count += 1
        return count

    @staticmethod
    def _style_word(block: MarkdownBlock, text: str, css: str) -> None:
        word = next((w for w, c in CALLOUTS.items() if c == css), "")
        content = getattr(block, "_content", None)
        if not isinstance(content, Content) or not word:
            return
        try:
            block.update(content.stylize(CALLOUT_STYLE[css], 0, len(word)))
        except Exception:  # noqa: BLE001 - a style the theme cannot resolve: keep plain bold
            return

    # --- Search highlight ---

    def highlight(self, words: Sequence[str]) -> int:
        """Highlight ``words`` in headings and paragraphs; return the number of blocks."""
        self._hp_matches = []
        self._hp_match_at = -1
        pattern = _pattern(words)
        if pattern is None:
            return 0
        for block in self.markdown.query(MarkdownBlock):
            if isinstance(block, MarkdownParagraph | MarkdownHeader) is False:
                continue
            content = getattr(block, "_content", None)
            if not isinstance(content, Content) or not pattern.search(content.plain):
                continue
            try:
                block.update(content.highlight_regex(pattern, style=HIGHLIGHT_STYLE))
            except Exception:  # noqa: BLE001 - never break a page for a highlight
                continue
            self._hp_matches.append(block)
        return len(self._hp_matches)

    @property
    def match_count(self) -> int:
        return len(self._hp_matches)

    @property
    def match_at(self) -> int:
        """Index of the current match (0-based), -1 when none."""
        return self._hp_match_at

    def next_match(self) -> bool:
        """Scroll to the next block with a search word; False when there is none."""
        if not self._hp_matches:
            return False
        self._hp_match_at = (self._hp_match_at + 1) % len(self._hp_matches)
        self._hp_matches[self._hp_match_at].scroll_visible(top=True, animate=False)
        return True

    # --- Headings ---

    def headings(self) -> list[tuple[int, str]]:
        """``(level, title)`` of the page's headings (``##`` and ``###``)."""
        return [(level, title) for level, title, _ in self.markdown.table_of_contents if level > 1]

    def scroll_to_heading(self, title: str) -> bool:
        """Scroll so the heading with this title is at the top."""
        wanted = title.strip().lower()
        for _, text, block_id in self.markdown.table_of_contents:
            if text.strip().lower() == wanted:
                target = self.markdown.query_one(f"#{block_id}")
                target.scroll_visible(top=True, animate=False)
                return True
        return False

    # --- Links ---

    def on_markdown_link_clicked(self, event: Markdown.LinkClicked) -> None:
        """A topic id opens that topic; any other link is only text (no browser)."""
        event.stop()
        href = event.href.strip()
        if re.fullmatch(r"[a-z0-9-]+/[a-z0-9-]+", href):
            self.post_message(self.OpenTopic(href))


def _pattern(words: Sequence[str]) -> re.Pattern[str] | None:
    parts = [re.escape(w) for w in sorted({w for w in words if w}, key=len, reverse=True)]
    if not parts:
        return None
    return re.compile("|".join(parts), re.IGNORECASE)
