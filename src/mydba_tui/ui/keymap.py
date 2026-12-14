"""
The key table: every key the app binds, in one place.

Screens build their ``BINDINGS`` from this table (``bindings("workspace")``),
the footer and the key reference (``docs/23-key-reference.md``) are checked
against it, and the tests find clashes with it. A new key is added here first.

Rules the table keeps (``docs/17-decision-log.md``, MDBA-0033):

1. A key with a standard meaning (``Ctrl+Z``, ``Tab``, arrows, ...) is never
   taken for something else (``PROTECTED_KEYS``).
2. Keys must work in any terminal: no ``Ctrl+Shift+``, ``Shift+F``, ``Alt+``
   keys and no ``Ctrl+Tab``.
3. Letter keys work in both cases: a letter row makes a shown binding and a
   hidden upper case twin.

This module must not import ``mydba_tui.logging`` or ``mydba_tui.config``
(import cycle, see the project notes).
"""

from __future__ import annotations

from dataclasses import dataclass

from textual.binding import Binding, BindingType

# --- Rows -------------------------------------------------------------------


@dataclass(frozen=True)
class KeyDef:
    """One key of the app (or one key documented only)."""

    scope: str
    """Group of keys that are active together (see ``SCREEN_SCOPES``)."""
    key: str
    """Textual key name: ``f5``, ``ctrl+s``, ``k``, ``slash``, ``shift+up``."""
    action: str
    """Action name; empty for a key that is documented but not bound."""
    label: str
    """Short footer label (``Run``)."""
    description: str
    """One line for the key reference."""
    display: str = ""
    """Footer key text; empty means derived from ``key`` (``footer_key``)."""
    show: bool = True
    """Shown in the footer."""
    priority: bool = False
    """Bound with ``priority=True`` (works whichever widget has focus)."""
    footer_priority: int = 1
    """0 = never dropped from a full footer; a higher number is dropped first."""
    source: str = "app"
    """``app`` (bound by the app), or ``reserved`` (kept free on purpose)."""

    @property
    def footer_text(self) -> str:
        """The key as written in the footer."""
        return self.display or footer_key(self.key)


_KEY_NAMES = {
    "escape": "Esc",
    "enter": "Enter",
    "space": "Space",
    "slash": "/",
    "tab": "Tab",
    "backspace": "Backspace",
    "delete": "Delete",
    "home": "Home",
    "end": "End",
    "pageup": "PgUp",
    "pagedown": "PgDn",
    "up": "Up",
    "down": "Down",
    "left": "Left",
    "right": "Right",
    "super": "Cmd",
    "left_square_bracket": "[",
    "right_square_bracket": "]",
}


def reference_key(key: str) -> str:
    """Write a Textual key name the way the key reference does (``Ctrl+Shift+Left``)."""
    parts = []
    for part in key.split("+"):
        if part in _KEY_NAMES:
            parts.append(_KEY_NAMES[part])
        elif part in ("ctrl", "shift", "alt"):
            parts.append(part.capitalize())
        elif len(part) == 1:
            parts.append(part.upper())
        elif part.startswith("f") and part[1:].isdigit():
            parts.append(part.upper())
        else:
            parts.append(part.capitalize())
    return "+".join(parts)


def footer_key(key: str) -> str:
    """Write a key short for the footer (``^S``, ``F5``, ``K``)."""
    shown = reference_key(key)
    if shown.startswith("Ctrl+"):
        return "^" + shown[5:]
    return shown


def _row(scope: str, key: str, action: str, label: str, description: str, **kw: object) -> KeyDef:
    return KeyDef(scope, key, action, label, description, **kw)  # type: ignore[arg-type]


