"""
Search over the help topics: a small in-memory index, no dependency.

Every word of a query must match (a word matches a token that starts with it; a
``"quoted phrase"`` matches as written, case-insensitive). A hit in the title, a
keyword or a heading weighs more than a hit in the body. The index is built from the
topic files when help is first opened and is never written to disk. About 100 small
files index in a few milliseconds, so the search runs on the UI thread.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from mydba_tui.helpsys.topics import HelpLibrary, Topic

W_TITLE = 10
W_KEYWORD = 6
W_HEADING = 5
W_SUMMARY = 4
W_BODY = 1
TITLE_ALL_BONUS = 5
EXTRA_BODY_MAX = 3
SNIPPET_WIDTH = 70

_TOKEN = re.compile(r"[a-z0-9_]+")
_QUERY = re.compile(r'"([^"]+)"|(\S+)')
_MARKUP = re.compile(r"[*`>#|]|^\s*[-+]\s+|^\s*\d+\.\s+|\[([^\]]*)\]\([^)]*\)")


def tokenize(text: str) -> list[str]:
    """Lower-case tokens; a name with ``_`` is one token and its parts are tokens too."""
    tokens: list[str] = []
    for token in _TOKEN.findall(text.lower()):
        tokens.append(token)
        if "_" in token:
            tokens.extend(part for part in token.split("_") if part)
    return tokens


def _plain(line: str) -> str:
    """A body line without Markdown marks, for snippets."""
    line = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", line)
    line = re.sub(r"[*`>|]", " ", line)
    line = re.sub(r"^\s*(?:[-+]|\d+\.)\s+", "", line)
    return " ".join(line.split())


@dataclass(frozen=True)
class Hit:
    """One search result."""

    topic: Topic
    score: float
    heading: str | None
    snippet: str
    words: tuple[str, ...]
    """The query words and phrases, for highlighting the page."""


@dataclass(frozen=True)
class _Line:
    text: str
    lower: str
    heading: str | None


@dataclass
class _Doc:
    topic: Topic
    title: list[str]
    keywords: list[str]
    headings: list[str]
    summary: list[str]
    body: list[str]
    title_text: str
    heading_text: str
    summary_text: str
    keyword_text: str
    body_text: str
    lines: list[_Line]


def _build_doc(topic: Topic) -> _Doc:
    lines: list[_Line] = []
    headings: list[str] = []
    body_tokens: list[str] = []
    in_fence = False
    current_heading: str | None = None
    for raw in topic.body.split("\n"):
        stripped = raw.strip()
        if stripped.startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if not stripped or (not in_fence and re.fullmatch(r"[|\-: ]+", stripped)):
            continue
        if not in_fence and stripped.startswith("#"):
            title = stripped.lstrip("#").strip()
            if stripped.startswith("##"):
                headings.append(title)
                current_heading = title
            continue
        text = _plain(raw) if not in_fence else " ".join(stripped.split())
        if not text:
            continue
        lines.append(_Line(text, text.lower(), current_heading))
        body_tokens.extend(tokenize(text))
    return _Doc(
        topic=topic,
        title=tokenize(topic.title),
        keywords=[t for k in topic.keywords for t in tokenize(k)],
        headings=[t for h in headings for t in tokenize(h)],
        summary=tokenize(topic.summary),
        body=body_tokens,
        title_text=" ".join(topic.title.lower().split()),
        heading_text=" ".join(h.lower() for h in headings),
        summary_text=" ".join(topic.summary.lower().split()),
        keyword_text=" ".join(k.lower() for k in topic.keywords),
        body_text=" ".join(line.lower for line in lines),
        lines=lines,
    )


def parse_query(query: str) -> tuple[list[str], list[str]]:
    """``(words, phrases)`` of a query; both lower-case."""
    words: list[str] = []
    phrases: list[str] = []
    for phrase, word in _QUERY.findall(query):
        if phrase:
            text = " ".join(phrase.lower().split())
            if text:
                phrases.append(text)
        else:
            for token in tokenize(word):
                words.append(token)
    return words, phrases


class HelpIndex:
    """The search index of one ``HelpLibrary``."""

    def __init__(self, library: HelpLibrary) -> None:
        self._library = library
        self._docs: list[_Doc] = []
        self._version = -1
        self.ensure_current()

    def ensure_current(self) -> bool:
        """Build the index again when the library read its files again."""
        if self._version == self._library.version:
            return False
        self._docs = [_build_doc(topic) for topic in self._library.ordered()]
        self._version = self._library.version
        return True

    @property
    def size(self) -> int:
        return len(self._docs)

    def search(self, query: str, limit: int = 30) -> list[Hit]:
        """Topics that match every word and phrase of ``query``, best first."""
        self.ensure_current()
        words, phrases = parse_query(query)
        if not words and not phrases:
            return []
        hits: list[tuple[float, int, Hit]] = []
        for rank, doc in enumerate(self._docs):
            score = self._score(doc, words, phrases)
            if score is None:
                continue
            heading, snippet = self._snippet(doc, words, phrases)
            hits.append(
                (
                    score,
                    rank,
                    Hit(doc.topic, score, heading, snippet, tuple(words) + tuple(phrases)),
                )
            )
        hits.sort(key=lambda item: (-item[0], item[1]))
        return [h for _, _, h in hits[:limit]]

    # --- Scoring ---

    @staticmethod
    def _starts(tokens: list[str], word: str) -> int:
        return sum(1 for t in tokens if t.startswith(word))

    def _score(self, doc: _Doc, words: list[str], phrases: list[str]) -> float | None:
        total = 0.0
        title_hits = 0
        for word in words:
            best = 0
            if self._starts(doc.title, word):
                best = W_TITLE
                title_hits += 1
            elif self._starts(doc.keywords, word):
                best = W_KEYWORD
            elif self._starts(doc.headings, word):
                best = W_HEADING
            elif self._starts(doc.summary, word):
                best = W_SUMMARY
            count = self._starts(doc.body, word)
            if count:
                best = max(best, W_BODY)
            if not best:
                return None
            total += best
            if count > 1:
                total += min(EXTRA_BODY_MAX, count - 1)
        for phrase in phrases:
            if phrase in doc.title_text:
                total += W_TITLE
            elif phrase in doc.heading_text:
                total += W_HEADING
            elif phrase in doc.summary_text:
                total += W_SUMMARY
            elif phrase in doc.keyword_text:
                total += W_KEYWORD
            elif phrase in doc.body_text:
                total += W_BODY
            else:
                return None
        if words and title_hits == len(words) and not phrases:
            total += TITLE_ALL_BONUS
        return total

    # --- Snippet ---

    @staticmethod
    def _snippet(doc: _Doc, words: list[str], phrases: list[str]) -> tuple[str | None, str]:
        needles = [phrases[0]] if phrases else []
        needles.extend(words[:1])
        for needle in needles:
            for line in doc.lines:
                at = line.lower.find(needle)
                if at >= 0:
                    return line.heading, _cut(line.text, at, len(needle))
        return None, doc.topic.summary


def _cut(text: str, at: int, length: int) -> str:
    """At most ``SNIPPET_WIDTH`` characters of ``text`` around the match."""
    if len(text) <= SNIPPET_WIDTH:
        return text
    start = max(0, min(at - SNIPPET_WIDTH // 3, len(text) - SNIPPET_WIDTH))
    end = start + SNIPPET_WIDTH
    cut = text[start:end].strip()
    return ("..." if start > 0 else "") + cut + ("..." if end < len(text) else "")
