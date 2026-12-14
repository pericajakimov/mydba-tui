"""
Placeholders in help files: ``{keys}`` and ``{keys:all}``.

A key is never typed into a help file; the page shows the keys from the key map
(``ui/keymap.py``), so help cannot drift from the real bindings. ``{keys}`` alone on
a line becomes a table of the keys of the topic's ``keys`` group (front matter);
``{keys:all}`` becomes every key of the app, by area. Any other ``{word}`` outside a
code span or fence is an error, so a typo is found by the tests.
"""

from __future__ import annotations

import re

from mydba_tui.helpsys.topics import HelpContentError, Topic
from mydba_tui.ui import keymap

PLACEHOLDERS = ("{keys}", "{keys:all}")

# Scopes that work on every screen: not repeated in each topic's key table.
ALWAYS_SCOPES = ("app", "nav.back", "nav.exit", "nav.back.hidden")

_PLACEHOLDER_LIKE = re.compile(r"\{[A-Za-z_][A-Za-z_:]*\}")
_CODE_SPAN = re.compile(r"`[^`]*`")

_SCOPE_TITLES = {
    "app": "Everywhere",
    "home": "Home screen",
    "browser": "Object Browser",
    "administration": "Administration",
    "admin.table": "Administration, grids",
    "admin.live": "Administration, live views",
    "admin.pane": "Administration, text views",
    "admin.processlist": "Process List",
    "admin.transactions": "Transactions",
    "admin.locks": "Locks",
    "admin.innodb": "InnoDB Status",
    "admin.topqueries": "Performance, Top Queries",
    "monitoring": "Monitoring",
    "profiles": "Connection Profiles",
    "groups": "Profile groups",
    "dialog.cancel": "Dialogs",
    "dialog.close": "Detail windows",
    "copy": "Copy and save",
    "workspace": "SQL Workspace",
    "editor": "SQL editor",
    "help": "Help browser",
}


def _is_always(scope: str) -> bool:
    return scope in ALWAYS_SCOPES or scope.startswith("module.")


def _key_cell(row: keymap.KeyDef) -> str:
    return f"`{keymap.reference_key(row.key)}`"


def _table(rows: list[keymap.KeyDef]) -> str:
    lines = ["| Key | Action |", "|---|---|"]
    for row in rows:
        lines.append(f"| {_key_cell(row)} | {row.description.replace('|', '/')} |")
    return "\n".join(lines)


def keys_table(scope_group: str) -> str:
    """The key table of one ``SCREEN_SCOPES`` group (or one scope), without the keys that
    work everywhere."""
    if scope_group in keymap.SCREEN_SCOPES:
        found = keymap.scope_rows(scope_group)
    elif any(r.scope == scope_group for r in keymap.KEYMAP):
        found = keymap.rows(scope_group)
    else:
        raise ValueError(f"unknown key map group or scope '{scope_group}'")
    rows = [r for r in found if not _is_always(r.scope) and r.show and r.source == "app"]
    if not rows:
        return "_No keys of its own._"
    return _table(rows)


def all_keys() -> str:
    """Every key of the app, grouped by area, as Markdown (``### Area`` plus a table)."""
    scopes: list[str] = []
    for row in keymap.KEYMAP:
        if row.action and row.scope not in scopes:
            scopes.append(row.scope)
    parts: list[str] = []
    everywhere = [r for r in keymap.KEYMAP if r.action and _is_always(r.scope)]
    if everywhere:
        parts.append("### Everywhere\n\n" + _table(everywhere))
    for scope in scopes:
        if _is_always(scope) or scope in ("dialog.cancel.hidden", "stub.back"):
            continue
        rows = [r for r in keymap.KEYMAP if r.scope == scope and r.action and r.show]
        if rows:
            title = _SCOPE_TITLES.get(scope, scope)
            parts.append(f"### {title}\n\n" + _table(rows))
    return "\n\n".join(parts)


def always_line() -> str:
    """The one line at the end of every page: keys that work in every screen."""
    wanted = {
        "show_help": "help",
        "go_back": "back",
        "quit": "exit",
        "clear_messages": "dismiss messages",
    }
    found: dict[str, str] = {}
    for row in keymap.KEYMAP:
        if row.action in wanted and row.action not in found:
            found[row.action] = f"`{keymap.reference_key(row.key)}` {wanted[row.action]}"
    modules = [
        f"`{keymap.reference_key(r.key)}`"
        for r in keymap.KEYMAP
        if r.scope.startswith("module.") and r.action and r.key != "s"
    ]
    items = [found[a] for a in wanted if a in found]
    if modules:
        items.append(" ".join(modules) + " modules")
    return "**In the app:** " + " · ".join(items)


def expand(topic: Topic) -> str:
    """The topic body with its placeholders filled in (the text the page shows)."""
    out: list[str] = []
    fence: str | None = None
    for line in topic.body.split("\n"):
        stripped = line.strip()
        marker = line.lstrip()[:3]
        if fence is None and marker in ("```", "~~~"):
            fence = marker
            out.append(line)
            continue
        if fence is not None:
            out.append(line)
            if line.lstrip().startswith(fence):
                fence = None
            continue
        if stripped == "{keys}":
            if not topic.keys_scope:
                raise HelpContentError(
                    topic.path, "{keys} needs a 'keys: <group>' line in the front matter"
                )
            try:
                out.append(keys_table(topic.keys_scope))
            except ValueError as exc:
                raise HelpContentError(topic.path, str(exc)) from exc
            continue
        if stripped == "{keys:all}":
            out.append(all_keys())
            continue
        leftover = _PLACEHOLDER_LIKE.search(_CODE_SPAN.sub("", line))
        if leftover:
            raise HelpContentError(
                topic.path,
                f"unknown placeholder {leftover.group(0)} (known: {', '.join(PLACEHOLDERS)}); "
                "put literal braces in `code`",
            )
        out.append(line)
    return "\n".join(out)