# Scope names. ``module.<name>`` holds the key that goes to that module, so a
# screen lists the modules it can go to (not its own).
KEYMAP: tuple[KeyDef, ...] = (
    # --- Every screen (bound on the app) ---
    _row(
        "app",
        "f1",
        "show_help",
        "Help",
        "Help for the current screen and the part that has focus (opens the help browser)",
        priority=True,
        footer_priority=0,
    ),
    _row(
        "app",
        "ctrl+n",
        "clear_messages",
        "Dismiss Messages",
        "Dismiss all messages on screen (shown only while there are messages)",
        priority=True,
    ),
    # --- Leaving a screen ---
    _row("nav.back", "escape", "go_back", "Back", "Back to the previous screen", footer_priority=0),
    _row("nav.exit", "f10", "quit", "Exit", "Exit the application", footer_priority=0),
    # --- Modules: the same letter goes to the same module everywhere ---
    _row("module.browser", "b", "goto_browser", "Browser", "Go to the Object Browser"),
    _row(
        "module.administration",
        "a",
        "goto_administration",
        "Admin",
        "Go to Administration",
    ),
    _row("module.monitoring", "m", "goto_monitoring", "Monitor", "Go to Monitoring"),
    _row("module.workspace", "w", "goto_workspace", "Workspace", "Go to the SQL Workspace"),
    _row(
        "module.connections",
        "c",
        "goto_connections",
        "Connect",
        "Go to Connections (profiles)",
    ),
    _row(
        "module.settings",
        "s",
        "",
        "Settings",
        "Reserved for the Settings module (not bound yet)",
        show=False,
        source="reserved",
    ),
    # --- Home (before connecting) ---
    _row("home", "c", "open_profiles", "Connections", "Open the connection profiles"),
    # --- Object Browser ---
    _row("browser", "r", "refresh", "Refresh", "Reload the schema list and the dependency graph"),
    _row("browser", "x", "reconnect", "Reconnect", "Reconnect to the current profile"),
    _row("browser", "f4", "switch_focus", "Focus", "Switch focus between the tree and the content"),
    # --- Administration screen ---
    _row("administration", "x", "reconnect", "Reconnect", "Reconnect to the current profile"),
    # --- Administration views ---
    _row(
        "admin.table",
        "r",
        "refresh",
        "Refresh",
        "Reload the data of this tab",
        priority=True,
    ),
    _row("admin.table", "slash", "filter", "Filter", "Filter the rows (Esc clears the filter)"),
    _row("admin.live", "l", "toggle_live", "Live", "Turn live refresh on or off"),
    _row("admin.live", "i", "cycle_interval", "Interval", "Cycle the live refresh interval"),
    _row(
        "admin.pane",
        "r",
        "refresh",
        "Refresh",
        "Reload the data of this tab",
        priority=True,
    ),
    _row("admin.pane", "l", "toggle_live", "Live", "Turn live refresh on or off"),
    _row("admin.pane", "i", "cycle_interval", "Interval", "Cycle the live refresh interval"),
    _row(
        "admin.processlist",
        "h",
        "toggle_sleeping",
        "Hide Sleeping",
        "Hide or show sleeping sessions",
    ),
    _row(
        "admin.processlist",
        "k",
        "kill_connection",
        "Kill Conn",
        "Kill the selected connection (asks first)",
    ),
    _row(
        "admin.processlist",
        "q",
        "kill_query",
        "Kill Query",
        "Kill the running query of the selected session, keep the connection (asks first)",
    ),
    _row(
        "admin.processlist",
        "t",
        "open_in_workspace",
        "To Workspace",
        "Send the selected session's query to the SQL Workspace",
    ),
    _row(
        "admin.transactions",
        "k",
        "kill_connection",
        "Kill Conn",
        "Kill the connection of the selected transaction (asks first)",
    ),
    _row(
        "admin.transactions",
        "t",
        "open_in_workspace",
        "To Workspace",
        "Send the selected transaction's query to the SQL Workspace",
    ),
    _row(
        "admin.locks",
        "k",
        "kill_blocker",
        "Kill Blocker",
        "Kill the blocking connection of the selected wait (asks first)",
    ),
    _row(
        "admin.innodb",
        "d",
        "show_deadlock",
        "Deadlock",
        "Show the latest detected deadlock",
    ),
    _row(
        "admin.innodb",
        "enter",
        "show_deadlock",
        "Deadlock",
        "Show the latest detected deadlock",
        show=False,
    ),
    _row(
        "admin.innodb",
        "t",
        "open_in_workspace",
        "To Workspace",
        "Send the deadlock's statements to the SQL Workspace",
    ),
    _row(
        "admin.topqueries",
        "t",
        "open_in_workspace",
        "To Workspace",
        "Send the selected statement to the SQL Workspace",
    ),
    # --- Monitoring ---
    _row(
        "monitoring",
        "r",
        "refresh",
        "Refresh",
        "Reload the data of this tab",
        priority=True,
    ),
    _row("monitoring", "l", "toggle_live", "Live", "Turn live refresh on or off"),
    _row("monitoring", "i", "cycle_interval", "Interval", "Cycle the live refresh interval"),
    _row("monitoring", "x", "reconnect", "Reconnect", "Reconnect to the current profile"),
    # --- Connection profiles and groups ---
    _row("profiles", "a", "add_profile", "Add", "Add a connection profile"),
    _row("profiles", "e", "edit_profile", "Edit", "Edit the selected profile"),
    _row("profiles", "d", "delete_profile", "Delete", "Delete the selected profile (asks first)"),
    _row("profiles", "c", "copy_profile", "Copy", "Copy the selected profile"),
    _row("profiles", "g", "manage_groups", "Groups", "Manage the profile groups"),
    _row("groups", "a", "add_group", "Add", "Add a group"),
    _row("groups", "e", "edit_group", "Edit", "Edit the selected group"),
    _row("groups", "d", "delete_group", "Delete", "Delete the selected group (asks first)"),
    _row("groups", "shift+up", "move_up", "Move up", "Move the selected group up"),
    _row("groups", "shift+down", "move_down", "Move down", "Move the selected group down"),
    # --- Dialogs and detail views ---
    _row("dialog.cancel", "escape", "cancel", "Cancel", "Close the dialog without acting"),
    _row(
        "dialog.cancel.hidden",
        "escape",
        "cancel",
        "Cancel",
        "Close the dialog without acting",
        show=False,
    ),
    _row("dialog.close", "escape", "close", "Close", "Close this view"),
    _row("stub.back", "escape", "app.pop_screen", "Back", "Back to the previous screen"),
    # --- Copying: what is shown goes to the clipboard, or to a file ---
    _row(
        "copy",
        "g",
        "copy_view",
        "Copy",
        "Copy what is shown to the clipboard (the selected row, or the whole view)",
    ),
    _row(
        "copy",
        "f",
        "save_view",
        "Save copy",
        "Save what is shown to a file (the same text G copies)",
        footer_priority=3,
    ),
    # --- The help browser (F1): topics, history, search ---
    _row(
        "help",
        "ctrl+f",
        "focus_search",
        "Search",
        "Search all help topics (type, then Up and Down, Enter opens)",
        priority=True,
        footer_priority=1,
    ),
    _row(
        "help",
        "slash",
        "focus_search",
        "Search",
        "Search all help topics (same as Ctrl+F)",
        show=False,
    ),
    _row("help", "n", "next_topic", "Next", "Next topic in the reading order", footer_priority=1),
    _row(
        "help",
        "p",
        "previous_topic",
        "Prev",
        "Previous topic in the reading order",
        footer_priority=1,
    ),
    _row(
        "help",
        "left_square_bracket",
        "history_back",
        "Back",
        "Back to the topic you read before",
        footer_priority=2,
    ),
    _row(
        "help",
        "right_square_bracket",
        "history_forward",
        "Forward",
        "Forward again, after going back",
        footer_priority=2,
    ),
    _row("help", "h", "help_home", "Home", "The home page: all topics by area", footer_priority=2),
    _row(
        "help",
        "l",
        "topic_list",
        "Topics",
        "Go to the list of topics (on a narrow terminal, show it)",
        footer_priority=2,
    ),
    _row(
        "help",
        "c",
        "page_contents",
        "On page",
        "Jump to a heading of this page",
        footer_priority=3,
    ),
    _row(
        "help",
        "r",
        "related_topics",
        "Related",
        "Go to the related topics at the end of the page",
        footer_priority=3,
    ),
    _row(
        "help",
        "m",
        "next_match",
        "Next match",
        "Jump to the next place where the search words are on this page",
        footer_priority=3,
    ),
    # --- SQL Workspace (every key works whichever panel has focus) ---
    _row(
        "workspace",
        "f2",
        "more_actions",
        "Menu",
        "More actions: export, clear, row limit, save log, reconnect, go to a module",
        priority=True,
    ),
    _row(
        "workspace",
        "f3",
        "format_sql",
        "Format",
        "Format the selected SQL, or all of it when nothing is selected",
        priority=True,
    ),
    _row(
        "workspace",
        "f4",
        "switch_focus",
        "Focus",
        "Switch focus between the editor and the results (restores the split view)",
        priority=True,
    ),
    _row(
        "workspace",
        "f5",
        "execute",
        "Run",
        "Run the selected SQL, or all of it when nothing is selected",
        priority=True,
    ),
    _row(
        "workspace",
        "f6",
        "explain_menu",
        "Explain",
        "Explain menu: tree, JSON or analyze",
        priority=True,
    ),
    _row(
        "workspace",
        "f7",
        "view_editor",
        "Editor",
        "Editor full screen; press again to restore",
        priority=True,
    ),
    _row(
        "workspace",
        "f8",
        "view_results",
        "Results",
        "Results full screen; press again to restore",
        priority=True,
    ),
    _row(
        "workspace",
        "f9",
        "cancel_statement",
        "Cancel",
        "Cancel the running statement",
        priority=True,
    ),
    _row(
        "workspace",
        "f10",
        "quit",
        "Exit",
        "Exit the application",
        priority=True,
        footer_priority=0,
    ),
    _row(
        "workspace",
        "ctrl+s",
        "save_file",
        "Save SQL",
        "Save the editor contents to a SQL file (the SQL, whichever part has focus)",
        priority=True,
        footer_priority=2,
    ),
    _row(
        "workspace",
        "ctrl+g",
        "copy_here",
        "Copy",
        "Copy the SQL (the selection, or all of it); in the editor, where G types a letter",
        priority=True,
        footer_priority=2,
    ),
    _row(
        "workspace",
        "ctrl+o",
        "load_file",
        "Open",
        "Open a SQL file into the editor",
        priority=True,
        footer_priority=3,
    ),
    _row(
        "workspace",
        "escape",
        "go_back",
        "Back",
        "Back to the Object Browser (first closes the autocomplete popup)",
        footer_priority=0,
    ),
    # --- The SQL editor ---
    _row(
        "editor",
        "ctrl+a",
        "select_everything",
        "Select All",
        "Select all text in the editor",
        show=False,
    ),
)


