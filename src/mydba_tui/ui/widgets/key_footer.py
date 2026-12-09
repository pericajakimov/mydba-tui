"""
A footer of up to two lines that shows the keys of the current screen.

Textual's own ``Footer`` is one line and does not wrap, so a screen with many
keys (the SQL Workspace has about fourteen) is cut off on an 80 column
terminal. ``KeyFooter`` reads the same data (``screen.active_bindings``) and
packs the entries into at most two lines:

* function keys first, by number (``F1`` is always first), then the other keys
  in the order of the key table;
* Textual's command palette key (``Ctrl+P``) last;
* when even two lines are not enough, entries are dropped by
  ``footer_priority`` (highest number first, last entry first), so ``F1``,
  ``F10`` and ``Esc`` stay.

The packing is plain functions (``build_entries``, ``pack``) so it is tested
without a screen.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from rich.style import Style
from rich.text import Text
from textual.geometry import Size
from textual.widget import Widget

from mydba_tui.ui import keymap

_FUNCTION_KEY = re.compile(r"^f(\d+)$")
_GAP = 2
_MAX_LINES = 2
_PALETTE_PRIORITY = 2
_MANY_FUNCTION_KEYS = 5  # from this many, function keys get a line of their own


@dataclass(frozen=True)
class FooterEntry:
    """One footer item: ``key`` text, ``label``, and how soon it is dropped."""

    key: str
    label: str
    priority: int = 1
    enabled: bool = True
    function_key: bool = False

    @property
    def width(self) -> int:
        return len(self.key) + 1 + len(self.label)


_PRIORITIES: dict[tuple[str, str], int] = {
    (r.action, r.key.lower()): r.footer_priority for r in keymap.KEYMAP if r.action
}


def build_entries(
    active: list[tuple[str, str, str, str, bool]],
    palette: tuple[str, str] | None = None,
) -> list[FooterEntry]:
    """Turn the active bindings into ordered footer entries.

    ``active`` items are ``(key, action, label, key_text, enabled)`` for the
    bindings that are shown. Entries with the same action count once. The
    optional ``palette`` is ``(key_text, label)`` and goes last.
    """
    seen: set[str] = set()
    function_keys: list[tuple[int, FooterEntry]] = []
    others: list[FooterEntry] = []
    for key, action, label, key_text, enabled in active:
        if action in seen:
            continue
        seen.add(action)
        priority = _PRIORITIES.get((action, key.lower()), 1)
        match = _FUNCTION_KEY.match(key)
        if match:
            entry = FooterEntry(key_text, label, priority, enabled, True)
            function_keys.append((int(match.group(1)), entry))
        else:
            others.append(FooterEntry(key_text, label, priority, enabled))
    ordered = [entry for _, entry in sorted(function_keys, key=lambda item: item[0])] + others
    if palette is not None:
        ordered.append(FooterEntry(palette[0], palette[1], _PALETTE_PRIORITY))
    return ordered


def _fill(
    entries: list[FooterEntry], width: int, force_break: bool
) -> list[list[FooterEntry]] | None:
    """Pack entries in order; ``None`` when they need more than two lines."""
    lines: list[list[FooterEntry]] = [[]]
    used = 0
    previous_function = None
    for entry in entries:
        line = lines[-1]
        needed = entry.width + (_GAP if line else 0)
        break_here = (
            force_break
            and line
            and previous_function is True
            and not entry.function_key
            and len(lines) == 1
        )
        if line and (used + needed > width or break_here):
            lines.append([])
            if len(lines) > _MAX_LINES:
                return None
            line, used, needed = lines[-1], 0, entry.width
        line.append(entry)
        used += needed
        previous_function = entry.function_key
    return lines


def pack(entries: list[FooterEntry], width: int) -> list[list[FooterEntry]]:
    """Pack entries into at most two lines of ``width``, dropping the least important.

    Everything goes on one line when it fits. Otherwise, when there are many
    function keys (a screen like the SQL Workspace), they and the other keys are
    kept on separate lines if that fits; in every other case the lines are
    filled one after another.
    """
    remaining = list(entries)
    while True:
        single = _fill(remaining, width, False)
        if single is not None and len(single) <= 1:
            return [line for line in single if line]
        many_function_keys = sum(e.function_key for e in remaining) >= _MANY_FUNCTION_KEYS
        for force_break in (True, False) if many_function_keys else (False,):
            lines = _fill(remaining, width, force_break)
            if lines is not None:
                return [line for line in lines if line]
        droppable = [i for i, e in enumerate(remaining) if e.priority > 0]
        if not droppable:
            # Nothing left to drop: keep what fits on two lines and clip the rest.
            lines = [[]]
            used = 0
            for entry in remaining:
                needed = entry.width + (_GAP if lines[-1] else 0)
                if lines[-1] and used + needed > width:
                    if len(lines) == _MAX_LINES:
                        break
                    lines.append([])
                    needed = entry.width
                    used = 0
                lines[-1].append(entry)
                used += needed
            return [line for line in lines if line]
        worst = max(remaining[i].priority for i in droppable)
        index = max(i for i in droppable if remaining[i].priority == worst)
        del remaining[index]


class KeyFooter(Widget):
    """Footer showing the current screen's keys on one or two lines."""

    COMPONENT_CLASSES = {"key-footer--key", "key-footer--description"}

    DEFAULT_CSS = """
    KeyFooter {
        dock: bottom;
        height: auto;
        min-height: 1;
        max-height: 2;
        color: $footer-foreground;
        background: $footer-background;
        text-wrap: nowrap;
        .key-footer--key {
            color: $footer-key-foreground;
            background: $footer-key-background;
            text-style: bold;
        }
        .key-footer--description {
            color: $footer-description-foreground;
            background: $footer-description-background;
        }
    }
    """

    ALLOW_SELECT = False

    def on_mount(self) -> None:
        self.screen.bindings_updated_signal.subscribe(self, self._bindings_changed)

    def _bindings_changed(self, _screen: object) -> None:
        if self.is_attached:
            self.refresh(layout=True)

    def _entries(self) -> list[FooterEntry]:
        active = self.screen.active_bindings
        shown: list[tuple[str, str, str, str, bool]] = []
        for _node, binding, enabled, _tooltip in active.values():
            if not binding.show:
                continue
            shown.append(
                (
                    binding.key,
                    binding.action,
                    binding.description,
                    self.app.get_key_display(binding),
                    bool(enabled),
                )
            )
        palette: tuple[str, str] | None = None
        if self.app.ENABLE_COMMAND_PALETTE:
            found = active.get(self.app.COMMAND_PALETTE_BINDING)
            if found is not None:
                palette = (keymap.footer_key(found.binding.key), "Palette")
        return build_entries(shown, palette)

    def _lines(self, width: int) -> list[list[FooterEntry]]:
        if width <= 0:
            return []
        return pack(self._entries(), width)

    def get_content_height(self, container: Size, viewport: Size, width: int) -> int:
        return max(1, len(self._lines(width)))

    def render(self) -> Text:
        key_style = self.get_component_rich_style("key-footer--key")
        text_style = self.get_component_rich_style("key-footer--description")
        result = Text(no_wrap=True, overflow="crop")
        for index, line in enumerate(self._lines(self.size.width)):
            if index:
                result.append("\n")
            for position, entry in enumerate(line):
                if position:
                    result.append(" " * _GAP)
                dim = Style() if entry.enabled else Style(dim=True)
                result.append(entry.key, style=key_style + dim)
                result.append(" " + entry.label, style=text_style + dim)
        return result
