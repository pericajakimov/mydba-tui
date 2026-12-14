"""Tests for the help placeholders (``helpsys/keys.py``)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from mydba_tui.helpsys import keys
from mydba_tui.helpsys.topics import HelpContentError, Topic
from mydba_tui.ui import keymap


def make_topic(body: str, keys_scope: str | None = "administration:processlist") -> Topic:
    return Topic(
        id="a/x",
        area="a",
        title="X",
        summary="S.",
        order=1,
        body=body,
        path=Path("a/x.md"),
        keys_scope=keys_scope,
    )


def test_keys_table_has_the_group_keys_and_not_the_always_keys() -> None:
    text = keys.keys_table("administration:processlist")
    assert "| Key | Action |" in text
    assert "`K`" in text and "`Q`" in text and "`T`" in text
    for always in ("`F1`", "`Esc`", "`F10`", "`Ctrl+N`"):
        assert always not in text
    # the module keys are not repeated either
    assert "Go to the Object Browser" not in text


def test_keys_table_accepts_a_single_scope() -> None:
    text = keys.keys_table("administration")
    assert "`X`" in text and "`K`" not in text


def test_keys_table_unknown_group() -> None:
    with pytest.raises(ValueError):
        keys.keys_table("nope")


def test_expand_fills_keys_and_keeps_the_rest() -> None:
    topic = make_topic("# X\n\n## Using this view\n\nBefore.\n\n{keys}\n\nAfter.\n")
    text = keys.expand(topic)
    assert "{keys}" not in text
    assert "`K`" in text
    assert text.startswith("# X")
    assert "Before." in text and "After." in text


def test_expand_needs_a_keys_group() -> None:
    topic = make_topic("# X\n\n{keys}\n", keys_scope=None)
    with pytest.raises(HelpContentError) as info:
        keys.expand(topic)
    assert "keys:" in str(info.value)


def test_expand_unknown_group_is_a_content_error() -> None:
    with pytest.raises(HelpContentError):
        keys.expand(make_topic("{keys}\n", keys_scope="nope"))


def test_expand_unknown_placeholder_fails() -> None:
    with pytest.raises(HelpContentError) as info:
        keys.expand(make_topic("Press {kyes} now.\n"))
    assert "{kyes}" in str(info.value)


def test_braces_in_code_spans_and_fences_stay() -> None:
    body = "Use `{name}` here.\n\n```\n{other}\n```\n\nOr {a, b} text.\n"
    assert keys.expand(make_topic(body)) == body


def test_all_keys_lists_every_area() -> None:
    text = keys.all_keys()
    for heading in ("### Everywhere", "### Object Browser", "### SQL Workspace"):
        assert heading in text
    assert "`F5`" in text


def test_expand_all_keys() -> None:
    text = keys.expand(make_topic("{keys:all}\n", keys_scope=None))
    assert "### Everywhere" in text


def test_the_output_follows_the_keymap(monkeypatch: pytest.MonkeyPatch) -> None:
    changed = tuple(
        replace(r, key="j") if r.action == "kill_connection" else r for r in keymap.KEYMAP
    )
    monkeypatch.setattr(keymap, "KEYMAP", changed)
    assert "`J`" in keys.keys_table("administration:processlist")


def test_always_line_names_the_global_keys() -> None:
    line = keys.always_line()
    for part in ("`F1` help", "`Esc` back", "`F10` exit", "modules"):
        assert part in line
