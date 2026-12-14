"""The shipped help content is complete and well formed (the guard against stale help).

These tests read the real files under ``src/mydba_tui/help/`` and the topics the
screens declare with ``@help_topic``. They check the shape of the text, not its quality.
"""

from __future__ import annotations

import importlib
import pkgutil
import re
import warnings

import mydba_tui.ui
from mydba_tui.helpsys import keys as help_keys
from mydba_tui.helpsys.topics import SECTIONS, HelpLibrary, Topic, split_sections
from mydba_tui.ui import keymap
from mydba_tui.ui.help_topics import registered_topics
from mydba_tui.ui.widgets.help_page import CALLOUTS

# Areas of general topics: not tied to one screen, so no view declares them.
GENERAL_AREAS = {"getting-started", "guides"}
SECTION_WARN_LINES = 60
SECTION_FAIL_LINES = 120

_LIBRARY = HelpLibrary()


def declared_topics() -> dict[str, set[str]]:
    """Topic ids declared by the app's own screens (after importing every UI module)."""
    for module in pkgutil.walk_packages(mydba_tui.ui.__path__, "mydba_tui.ui."):
        importlib.import_module(module.name)
    return {
        topic_id: {c for c in classes if c.startswith("mydba_tui.")}
        for topic_id, classes in registered_topics().items()
        if any(c.startswith("mydba_tui.") for c in classes)
    }


def prose_lines(topic: Topic) -> list[str]:
    """Body lines outside code fences."""
    lines: list[str] = []
    fence = False
    for line in topic.body.split("\n"):
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
            continue
        if not fence:
            lines.append(line)
    return lines


def test_every_file_is_valid_and_every_link_exists() -> None:
    assert _LIBRARY.problems() == []


def test_every_declared_topic_has_a_file() -> None:
    declared = declared_topics()
    assert declared, "no screen declares a help topic"
    missing = sorted(t for t in declared if _LIBRARY.topic(t) is None)
    assert not missing, f"declared by a screen but no help file: {missing}"


def test_no_orphan_files() -> None:
    declared = set(declared_topics())
    orphans = sorted(
        t.id for t in _LIBRARY.ordered() if t.area not in GENERAL_AREAS and t.id not in declared
    )
    assert not orphans, f"help files no screen declares (renamed or removed screen?): {orphans}"


def test_every_area_has_topics() -> None:
    for area in _LIBRARY.areas:
        assert _LIBRARY.topics_in(area.id), f"area '{area.id}' has no topics"


def test_every_topic_expands_its_placeholders() -> None:
    for topic in _LIBRARY.ordered():
        text = help_keys.expand(topic)
        assert "{keys" not in text, topic.id


def test_both_sections_are_present_and_not_too_long() -> None:
    long_ones: list[str] = []
    for topic in _LIBRARY.ordered():
        sections = split_sections(topic.body, topic.path)
        assert tuple(sections) == SECTIONS
        for name, text in sections.items():
            lines = [line for line in text.split("\n") if line.strip()]
            assert len(lines) <= SECTION_FAIL_LINES, f"{topic.id} '{name}' has {len(lines)} lines"
            if len(lines) > SECTION_WARN_LINES:
                long_ones.append(f"{topic.id} '{name}' ({len(lines)} lines)")
    if long_ones:
        warnings.warn(f"long help sections, consider splitting: {long_ones}", stacklevel=1)


_CALLOUT_START = re.compile(r"^\s*(?:[-*+]\s+|\d+\.\s+|>\s*)?\*\*([^*]+?)\*\*")


def test_callout_words_are_from_the_fixed_set() -> None:
    allowed = set(CALLOUTS)
    problems: list[str] = []
    for topic in _LIBRARY.ordered():
        for line in prose_lines(topic):
            match = _CALLOUT_START.match(line)
            if not match:
                continue
            lead = match.group(1).strip()
            if lead.endswith(":") and lead not in allowed:
                problems.append(f"{topic.id}: '**{lead}**' is not one of {sorted(allowed)}")
    assert not problems, problems


def test_a_typo_in_a_callout_word_would_be_found() -> None:
    match = _CALLOUT_START.match("- **Tipp:** x")
    assert match is not None and match.group(1) + "" == "Tipp:" and "Tipp:" not in CALLOUTS


_STANDARD_KEYS = {
    "Esc",
    "Enter",
    "Tab",
    "Shift+Tab",
    "Up",
    "Down",
    "Left",
    "Right",
    "PgUp",
    "PgDn",
    "Home",
    "End",
    "Space",
    "Backspace",
    "Delete",
}
_KEY_SPAN = re.compile(r"`([^`]+)`")
_KEY_SHAPE = re.compile(r"^(?:Ctrl\+[A-Za-z0-9]|Shift\+[A-Za-z0-9]+|F\d{1,2}|[A-Z]|\[|\]|/)$")


def known_key_names() -> set[str]:
    names = {keymap.reference_key(row.key) for row in keymap.KEYMAP}
    for rows in keymap.textual_keys().values():
        names.update(keymap.reference_key(key) for key, _ in rows)
    return names | _STANDARD_KEYS


def key_spans(topic: Topic) -> list[str]:
    """Code spans that look like key names, except menu letters.

    A table whose first column is headed ``Letter`` lists the letters of a pop-up menu
    (``F2``, ``F6``), which are not key map rows, so its spans are not checked.
    """
    spans: list[str] = []
    in_letter_table = False
    for line in prose_lines(topic):
        if line.startswith("|"):
            first = line.strip("| ").split("|")[0].strip()
            if first == "Letter":
                in_letter_table = True
            if not in_letter_table:
                spans.extend(_KEY_SPAN.findall(line))
            continue
        in_letter_table = False
        spans.extend(_KEY_SPAN.findall(line))
    return spans


def test_hand_typed_key_names_exist_in_the_keymap() -> None:
    known = known_key_names()
    problems: list[str] = []
    for topic in _LIBRARY.ordered():
        for span in key_spans(topic):
            if _KEY_SHAPE.match(span) and span not in known:
                problems.append(f"{topic.id}: key `{span}` is not in the key map")
    assert not problems, problems


def test_the_key_check_would_find_a_removed_key() -> None:
    assert "Ctrl+F9" not in known_key_names()
    assert _KEY_SHAPE.match("Ctrl+F9") is None  # shape needs one character after Ctrl+
    assert "F9" in known_key_names()
    assert "F13" not in known_key_names() and _KEY_SHAPE.match("F13")


def test_every_topic_has_a_summary_that_is_one_line() -> None:
    for topic in _LIBRARY.ordered():
        assert topic.summary and "\n" not in topic.summary, topic.id
