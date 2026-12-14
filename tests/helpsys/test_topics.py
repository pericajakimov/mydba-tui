"""Tests for the help content model (``helpsys/topics.py``)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from mydba_tui.helpsys.topics import (
    HelpContentError,
    HelpLibrary,
    parse_topic,
    split_front_matter,
    split_sections,
)

GOOD = """---
summary: A good topic.
order: 10
keywords: [alpha, beta]
related: [a/two]
parent: a/panel
keys: administration:processlist
---
# Good Topic

## What it is

About.

## Using this view

Text here.

## DBA notes

More text.
"""


def write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def topic_text(summary: str = "S.", order: int = 10, title: str = "T") -> str:
    return (
        f"---\nsummary: {summary}\norder: {order}\n---\n# {title}\n\n"
        "## What it is\n\nw\n\n## Using this view\n\nx\n\n## DBA notes\n\ny\n"
    )


def make_area(root: Path, area: str, order: int = 10) -> None:
    write(root, f"{area}/_area.yaml", f"title: {area.title()}\norder: {order}\nsummary: S.\n")


def test_parse_good_topic(tmp_path: Path) -> None:
    path = write(tmp_path, "a/one.md", GOOD)
    topic = parse_topic(path, "a/one")
    assert topic.title == "Good Topic"
    assert topic.summary == "A good topic."
    assert topic.order == 10
    assert topic.keywords == ("alpha", "beta")
    assert topic.related == ("a/two",)
    assert topic.parent == "a/panel"
    assert topic.keys_scope == "administration:processlist"
    assert topic.section("Using this view") == "Text here."
    assert topic.section("DBA notes") == "More text."


@pytest.mark.parametrize(
    ("text", "fragment"),
    [
        ("# T\n## What it is\nw\n## Using this view\nx\n## DBA notes\ny\n", "front matter"),
        ("---\nsummary: S.\norder: 1\n# T\n", "not closed"),
        (
            "---\norder: 1\n---\n# T\n## What it is\nw\n## Using this view\nx\n## DBA notes\ny\n",
            "'summary' is required",
        ),
        (
            "---\nsummary: S.\n---\n# T\n## What it is\nw\n"
            "## Using this view\nx\n## DBA notes\ny\n",
            "'order' is required",
        ),
        (
            "---\nsummary: S.\norder: x\n---\n# T\n## What it is\nw\n"
            "## Using this view\nx\n## DBA notes\ny\n",
            "'order'",
        ),
        (
            "---\nsummary: S.\norder: 1\nkeywrods: [a]\n---\n# T\n## What it is\nw\n"
            "## Using this view\nx\n"
            "## DBA notes\ny\n",
            "unknown front matter key",
        ),
        (
            "---\nsummary: S.\norder: 1\n---\n## What it is\nw\n"
            "## Using this view\nx\n## DBA notes\ny\n",
            "# Title",
        ),
        (
            "---\nsummary: S.\norder: 1\n---\n# T\n## DBA notes\ny\n## What it is\nw\n"
            "## Using this view\nx\n",
            "exactly",
        ),
        (
            "---\nsummary: S.\norder: 1\n---\n# T\n## What it is\nw\n## Using this view\nx\n",
            "exactly",
        ),
        (
            "---\nsummary: S.\norder: 1\n---\n# T\n## What it is\nw\n"
            "## Using this view\n\n## DBA notes\ny\n",
            "empty",
        ),
        (
            "---\nsummary: S.\norder: 1\n---\n# T\n## What it is\nw\n## Using this view\nx\n"
            "## DBA notes\ny\n## More\nz\n",
            "exactly",
        ),
        ("---\nsummary: [a\norder: 1\n---\n# T\n", "YAML"),
        (
            "---\nsummary: S.\norder: 1\nrelated: x\n---\n# T\n## What it is\nw\n"
            "## Using this view\nx\n"
            "## DBA notes\ny\n",
            "list of words",
        ),
    ],
)
def test_parse_errors(tmp_path: Path, text: str, fragment: str) -> None:
    path = write(tmp_path, "a/one.md", text)
    with pytest.raises(HelpContentError) as info:
        parse_topic(path, "a/one")
    assert fragment in str(info.value)
    assert "one.md" in str(info.value)  # the message names the file


def test_a_number_in_a_word_list_is_a_word(tmp_path: Path) -> None:
    text = "---\nsummary: S.\norder: 1\nkeywords: [error, 1213]\n---\n# T\n\n"
    text += "## What it is\nw\n## Using this view\n\nx\n\n## DBA notes\n\ny\n"
    topic = parse_topic(write(tmp_path, "a/one.md", text), "a/one")
    assert topic.keywords == ("error", "1213")


def test_bad_topic_id(tmp_path: Path) -> None:
    path = write(tmp_path, "a/Bad_Name.md", topic_text())
    with pytest.raises(HelpContentError):
        parse_topic(path, "a/Bad_Name")


def test_section_headings_inside_a_fence_are_not_headings() -> None:
    body = (
        "# T\n\n## What it is\nw\n## Using this view\n\n```\n## Not a heading\n```\n\n"
        "## DBA notes\n\ny\n"
    )
    sections = split_sections(body)
    assert "## Not a heading" in sections["Using this view"]


def test_split_front_matter_returns_body() -> None:
    data, body = split_front_matter("---\na: 1\n---\n# T\n")
    assert data == {"a": 1}
    assert body == "# T"


def test_reading_order_neighbours_position(tmp_path: Path) -> None:
    make_area(tmp_path, "second", order=20)
    make_area(tmp_path, "first", order=10)
    write(tmp_path, "second/x.md", topic_text(order=1))
    write(tmp_path, "first/b.md", topic_text(order=2))
    write(tmp_path, "first/a.md", topic_text(order=2))
    write(tmp_path, "first/c.md", topic_text(order=1))
    library = HelpLibrary(tmp_path)
    ids = [t.id for t in library.ordered()]
    # areas by order, topics by order then id
    assert ids == ["first/c", "first/a", "first/b", "second/x"]
    assert library.neighbours("first/c") == (None, library.topic("first/a"))
    assert library.neighbours("second/x")[1] is None
    assert library.neighbours("first/b")[0] == library.topic("first/a")
    assert library.position("first/a") == (2, 4)
    assert library.position("nope/none") == (0, 4)
    assert [a.id for a in library.areas] == ["first", "second"]
    assert [t.id for t in library.topics_in("first")] == ["first/c", "first/a", "first/b"]


def test_errors_are_kept_and_good_topics_still_load(tmp_path: Path) -> None:
    make_area(tmp_path, "a")
    write(tmp_path, "a/good.md", topic_text())
    write(tmp_path, "a/bad.md", "no front matter")
    library = HelpLibrary(tmp_path)
    assert library.topic("a/good") is not None
    assert library.topic("a/bad") is None
    assert "a/bad" in library.errors
    assert any("bad.md" in problem for problem in library.problems())


def test_a_topic_in_a_folder_without_an_area_file_is_an_error(tmp_path: Path) -> None:
    write(tmp_path, "lonely/x.md", topic_text())
    library = HelpLibrary(tmp_path)
    assert library.topic("lonely/x") is None
    assert "lonely/x" in library.errors


def test_bad_area_file_is_an_error(tmp_path: Path) -> None:
    write(tmp_path, "a/_area.yaml", "title: A\n")
    write(tmp_path, "a/x.md", topic_text())
    library = HelpLibrary(tmp_path)
    assert "a/_area" in library.errors
    assert library.topic("a/x") is None


def test_home_text_is_read(tmp_path: Path) -> None:
    write(tmp_path, "_home.md", "# Home\n\nHello\n")
    assert HelpLibrary(tmp_path).home_text.startswith("# Home")


def test_fallback_chain(tmp_path: Path) -> None:
    make_area(tmp_path, "adm")
    write(tmp_path, "adm/panel.md", topic_text(title="Panel"))
    write(
        tmp_path,
        "adm/tab.md",
        "---\nsummary: S.\norder: 2\nparent: adm/panel\n---\n# Tab\n\n"
        "## What it is\nw\n## Using this view\n\nx\n\n## DBA notes\n\ny\n",
    )
    library = HelpLibrary(tmp_path)
    # a missing topic: the declared hint first
    assert library.fallback("adm/missing", hint="adm/tab").id == "adm/tab"  # type: ignore[union-attr]
    # then the area panel
    assert library.fallback("adm/missing").id == "adm/panel"  # type: ignore[union-attr]
    # a hint that is missing follows to the area panel
    assert library.fallback("adm/missing", hint="adm/also-missing").id == "adm/panel"  # type: ignore[union-attr]
    # nothing in the area: the home page
    assert library.fallback("other/missing") is None


def test_changed_file_is_read_again(tmp_path: Path) -> None:
    make_area(tmp_path, "a")
    path = write(tmp_path, "a/x.md", topic_text(title="Old"))
    library = HelpLibrary(tmp_path)
    assert library.reload_if_changed() is False
    assert library.topic("a/x").title == "Old"  # type: ignore[union-attr]
    path.write_text(topic_text(title="New"), encoding="utf-8")
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000))
    assert library.reload_if_changed() is True
    assert library.topic("a/x").title == "New"  # type: ignore[union-attr]
    # a new file is noticed too
    write(tmp_path, "a/y.md", topic_text())
    assert library.reload_if_changed() is True
    assert library.topic("a/y") is not None


def test_problems_find_missing_links(tmp_path: Path) -> None:
    make_area(tmp_path, "a")
    write(
        tmp_path,
        "a/x.md",
        "---\nsummary: S.\norder: 1\nrelated: [a/nope]\nparent: a/gone\n---\n# T\n\n"
        "## What it is\nw\n## Using this view\n\nx\n\n## DBA notes\n\ny\n",
    )
    problems = HelpLibrary(tmp_path).problems()
    assert any("a/nope" in p for p in problems)
    assert any("a/gone" in p for p in problems)


def test_the_shipped_folder_loads() -> None:
    library = HelpLibrary()
    assert library.errors == {}
    assert library.topic("getting-started/first-steps") is not None
    assert library.home_text