# Scopes that are active together on one screen (or one tab of a screen). The
# tests use this to find two rows with the same key on one screen.
_MODULES = (
    "module.browser",
    "module.administration",
    "module.monitoring",
    "module.workspace",
    "module.connections",
)


def _others(*own: str) -> tuple[str, ...]:
    return tuple(m for m in _MODULES if m != f"module.{own[0]}")


_ADMIN_BASE = (
    "app",
    "administration",
    "nav.back",
    "nav.exit",
    "copy",
    *_others("administration"),
)

SCREEN_SCOPES: dict[str, tuple[str, ...]] = {
    "home": ("app", "home", "nav.exit"),
    "browser": ("app", "browser", "nav.exit", "copy", *_others("browser")),
    "administration:table": (*_ADMIN_BASE, "admin.table"),
    "administration:processlist": (
        *_ADMIN_BASE,
        "admin.table",
        "admin.live",
        "admin.processlist",
    ),
    "administration:connections": (*_ADMIN_BASE, "admin.table", "admin.live"),
    "administration:transactions": (
        *_ADMIN_BASE,
        "admin.table",
        "admin.live",
        "admin.transactions",
    ),
    "administration:locks": (*_ADMIN_BASE, "admin.table", "admin.live", "admin.locks"),
    "administration:replication": (*_ADMIN_BASE, "admin.pane"),
    "administration:innodb": (*_ADMIN_BASE, "admin.pane", "admin.innodb"),
    "administration:topqueries": (*_ADMIN_BASE, "admin.table", "admin.topqueries"),
    "monitoring": (
        "app",
        "monitoring",
        "nav.back",
        "nav.exit",
        *_others("monitoring"),
    ),
    "workspace": ("app", "workspace", "editor", "copy"),
    "dialog:detail": ("app", "dialog.close", "copy"),
    "profiles": ("app", "profiles", "nav.back", "nav.exit"),
    "groups": ("app", "groups", "dialog.close"),
    "help": ("app", "help", "dialog.close", "nav.exit", "copy"),
}


