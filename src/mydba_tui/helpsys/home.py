"""The home page of the help: ``help/_home.md`` and a listing of every topic by area."""

from __future__ import annotations

from mydba_tui.helpsys.topics import HelpLibrary

_DEFAULT_INTRO = "# mydba help\n\nPick a topic on the left, or search with **Ctrl+F**."


def home_markdown(library: HelpLibrary) -> str:
    """Markdown for the home page: the intro, then each area with its topics.

    Every topic is a link (the mouse opens it) with its one-line summary.
    """
    parts = [library.home_text or _DEFAULT_INTRO]
    for area in library.areas:
        topics = library.topics_in(area.id)
        if not topics:
            continue
        lines = [f"## {area.title}", "", f"{area.summary}", ""]
        for topic in topics:
            lines.append(f"- [**{topic.title}**]({topic.id}): {topic.summary}")
        parts.append("\n".join(lines))
    return "\n\n".join(parts) + "\n"
