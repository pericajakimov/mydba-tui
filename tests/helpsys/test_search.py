"""Tests for the help search (``helpsys/search.py``)."""

from __future__ import annotations

import time
from pathlib import Path

from mydba_tui.helpsys.search import HelpIndex, parse_query, tokenize
from mydba_tui.helpsys.topics import HelpLibrary


def topic_file(
    title: str,
    using: str = "Nothing here.",
    dba: str = "Nothing here.",
    summary: str = "A topic.",
    order: int = 1,
    keywords: str = "",
) -> str:
    kw = f"keywords: [{keywords}]\n" if keywords else ""
    return (
        f"---\nsummary: {summary}\norder: {order}\n{kw}---\n# {title}\n\n"
        f"## What it is\n\nAbout.\n\n## Using this view\n\n{using}\n\n## DBA notes\n\n{dba}\n"
    )


def build(tmp_path: Path, files: dict[str, str]) -> tuple[HelpLibrary, HelpIndex]:
    (tmp_path / "a").mkdir(exist_ok=True)
    (tmp_path / "a" / "_area.yaml").write_text("title: A\norder: 1\nsummary: S.\n")
    for name, text in files.items():
        (tmp_path / "a" / f"{name}.md").write_text(text, encoding="utf-8")
    library = HelpLibrary(tmp_path)
    assert library.errors == {}
    return library, HelpIndex(library)


def test_tokenize_keeps_names_and_parts() -> None:
    tokens = tokenize("Set innodb_lock_wait_timeout=50")
    assert "innodb_lock_wait_timeout" in tokens
    assert {"innodb", "lock", "wait", "timeout"} <= set(tokens)


def test_parse_query() -> None:
    assert parse_query('lock "wait timeout" Blocking') == (["lock", "blocking"], ["wait timeout"])
    assert parse_query("   ") == ([], [])


def test_title_hit_ranks_above_body_hit(tmp_path: Path) -> None:
    _, index = build(
        tmp_path,
        {
            "body": topic_file("Other", using="About deadlock handling.", order=1),
            "title": topic_file("Deadlock", order=2),
        },
    )
    hits = index.search("deadlock")
    assert [h.topic.id for h in hits] == ["a/title", "a/body"]
    assert hits[0].score > hits[1].score


def test_every_word_is_required(tmp_path: Path) -> None:
    _, index = build(
        tmp_path,
        {
            "one": topic_file("One", using="kill session", order=1),
            "two": topic_file("Two", using="kill query and session", order=2),
            "three": topic_file("Three", using="only kill", order=3),
        },
    )
    assert {h.topic.id for h in index.search("kill session")} == {"a/one", "a/two"}
    assert index.search("kill session replica") == []


def test_prefix_and_case(tmp_path: Path) -> None:
    _, index = build(tmp_path, {"one": topic_file("Replication", order=1)})
    assert index.search("REPLIC")[0].topic.id == "a/one"
    assert index.search("lication") == []


def test_phrase(tmp_path: Path) -> None:
    _, index = build(
        tmp_path,
        {
            "one": topic_file("One", using="wait for the lock", order=1),
            "two": topic_file("Two", using="lock and wait", order=2),
        },
    )
    assert [h.topic.id for h in index.search('"wait for the"')] == ["a/one"]
    both = index.search("lock wait")
    assert {h.topic.id for h in both} == {"a/one", "a/two"}


def test_keywords_match_words_not_in_the_text(tmp_path: Path) -> None:
    _, index = build(tmp_path, {"one": topic_file("One", keywords="mutex, latch")})
    assert index.search("latch")[0].topic.id == "a/one"


def test_summary_and_heading_weigh_more_than_body(tmp_path: Path) -> None:
    _, index = build(
        tmp_path,
        {
            "body": topic_file("A", using="a plain mention of purge", order=1),
            "summary": topic_file("B", summary="How purge works.", order=2),
            "heading": topic_file("C", using="### Purge lag\n\ntext", order=3),
        },
    )
    ids = [h.topic.id for h in index.search("purge")]
    assert ids[-1] == "a/body"
    assert set(ids[:2]) == {"a/summary", "a/heading"}


def test_no_hit_and_empty_query(tmp_path: Path) -> None:
    _, index = build(tmp_path, {"one": topic_file("One")})
    assert index.search("zzzz") == []
    assert index.search("") == []


def test_snippet_and_heading(tmp_path: Path) -> None:
    long_line = "x " * 40 + "the semaphore wait is shown here " + "y " * 40
    _, index = build(tmp_path, {"one": topic_file("One", using=f"### Waits\n\n{long_line}")})
    hit = index.search("semaphore")[0]
    assert "semaphore" in hit.snippet
    assert len(hit.snippet) <= 70 + 6
    assert hit.heading is None or isinstance(hit.heading, str)
    assert hit.words == ("semaphore",)


def test_snippet_strips_markdown(tmp_path: Path) -> None:
    _, index = build(tmp_path, {"one": topic_file("One", using="- **Tip:** press `G` to copy")})
    assert index.search("copy")[0].snippet == "Tip: press G to copy"


def test_ties_keep_the_reading_order(tmp_path: Path) -> None:
    _, index = build(
        tmp_path,
        {
            "b": topic_file("Same", order=2),
            "a": topic_file("Same", order=1),
        },
    )
    assert [h.topic.id for h in index.search("same")] == ["a/a", "a/b"]


def test_limit(tmp_path: Path) -> None:
    files = {f"t{i:02d}": topic_file(f"Topic {i}", order=i) for i in range(10)}
    _, index = build(tmp_path, files)
    assert len(index.search("topic", limit=3)) == 3


def test_index_follows_the_library(tmp_path: Path) -> None:
    library, index = build(tmp_path, {"one": topic_file("One")})
    assert index.search("fresh") == []
    (tmp_path / "a" / "one.md").write_text(topic_file("Fresh"), encoding="utf-8")
    import os

    path = tmp_path / "a" / "one.md"
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000))
    assert library.reload_if_changed()
    assert index.search("fresh")[0].topic.id == "a/one"


def test_one_hundred_topics_are_fast(tmp_path: Path) -> None:
    files = {
        f"t{i:03d}": topic_file(
            f"Topic {i}",
            using="\n".join(f"- line {j} about locks and sessions" for j in range(40)),
            order=i,
        )
        for i in range(100)
    }
    library, _ = build(tmp_path, files)
    start = time.perf_counter()
    index = HelpIndex(library)
    index.search("locks sessions")
    assert time.perf_counter() - start < 1.0