# Keys with a standard meaning. A row may use one only for the listed actions
# (the standard meaning); an empty tuple means no row may use it at all.
PROTECTED_KEYS: dict[str, tuple[str, ...]] = {
    "ctrl+z": (),
    "ctrl+y": (),
    "ctrl+x": (),
    "ctrl+c": (),
    "ctrl+v": (),
    "ctrl+a": ("select_everything",),
    "ctrl+q": (),
    "ctrl+p": (),
    "tab": (),
    "shift+tab": (),
    "enter": ("show_deadlock",),
    "escape": ("go_back", "cancel", "close", "app.pop_screen"),
    "up": (),
    "down": (),
    "left": (),
    "right": (),
    "home": (),
    "end": (),
    "pageup": (),
    "pagedown": (),
}

# Key forms that are not delivered the same way by every terminal.
FORBIDDEN_KEY_PARTS: tuple[str, ...] = ("ctrl+shift+", "alt+", "ctrl+tab")


def is_forbidden_key(key: str) -> bool:
    """True for a key some terminals never deliver (``Shift+F5``, ``Ctrl+Shift+X``)."""
    if any(part in key for part in FORBIDDEN_KEY_PARTS):
        return True
    return key.startswith("shift+f") and key[7:].isdigit()


# --- Building bindings ---------------------------------------------------------


