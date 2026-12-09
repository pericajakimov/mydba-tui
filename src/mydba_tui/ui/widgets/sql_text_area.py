"""
Text area that highlights SQL with the shared MySQL tokenizer.

The SQL Workspace editor and the read-only SQL areas use this, so SQL in an
editor looks the same as in every Rich view (``highlight_mysql``): same token
rules, same styles (``mydba_tui.utils.sql_tokens``), including version comments
(``/*!80000 ... */``) and optimizer hints (``/*+ ... */``).

Textual's own SQL highlighting (tree-sitter) is not used: the text area has no
language, so Textual keeps a plain document and only calls
``_build_highlight_map``, which is replaced here. ``_build_highlight_map``,
``_highlights`` and ``_line_cache`` are private names of the pinned Textual
version; ``tests/ui/test_sql_text_area.py`` fails if an upgrade changes them.
"""

from __future__ import annotations

from bisect import bisect_right

from textual.widgets import TextArea

from mydba_tui.ui import keymap
from mydba_tui.utils.sql_tokens import Kind, highlight_name, tokenize


class SqlTextArea(TextArea):
    """A ``TextArea`` whose highlights come from ``sql_tokens.tokenize``.

    Keys (``ui/keymap.py``, scope ``editor``): ``Ctrl+A`` selects all (Textual
    binds it to line start; ``Home`` still goes to line start). Textual's own
    ``F6`` (select line) and ``F7`` (select all) are switched off, so no hidden
    key lives on the editor and the function keys stay free for the screens.
    """

    BINDINGS = keymap.bindings("editor")

    def action_select_everything(self) -> None:
        """Select all the text (``Ctrl+A``)."""
        self.action_select_all()

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        """Turn off Textual's ``F6`` / ``F7`` (their actions are only reached by those keys)."""
        if action in ("select_line", "select_all"):
            return False
        return super().check_action(action, parameters)

    def _build_highlight_map(self) -> None:
        """Rebuild the per-line highlights from the shared tokenizer.

        Textual calls this after every edit, undo, redo and document change.
        """
        self._line_cache.clear()
        highlights = self._highlights
        highlights.clear()

        document = self.document
        lines = document.lines
        step = len(document.newline)
        starts: list[int] = []
        offset = 0
        for line in lines:
            starts.append(offset)
            offset += len(line) + step

        text = document.text
        for token in tokenize(text):
            if token.kind == Kind.PLAIN:
                continue
            name = highlight_name(token.kind)
            first = bisect_right(starts, token.start) - 1
            last = bisect_right(starts, max(token.end - 1, token.start)) - 1
            for row in range(first, last + 1):
                begin = max(token.start - starts[row], 0)
                finish = token.end - starts[row]
                line_length = len(lines[row])
                highlights[row].append((begin, None if finish > line_length else finish, name))
