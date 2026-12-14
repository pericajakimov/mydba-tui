"""
Help topics: the Markdown files under ``mydba_tui/help/`` and their order.

One topic is one file, ``help/<area>/<name>.md``; its id is ``<area>/<name>``. A file
has a small YAML front matter, a ``# Title`` line and exactly three sections:
``## What it is``, ``## Using this view`` and ``## DBA notes``. An area folder has an
``_area.yaml`` with its title, order and summary. See ``docs/25-help-content-guide.md``.

``HelpLibrary`` reads all files, keeps the good topics and the errors of the bad ones
(so one bad file never breaks the help), and gives the reading order. Pure Python, no
Textual import.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

HELP_DIR = Path(__file__).parent.parent / "help"

SECTION_ABOUT = "What it is"
SECTION_USING = "Using this view"
SECTION_DBA = "DBA notes"
SECTIONS = (SECTION_ABOUT, SECTION_USING, SECTION_DBA)

_FRONT_KEYS = {"summary", "order", "keywords", "related", "parent", "keys"}
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*/[a-z0-9][a-z0-9-]*$")
_AREA_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


class HelpContentError(ValueError):
    """A help file is not valid; the message names the file and what is wrong."""

    def __init__(self, path: Path | str, reason: str) -> None:
        super().__init__(f"{path}: {reason}")
        self.path = str(path)
        self.reason = reason


@dataclass(frozen=True)
class Area:
    """A group of topics (a folder under ``help/``)."""

    id: str
    title: str
    order: int
    summary: str


@dataclass(frozen=True)
class Topic:
    """One help page."""

    id: str
    area: str
    title: str
    summary: str
    order: int
    body: str
    """Markdown after the front matter, ``{keys}`` placeholders not filled yet."""
    path: Path
    keywords: tuple[str, ...] = ()
    related: tuple[str, ...] = ()
    parent: str | None = None
    keys_scope: str | None = None
    """A ``SCREEN_SCOPES`` group name for the ``{keys}`` placeholder."""

    def section(self, name: str) -> str:
        """The text of one section (without its heading)."""
        return split_sections(self.body, self.path)[name]


# --- Parsing -----------------------------------------------------------------


def split_front_matter(text: str, path: Path | str = "") -> tuple[dict[str, Any], str]:
    """Split a file into its YAML front matter (a dict) and the Markdown after it."""
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != "---":
        raise HelpContentError(path, "the file must start with a '---' front matter block")
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        raise HelpContentError(path, "the front matter block is not closed with '---'")
    try:
        data = yaml.safe_load("\n".join(lines[1:end])) or {}
    except yaml.YAMLError as exc:
        raise HelpContentError(
            path,
            f"the front matter is not valid YAML ({exc}); put a value that contains ': ' in quotes",
        ) from exc
    if not isinstance(data, dict):
        raise HelpContentError(path, "the front matter must be a list of 'key: value' lines")
    return data, "\n".join(lines[end + 1 :]).strip("\n")


def _fence_aware_lines(body: str) -> list[tuple[str, bool]]:
    """Each line with a flag: True when it is outside a code fence."""
    result: list[tuple[str, bool]] = []
    fence: str | None = None
    for line in body.split("\n"):
        stripped = line.lstrip()
        marker = stripped[:3]
        if fence is None and marker in ("```", "~~~"):
            fence = marker
            result.append((line, False))
            continue
        if fence is not None:
            result.append((line, False))
            if stripped.startswith(fence):
                fence = None
            continue
        result.append((line, True))
    return result


def split_sections(body: str, path: Path | str = "") -> dict[str, str]:
    """The three sections of a topic body, by name (text after the ``## `` heading).

    Raises ``HelpContentError`` when the level-2 headings are not exactly
    ``What it is``, ``Using this view``, ``DBA notes`` (in that order), or a section is empty.
    """
    sections: dict[str, list[str]] = {}
    names: list[str] = []
    current: list[str] | None = None
    for line, outside in _fence_aware_lines(body):
        if outside and line.startswith("## "):
            name = line[3:].strip()
            names.append(name)
            current = sections.setdefault(name, [])
            continue
        if current is not None:
            current.append(line)
    if tuple(names) != SECTIONS:
        raise HelpContentError(
            path,
            "the level-2 headings must be exactly "
            + ", then ".join(f"'## {name}'" for name in SECTIONS)
            + f" (found: {', '.join(names) or 'none'}); use ### inside a section",
        )
    result = {name: "\n".join(lines).strip("\n") for name, lines in sections.items()}
    for name, text in result.items():
        if not text.strip():
            raise HelpContentError(path, f"the section '## {name}' is empty")
    return result


def _title_of(body: str, path: Path | str) -> str:
    for line, outside in _fence_aware_lines(body):
        if not outside:
            continue
        if line.strip() == "":
            continue
        if line.startswith("# "):
            title = line[2:].strip()
            if title:
                return title
        break
    raise HelpContentError(path, "the first line after the front matter must be '# Title'")


def _string_list(value: Any, key: str, path: Path | str) -> tuple[str, ...]:
    """A list of words; a bare number in the list (``1213``) counts as a word."""
    if value is None:
        return ()
    if not isinstance(value, list) or not all(
        isinstance(v, str | int | float) and not isinstance(v, bool) for v in value
    ):
        raise HelpContentError(path, f"'{key}' must be a list of words")
    return tuple(str(v).strip() for v in value if str(v).strip())


def parse_topic(path: Path, topic_id: str, text: str | None = None) -> Topic:
    """Read one topic file; raise ``HelpContentError`` when it is not valid."""
    if not _ID_RE.match(topic_id):
        raise HelpContentError(path, f"'{topic_id}' is not a valid topic id (area/name, a-z 0-9 -)")
    raw = path.read_text(encoding="utf-8") if text is None else text
    front, body = split_front_matter(raw, path)
    unknown = sorted(set(front) - _FRONT_KEYS)
    if unknown:
        raise HelpContentError(
            path,
            f"unknown front matter key(s): {', '.join(unknown)} (known: "
            f"{', '.join(sorted(_FRONT_KEYS))})",
        )
    summary = front.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        raise HelpContentError(path, "'summary' is required (one line)")
    if "\n" in summary.strip():
        raise HelpContentError(path, "'summary' must be one line")
    order = front.get("order")
    if not isinstance(order, int) or isinstance(order, bool):
        raise HelpContentError(path, "'order' is required and must be a whole number")
    parent = front.get("parent")
    if parent is not None and not isinstance(parent, str):
        raise HelpContentError(path, "'parent' must be a topic id")
    keys_scope = front.get("keys")
    if keys_scope is not None and not isinstance(keys_scope, str):
        raise HelpContentError(path, "'keys' must be a key map group name")
    title = _title_of(body, path)
    split_sections(body, path)  # checks the three sections
    return Topic(
        id=topic_id,
        area=topic_id.split("/", 1)[0],
        title=title,
        summary=summary.strip(),
        order=order,
        body=body,
        path=path,
        keywords=_string_list(front.get("keywords"), "keywords", path),
        related=_string_list(front.get("related"), "related", path),
        parent=parent,
        keys_scope=keys_scope,
    )


def parse_area(path: Path, area_id: str) -> Area:
    """Read an ``_area.yaml`` file."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise HelpContentError(path, f"not valid YAML ({exc})") from exc
    if not isinstance(data, dict) or set(data) - {"title", "order", "summary"}:
        raise HelpContentError(path, "only 'title', 'order' and 'summary' are allowed")
    title, order, summary = data.get("title"), data.get("order"), data.get("summary")
    if not isinstance(title, str) or not title.strip():
        raise HelpContentError(path, "'title' is required")
    if not isinstance(order, int) or isinstance(order, bool):
        raise HelpContentError(path, "'order' is required and must be a whole number")
    if not isinstance(summary, str) or not summary.strip():
        raise HelpContentError(path, "'summary' is required (one line)")
    return Area(area_id, title.strip(), order, summary.strip())


# --- The library -------------------------------------------------------------


@dataclass
class HelpLibrary:
    """All topics of a help folder, in reading order."""

    root: Path = field(default_factory=lambda: HELP_DIR)
    areas: tuple[Area, ...] = ()
    errors: dict[str, HelpContentError] = field(default_factory=dict)
    """Bad topic files by topic id (a bad ``_area.yaml`` is under ``<area>/_area``)."""
    home_text: str = ""
    _topics: dict[str, Topic] = field(default_factory=dict)
    _ordered: tuple[Topic, ...] = ()
    _stamp: tuple[tuple[str, int], ...] = ()
    version: int = 0
    """Grows every time the files are read again (the search index follows it)."""

    def __post_init__(self) -> None:
        self.load()

    # --- Loading ---

    def _files(self) -> list[Path]:
        if not self.root.is_dir():
            return []
        return sorted(
            p for p in self.root.rglob("*") if p.is_file() and p.suffix in (".md", ".yaml")
        )

    def _make_stamp(self) -> tuple[tuple[str, int], ...]:
        stamp = []
        for path in self._files():
            try:
                stamp.append((str(path), path.stat().st_mtime_ns))
            except OSError:
                continue
        return tuple(stamp)

    def load(self) -> None:
        """Read every file again."""
        self.errors = {}
        topics: dict[str, Topic] = {}
        areas: dict[str, Area] = {}
        self.home_text = ""
        for path in self._files():
            rel = path.relative_to(self.root)
            if rel.parts == ("_home.md",):
                self.home_text = path.read_text(encoding="utf-8").strip()
                continue
            if len(rel.parts) != 2:
                self.errors[rel.as_posix()] = HelpContentError(
                    path, "help files go in help/<area>/<topic>.md"
                )
                continue
            area_id, name = rel.parts
            if name == "_area.yaml":
                try:
                    areas[area_id] = parse_area(path, area_id)
                except HelpContentError as exc:
                    self.errors[f"{area_id}/_area"] = exc
                continue
            if path.suffix != ".md":
                self.errors[rel.as_posix()] = HelpContentError(path, "unknown file type")
                continue
            topic_id = f"{area_id}/{path.stem}"
            try:
                topics[topic_id] = parse_topic(path, topic_id)
            except HelpContentError as exc:
                self.errors[topic_id] = exc
        for topic in list(topics.values()):
            if topic.area not in areas:
                self.errors[topic.id] = HelpContentError(
                    topic.path, f"the area '{topic.area}' has no valid _area.yaml"
                )
                del topics[topic.id]
        self._topics = topics
        self.areas = tuple(sorted(areas.values(), key=lambda a: (a.order, a.id)))
        area_rank = {a.id: i for i, a in enumerate(self.areas)}
        self._ordered = tuple(
            sorted(topics.values(), key=lambda t: (area_rank[t.area], t.order, t.id))
        )
        self._stamp = self._make_stamp()
        self.version += 1

    def reload_if_changed(self) -> bool:
        """Read the files again when any file was added, removed or changed."""
        if self._make_stamp() == self._stamp:
            return False
        self.load()
        return True

    # --- Reading ---

    def topic(self, topic_id: str) -> Topic | None:
        return self._topics.get(topic_id)

    def ordered(self) -> tuple[Topic, ...]:
        """All topics in the reading order."""
        return self._ordered

    def area(self, area_id: str) -> Area | None:
        return next((a for a in self.areas if a.id == area_id), None)

    def topics_in(self, area_id: str) -> tuple[Topic, ...]:
        return tuple(t for t in self._ordered if t.area == area_id)

    def neighbours(self, topic_id: str) -> tuple[Topic | None, Topic | None]:
        """The previous and the next topic in the reading order."""
        for i, topic in enumerate(self._ordered):
            if topic.id == topic_id:
                before = self._ordered[i - 1] if i > 0 else None
                after = self._ordered[i + 1] if i + 1 < len(self._ordered) else None
                return before, after
        return None, None

    def position(self, topic_id: str) -> tuple[int, int]:
        """``(n, N)``: the place of the topic in the reading order (0 when unknown)."""
        for i, topic in enumerate(self._ordered):
            if topic.id == topic_id:
                return i + 1, len(self._ordered)
        return 0, len(self._ordered)

    def fallback(self, topic_id: str, hint: str | None = None) -> Topic | None:
        """The nearest topic that exists when ``topic_id`` has no file.

        Order: the ``hint`` (a view's declared fallback) and its ``parent`` chain,
        then ``<area>/panel``. ``None`` means the home page.
        """
        candidates: list[str] = []
        if hint:
            candidates.append(hint)
        candidates.append(f"{topic_id.split('/', 1)[0]}/panel")
        for candidate in candidates:
            seen: set[str] = set()
            current: str | None = candidate
            while current and current not in seen:
                seen.add(current)
                found = self._topics.get(current)
                if found is not None and current != topic_id:
                    return found
                current = found.parent if found is not None else None
        return None

    # --- Checks (used by the tests) ---

    def problems(self) -> list[str]:
        """Everything wrong with the content: file errors, bad links."""
        found = [str(e) for e in self.errors.values()]
        for topic in self._ordered:
            for ref in topic.related:
                if ref not in self._topics:
                    found.append(f"{topic.path}: related topic '{ref}' does not exist")
            if topic.parent is not None and topic.parent not in self._topics:
                found.append(f"{topic.path}: parent topic '{topic.parent}' does not exist")
        return found