def rows(*scopes: str) -> list[KeyDef]:
    """The bound rows of these scopes, in table order."""
    wanted = set(scopes)
    return [r for r in KEYMAP if r.scope in wanted and r.action]


def bindings(*scopes: str) -> list[BindingType]:
    """Build ``Binding`` objects for the rows of these scopes.

    A single letter key makes two bindings, so Caps Lock never changes what a
    key does: the shown one (lower case, ``key_display`` upper case) and an
    upper case twin that is hidden from the footer.
    """
    built: list[BindingType] = []
    for r in rows(*scopes):
        key = r.key
        if len(key) == 1 and key.isalpha():
            built.append(
                Binding(
                    key.lower(),
                    r.action,
                    r.label,
                    show=r.show,
                    key_display=key.upper(),
                    priority=r.priority,
                )
            )
            built.append(Binding(key.upper(), r.action, r.label, show=False, priority=r.priority))
        else:
            built.append(
                Binding(
                    key,
                    r.action,
                    r.label,
                    show=r.show,
                    key_display=r.footer_text,
                    priority=r.priority,
                )
            )
    return built


def screen_bindings(group: str) -> list[BindingType]:
    """``BINDINGS`` for a screen: the rows of its ``SCREEN_SCOPES`` group.

    The ``app`` scope (bound on the app) and the ``editor`` scope (bound on the
    text area) are left out.
    """
    return bindings(*(s for s in SCREEN_SCOPES[group] if s not in ("app", "editor")))


def scope_rows(scope_group: str) -> list[KeyDef]:
    """The rows active together for one entry of ``SCREEN_SCOPES``."""
    return rows(*SCREEN_SCOPES[scope_group])


# --- Textual's own keys ------------------------------------------------------------


def _expand(binding: Binding) -> list[str]:
    return [k.strip() for k in binding.key.split(",") if k.strip()]


def textual_keys() -> dict[str, list[tuple[str, str]]]:
    """Textual's own keys by area, read from Textual's classes: ``(key, description)``.

    Read from the installed Textual, so the key reference can be checked against
    it and an upgrade that changes a key is noticed. The ``editor`` list leaves
    out the keys the app switches off (``F6``, ``F7``) or takes (``Ctrl+A``).
    """
    from textual.app import App
    from textual.containers import ScrollableContainer
    from textual.screen import Screen
    from textual.widgets import DataTable, Input, ListView, OptionList, Select, Tabs, TextArea, Tree

    sources: dict[str, list[type]] = {
        "global": [App, Screen],
        "editor": [TextArea],
        "input": [Input],
        "grid": [DataTable],
        "tree": [Tree],
        "tabs": [Tabs],
        "list": [ListView, OptionList],
        "select": [Select],
        "scroll": [ScrollableContainer],
    }
    removed_in_editor = {"f6", "f7"}
    result: dict[str, list[tuple[str, str]]] = {}
    for area, classes in sources.items():
        found: dict[str, str] = {}
        for cls in classes:
            for item in cls.__dict__.get("BINDINGS", []):
                if not isinstance(item, Binding):
                    continue
                for key in _expand(item):
                    if area == "editor" and key in removed_in_editor | {"ctrl+a"}:
                        continue
                    found.setdefault(key, item.description or item.action)
        if area == "global":
            found.setdefault(App.COMMAND_PALETTE_BINDING, "Command palette")
        result[area] = sorted(found.items())
    return result
