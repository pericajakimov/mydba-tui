"""``docs/23-key-reference.md`` lists exactly the keys of the key table and of Textual."""

from __future__ import annotations

import re
from pathlib import Path

from mydba_tui.ui import keymap

DOC = Path(__file__).resolve().parents[2] / "docs" / "23-key-reference.md"
MARKER = re.compile(r"<!-- (scope|textual): ([^>]+?) -->")


def _sections() -> list[tuple[str, list[str], list[tuple[list[str], str]]]]:
    """``(kind, names, rows)`` per marker; a row is ``(keys, source)``."""
    text = DOC.read_text(encoding="utf-8")
    markers = list(MARKER.finditer(text))
    sections = []
    for index, marker in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
        body = text[marker.end() : end]
        rows: list[tuple[list[str], str]] = []
        for line in body.splitlines():
            if not line.startswith("| `"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) != 3 or cells[2] not in ("Ours", "Textual"):
                continue  # a menu table (letter, action), not a key table
            rows.append((re.findall(r"`([^`]+)`", cells[0]), cells[2]))
        sections.append((marker.group(1), marker.group(2).split(), rows))
    return sections


def test_the_document_exists_and_has_sections() -> None:
    assert DOC.exists()
    assert len(_sections()) >= 20


def test_each_scope_section_lists_exactly_the_keys_of_its_scopes() -> None:
    problems = []
    for kind, names, rows in _sections():
        if kind != "scope":
            continue
        expected = {keymap.reference_key(r.key) for r in keymap.KEYMAP if r.scope in names}
        listed = [key for keys, _ in rows for key in keys]
        if set(listed) != expected:
            problems.append(
                f"{names}: missing {sorted(expected - set(listed))}, "
                f"extra {sorted(set(listed) - expected)}"
            )
        if len(listed) != len(set(listed)):
            problems.append(f"{names}: a key is listed twice")
        if any(source != "Ours" for _, source in rows):
            problems.append(f"{names}: a scope row is not marked Ours")
    assert not problems, problems


def test_each_textual_section_lists_exactly_the_keys_of_textual() -> None:
    textual = keymap.textual_keys()
    problems = []
    seen = set()
    for kind, names, rows in _sections():
        if kind != "textual":
            continue
        (area,) = names
        seen.add(area)
        expected = {keymap.reference_key(key) for key, _ in textual[area]}
        listed = [key for keys, _ in rows for key in keys]
        if set(listed) != expected:
            problems.append(
                f"{area}: missing {sorted(expected - set(listed))}, "
                f"extra {sorted(set(listed) - expected)}"
            )
        if any(source != "Textual" for _, source in rows):
            problems.append(f"{area}: a row is not marked Textual")
    assert seen == set(textual), f"areas without a section: {set(textual) - seen}"
    assert not problems, problems


def test_every_scope_of_the_key_table_has_a_section() -> None:
    documented = {name for kind, names, _ in _sections() if kind == "scope" for name in names}
    assert {r.scope for r in keymap.KEYMAP} <= documented
