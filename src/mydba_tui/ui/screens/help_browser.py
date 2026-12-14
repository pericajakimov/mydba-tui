"""
The help browser: ``F1`` on any screen opens it.

Left: a search box and the list of topics by area (or the search results). Right: the
open topic, drawn from its Markdown file (``mydba_tui/help/``), with the related topics
under it. ``F1`` opens the topic for the part of the screen that has focus; ``H`` shows
the home page; ``N`` and ``P`` walk the reading order; ``[`` and ``]`` go back and
forward in the history; ``Ctrl+F`` searches. Everything is read from files and kept in
memory: opening help sends no statement.

On a window narrower than ``NARROW_WIDTH`` the topic list is hidden; ``L`` shows it
over the whole window. Attribute names start with ``_hp_`` (Textual reserves many plain
names).
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass

from textual import events
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.content import Content
from textual.screen import ModalScreen
from textual.timer import Timer
from textual.widgets import Input, OptionList, Static, Tree
from textual.widgets.option_list import Option
from textual.widgets.tree import TreeNode

from mydba_tui.helpsys import keys as help_keys
from mydba_tui.helpsys.home import home_markdown
from mydba_tui.helpsys.search import HelpIndex, Hit
from mydba_tui.helpsys.topics import HelpContentError, HelpLibrary, Topic
from mydba_tui.logging.actions import (
    log_help_error,
    log_help_index,
    log_help_open,
    log_help_search,
)
from mydba_tui.renderers.copy_text import CopyDoc
from mydba_tui.ui import keymap
from mydba_tui.ui.copying import CopyMixin
from mydba_tui.ui.help_topics import HelpTarget
from mydba_tui.ui.widgets.help_page import HelpPage
from mydba_tui.ui.widgets.key_footer import KeyFooter

NARROW_WIDTH = 100
SEARCH_PAUSE = 0.12
HISTORY_LIMIT = 50
HOME = ""

# The words the browser itself says (everything else comes from the help files).
NOTE_NO_HELP = "This part has no help of its own yet. Showing: {title}."
NOTE_NO_HELP_HOME = "This part has no help of its own yet. Showing the home page."

_shared: dict[str, object] = {}


def shared_help() -> tuple[HelpLibrary, HelpIndex]:
    """The library and search index of the shipped help, built once per run."""
    library = _shared.get("library")
    index = _shared.get("index")
    if not isinstance(library, HelpLibrary) or not isinstance(index, HelpIndex):
        start = time.perf_counter()
        library = HelpLibrary()
        index = HelpIndex(library)
        _shared["library"] = library
        _shared["index"] = index
        log_help_index(topics=index.size, ms=(time.perf_counter() - start) * 1000)
    return library, index


@dataclass(frozen=True)
class _Visit:
    topic_id: str
    heading: str | None = None
    words: tuple[str, ...] = ()


class HelpBrowser(CopyMixin, ModalScreen[None]):
    """Help in a big modal window over the app: topic list, search, and the open page."""

    BINDINGS = keymap.screen_bindings("help")

    DEFAULT_CSS = """
    HelpBrowser {
        align: center middle;
        background: $background 60%;
    }
    HelpBrowser #help-window {
        width: 92%;
        height: 92%;
        border: round $primary;
        background: $surface;
    }
    HelpBrowser #help-title {
        height: 1;
        padding: 0 1;
        background: $primary;
        color: $text;
        text-style: bold;
    }
    HelpBrowser #help-body {
        height: 1fr;
    }
    HelpBrowser #help-nav {
        width: 36;
        border-right: solid $primary 50%;
    }
    HelpBrowser #help-search {
        margin: 0;
    }
    HelpBrowser #help-tree, HelpBrowser #help-results {
        height: 1fr;
        background: $surface;
    }
    HelpBrowser #help-results {
        display: none;
    }
    HelpBrowser #help-main {
        width: 1fr;
    }
    HelpBrowser #help-page {
        height: 1fr;
    }
    HelpBrowser #help-contents {
        display: none;
        height: auto;
        max-height: 12;
        border: round $accent;
        border-title-color: $accent;
    }
    HelpBrowser #help-related {
        display: none;
        height: auto;
        max-height: 7;
        border: round $primary 50%;
        border-title-color: $primary;
    }
    HelpBrowser.narrow #help-nav {
        display: none;
    }
    HelpBrowser.narrow.nav-open #help-nav {
        display: block;
        width: 1fr;
        border-right: none;
    }
    HelpBrowser.narrow.nav-open #help-main {
        display: none;
    }
    KeyFooter {
        dock: bottom;
    }
    """

    def __init__(
        self,
        target: HelpTarget | None = None,
        *,
        library: HelpLibrary | None = None,
        index: HelpIndex | None = None,
    ) -> None:
        super().__init__()
        if library is None:
            library, index = shared_help()
        elif index is None:
            index = HelpIndex(library)
        self._hp_library: HelpLibrary = library
        self._hp_index: HelpIndex = index
        self._hp_target = target
        self._hp_current = HOME
        self._hp_title = ""
        self._hp_text = ""
        self._hp_history: list[_Visit] = []
        self._hp_pos = -1
        self._hp_nodes: dict[str, TreeNode[str | None]] = {}
        self._hp_hits: dict[str, Hit] = {}
        self._hp_words: tuple[str, ...] = ()
        self._hp_search_timer: Timer | None = None
        self._hp_related: list[str] = []
        self._hp_headings: list[str] = []

    # --- Layout ---

    def compose(self) -> ComposeResult:
        with Vertical(id="help-window"):
            yield Static("Help", id="help-title")
            with Horizontal(id="help-body"):
                with Vertical(id="help-nav"):
                    yield Input(placeholder="Search help (Ctrl+F)", id="help-search")
                    yield Tree("Help", id="help-tree")
                    yield OptionList(id="help-results")
                with Vertical(id="help-main"):
                    yield OptionList(id="help-contents")
                    yield HelpPage(id="help-page")
                    yield OptionList(id="help-related")
            yield KeyFooter()

    async def on_mount(self) -> None:
        self._hp_library.reload_if_changed()
        self._hp_index.ensure_current()
        self._hp_build_tree()
        self._hp_apply_width(self._hp_window_width(self.size.width))
        self.query_one("#help-contents", OptionList).border_title = "On this page"
        self.query_one("#help-related", OptionList).border_title = "Related topics (R)"
        await self._hp_open_target()
        self.query_one("#help-page", HelpPage).focus()

    def on_resize(self, event: events.Resize) -> None:
        self._hp_apply_width(self._hp_window_width(event.size.width))

    @staticmethod
    def _hp_window_width(screen_width: int) -> int:
        """Width of the help window (92% of the terminal): the layout follows it."""
        return int(screen_width * 0.92)

    def _hp_apply_width(self, width: int) -> None:
        self.set_class(width < NARROW_WIDTH, "narrow")
        if width >= NARROW_WIDTH:
            self.remove_class("nav-open")

    # --- The topic tree ---

    def _hp_build_tree(self) -> None:
        tree = self.query_one("#help-tree", Tree)
        tree.show_root = False
        tree.clear()
        self._hp_nodes = {}
        for area in self._hp_library.areas:
            topics = self._hp_library.topics_in(area.id)
            if not topics:
                continue
            branch = tree.root.add(area.title, data=None, expand=True)
            for topic in topics:
                self._hp_nodes[topic.id] = branch.add_leaf(topic.title, data=topic.id)
        tree.root.expand()

    def _hp_sync_tree(self, topic_id: str) -> None:
        node = self._hp_nodes.get(topic_id)
        if node is None:
            return
        tree = self.query_one("#help-tree", Tree)
        parent = node.parent
        if parent is not None:
            parent.expand()
        tree.move_cursor(node)

    # --- Opening topics ---

    async def _hp_open_target(self) -> None:
        target = self._hp_target
        if target is None:
            await self.open_topic(HOME, via="home")
            return
        topic = self._hp_library.topic(target.topic_id)
        if topic is not None or target.topic_id in self._hp_library.errors:
            await self.open_topic(target.topic_id, via="f1")
            return
        fallback = self._hp_library.fallback(target.topic_id, target.fallback)
        if fallback is not None:
            await self.open_topic(
                fallback.id,
                via="f1",
                note=NOTE_NO_HELP.format(title=fallback.title),
                missing=target.topic_id,
            )
        else:
            await self.open_topic(HOME, via="f1", note=NOTE_NO_HELP_HOME, missing=target.topic_id)

    async def open_topic(
        self,
        topic_id: str,
        *,
        via: str,
        words: Sequence[str] = (),
        heading: str | None = None,
        record: bool = True,
        note: str | None = None,
        missing: str | None = None,
    ) -> None:
        """Show a topic (``HOME`` for the home page) and add it to the history."""
        start = time.perf_counter()
        library = self._hp_library
        page = self.query_one("#help-page", HelpPage)
        topic = library.topic(topic_id) if topic_id else None
        self._hp_words = tuple(words)
        related: list[str] = []
        if topic_id and topic is None:
            error = library.errors.get(topic_id)
            reason = error.reason if error else "there is no such topic"
            file = error.path if error else topic_id
            log_help_error(file=file, reason=reason)
            text = f"# Help file problem\n\n- **Watch for:** `{file}`: {reason}\n"
            title = "Help file problem"
            plain = text
        elif topic is None:
            text = home_markdown(library)
            title = "Home"
            plain = text
        else:
            try:
                plain = help_keys.expand(topic)
            except HelpContentError as exc:
                log_help_error(file=exc.path, reason=exc.reason)
                plain = f"# {topic.title}\n\n- **Watch for:** `{exc.path}`: {exc.reason}\n"
            text = plain
            title = topic.title
            related = [r for r in topic.related if library.topic(r) is not None]
        if note:
            text = f"- **Note:** {note}\n\n{text}"
        shown = text + "\n\n---\n\n" + help_keys.always_line() + "\n"
        self._hp_current = topic.id if topic is not None else (HOME if not topic_id else topic_id)
        self._hp_title = title
        self._hp_text = plain.strip() + "\n"
        await page.show(shown, words=self._hp_words, heading=heading)
        self._hp_headings = [t for _, t in page.headings()]
        self._hp_set_related(related)
        self._hp_hide_contents()
        self._hp_update_title()
        self._hp_sync_tree(self._hp_current)
        self.remove_class("nav-open")
        if record:
            self._hp_record(_Visit(self._hp_current, heading, self._hp_words))
        page.focus()
        log_help_open(
            topic=self._hp_current,
            via=via,
            fallback=(topic.id if missing and topic is not None else None),
            ms=(time.perf_counter() - start) * 1000,
        )

    def _hp_record(self, visit: _Visit) -> None:
        del self._hp_history[self._hp_pos + 1 :]
        self._hp_history.append(visit)
        if len(self._hp_history) > HISTORY_LIMIT:
            del self._hp_history[0]
        self._hp_pos = len(self._hp_history) - 1

    def _hp_update_title(self) -> None:
        topic = self._hp_library.topic(self._hp_current)
        if topic is None:
            where = f"Help > {self._hp_title}"
            place = ""
        else:
            area = self._hp_library.area(topic.area)
            where = f"Help > {area.title if area else topic.area} > {topic.title}"
            n, total = self._hp_library.position(topic.id)
            place = f"  {n} of {total}"
        page = self.query_one("#help-page", HelpPage)
        matches = ""
        if self._hp_words and page.match_count:
            matches = f"  match {max(page.match_at, 0) + 1} of {page.match_count}"
        self.query_one("#help-title", Static).update(Content(where + place + matches))

    def _hp_set_related(self, related: list[str]) -> None:
        widget = self.query_one("#help-related", OptionList)
        widget.clear_options()
        self._hp_related = related
        for topic_id in related:
            topic = self._hp_library.topic(topic_id)
            if topic is None:
                continue
            widget.add_option(
                Option(
                    Content.assemble((topic.title, "bold"), "  ", (topic.summary, "dim")),
                    id=topic.id,
                )
            )
        widget.display = bool(related)

    def _hp_hide_contents(self) -> None:
        self.query_one("#help-contents", OptionList).display = False

    # --- Reading order, history, home ---

    async def action_next_topic(self) -> None:
        ordered = self._hp_library.ordered()
        if not ordered:
            return
        if self._hp_current == HOME:
            await self.open_topic(ordered[0].id, via="next")
            return
        _, after = self._hp_library.neighbours(self._hp_current)
        if after is None:
            self.notify("This is the last topic.", timeout=3)
            return
        await self.open_topic(after.id, via="next")

    async def action_previous_topic(self) -> None:
        if self._hp_current == HOME:
            self.notify("This is the first page.", timeout=3)
            return
        before, _ = self._hp_library.neighbours(self._hp_current)
        if before is None:
            self.notify("This is the first topic.", timeout=3)
            return
        await self.open_topic(before.id, via="previous")

    async def _hp_go(self, pos: int, via: str) -> None:
        visit = self._hp_history[pos]
        self._hp_pos = pos
        await self.open_topic(
            visit.topic_id, via=via, words=visit.words, heading=visit.heading, record=False
        )

    async def action_history_back(self) -> None:
        if self._hp_pos <= 0:
            self.notify("Nothing earlier in the history.", timeout=3)
            return
        await self._hp_go(self._hp_pos - 1, "back")

    async def action_history_forward(self) -> None:
        if self._hp_pos >= len(self._hp_history) - 1:
            self.notify("Nothing later in the history.", timeout=3)
            return
        await self._hp_go(self._hp_pos + 1, "forward")

    async def action_help_home(self) -> None:
        await self.open_topic(HOME, via="home")

    # --- Focus actions ---

    def action_topic_list(self) -> None:
        if self.has_class("narrow"):
            self.add_class("nav-open")
        self._hp_clear_search()
        self.query_one("#help-tree", Tree).focus()

    def action_focus_search(self) -> None:
        if self.has_class("narrow"):
            self.add_class("nav-open")
        search = self.query_one("#help-search", Input)
        search.focus()
        search.select_all()

    def action_related_topics(self) -> None:
        related = self.query_one("#help-related", OptionList)
        if not related.display:
            self.notify("This topic has no related topics.", timeout=3)
            return
        related.focus()
        if related.highlighted is None:
            related.highlighted = 0

    def action_page_contents(self) -> None:
        contents = self.query_one("#help-contents", OptionList)
        if not self._hp_headings:
            self.notify("This page has no headings.", timeout=3)
            return
        contents.clear_options()
        page = self.query_one("#help-page", HelpPage)
        for level, title in page.headings():
            contents.add_option(Option(("  " if level > 2 else "") + title, id=title))
        contents.display = True
        contents.focus()
        contents.highlighted = 0

    def action_next_match(self) -> None:
        page = self.query_one("#help-page", HelpPage)
        if not page.next_match():
            self.notify("No search words on this page.", timeout=3)
            return
        self._hp_update_title()

    def action_close(self) -> None:
        """``Esc``: close a pop-up list, clear a search, else leave the help."""
        contents = self.query_one("#help-contents", OptionList)
        if contents.display:
            contents.display = False
            self.query_one("#help-page", HelpPage).focus()
            return
        search = self.query_one("#help-search", Input)
        if search.value:
            self._hp_clear_search()
            self.query_one("#help-tree", Tree).focus()
            return
        if self.has_class("nav-open"):
            self.remove_class("nav-open")
            self.query_one("#help-page", HelpPage).focus()
            return
        self.app.pop_screen()

    # --- Search ---

    def _hp_clear_search(self) -> None:
        search = self.query_one("#help-search", Input)
        if search.value:
            search.value = ""
        self._hp_show_tree()
        if self._hp_words:
            self._hp_words = ()
            self.query_one("#help-page", HelpPage).highlight(())
            self._hp_update_title()

    def _hp_show_tree(self) -> None:
        self.query_one("#help-tree", Tree).display = True
        self.query_one("#help-results", OptionList).display = False

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id != "help-search":
            return
        event.stop()
        if self._hp_search_timer is not None:
            self._hp_search_timer.stop()
            self._hp_search_timer = None
        if not event.value.strip():
            self._hp_show_tree()
            return
        self._hp_search_timer = self.set_timer(SEARCH_PAUSE, self._hp_run_search)

    def _hp_run_search(self) -> None:
        self._hp_search_timer = None
        query = self.query_one("#help-search", Input).value
        start = time.perf_counter()
        hits = self._hp_index.search(query)
        log_help_search(
            query_length=len(query), hits=len(hits), ms=(time.perf_counter() - start) * 1000
        )
        results = self.query_one("#help-results", OptionList)
        results.clear_options()
        self._hp_hits = {}
        if not hits:
            results.add_option(
                Option(
                    Content.assemble(("No topic matches: ", "dim"), query.strip()), disabled=True
                )
            )
        for hit in hits:
            area = self._hp_library.area(hit.topic.area)
            self._hp_hits[hit.topic.id] = hit
            results.add_option(
                Option(
                    Content.assemble(
                        (hit.topic.title, "bold"),
                        "  ",
                        (area.title if area else hit.topic.area, "dim"),
                        "\n",
                        hit.snippet,
                    ),
                    id=hit.topic.id,
                )
            )
        results.display = True
        self.query_one("#help-tree", Tree).display = False
        if hits:
            results.highlighted = 0

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "help-search":
            return
        event.stop()
        if self._hp_search_timer is not None:
            self._hp_search_timer.stop()
            self._hp_run_search()
        results = self.query_one("#help-results", OptionList)
        if results.highlighted is not None and results.display:
            option = results.highlighted_option
            if option is not None and option.id:
                await self._hp_open_hit(option.id)

    def on_key(self, event: events.Key) -> None:
        """``Down`` in the search box moves into the results (or the topic list)."""
        if event.key == "down" and self.focused is self.query_one("#help-search", Input):
            results = self.query_one("#help-results", OptionList)
            target = results if results.display else self.query_one("#help-tree", Tree)
            target.focus()
            event.stop()

    async def _hp_open_hit(self, topic_id: str) -> None:
        hit = self._hp_hits.get(topic_id)
        words = hit.words if hit else ()
        await self.open_topic(
            topic_id, via="search", words=words, heading=hit.heading if hit else None
        )

    # --- Selecting in the lists ---

    async def on_tree_node_selected(self, event: Tree.NodeSelected[str | None]) -> None:
        event.stop()
        topic_id = event.node.data
        if topic_id:
            await self.open_topic(topic_id, via="list")

    async def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        list_id = event.option_list.id
        option_id = event.option.id
        if not option_id:
            return
        if list_id == "help-results":
            await self._hp_open_hit(option_id)
        elif list_id == "help-related":
            await self.open_topic(option_id, via="related")
        elif list_id == "help-contents":
            page = self.query_one("#help-page", HelpPage)
            event.option_list.display = False
            page.scroll_to_heading(option_id)
            page.focus()

    async def on_help_page_open_topic(self, event: HelpPage.OpenTopic) -> None:
        event.stop()
        if self._hp_library.topic(event.topic_id) is not None:
            await self.open_topic(event.topic_id, via="link")

    # --- Copy and save ---

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action in ("copy_view", "save_view"):
            focused = self.focused
            if isinstance(focused, OptionList) and focused.id == "help-results":
                return False
        return super().check_action(action, parameters)

    def copy_doc(self) -> CopyDoc | None:
        if not self._hp_text.strip():
            return None
        return CopyDoc(self._hp_text, "info", f"Help: {self._hp_title}")

    def copy_missing(self) -> str:
        return "Open a topic first."

    def current_topic(self) -> Topic | None:
        return self._hp_library.topic(self._hp_current)
