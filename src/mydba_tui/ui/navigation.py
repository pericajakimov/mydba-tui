"""
Module keys: the same letter goes to the same module from every module.

``B`` Object Browser, ``A`` Administration, ``M`` Monitoring, ``W`` SQL
Workspace, ``C`` Connections (``S`` is kept for Settings). The Object Browser
is the base screen of a connected session; each module sits on top of it. A hop
never stacks modules, so ``Esc`` from any module goes to the Object Browser in
one step. A module that is left keeps its state (the screens are installed by
name and survive a pop), as they do with ``Esc`` today.

The one exception to "one module above the Browser" is the Workspace pushed
over Administration by ``T`` (to send a query): ``Esc`` there returns to the
screen that sent the query, and a later hop pops it first.
"""

from __future__ import annotations

from typing import Any

# Module name -> installed screen name (``None``: the Object Browser, the base).
MODULES: dict[str, str | None] = {
    "browser": None,
    "administration": "administration",
    "monitoring": "monitoring",
    "workspace": "workspace",
    "connections": "profiles",
}


def _browser_index(stack: list[Any]) -> int | None:
    """Index of the Object Browser in the screen stack (the last one), or ``None``."""
    for index in range(len(stack) - 1, -1, -1):
        if getattr(stack[index], "IS_OBJECT_BROWSER", False):
            return index
    return None


def go_to_module(app: Any, module: str) -> None:
    """Go to ``module`` from the module that is on screen.

    Pops until at most one module is left above the Object Browser, then
    replaces that one with the target (``switch_screen``), so the Browser is not
    resumed (and not reloaded) by a hop between two modules.
    """
    if module not in MODULES:
        raise ValueError(f"unknown module: {module}")
    name = MODULES[module]
    stack = list(app.screen_stack)
    base = _browser_index(stack)
    if base is None:
        # No Object Browser (not connected): just show the module.
        if name is not None:
            app.push_screen(name)
        return

    if name is None:
        for _ in range(len(stack) - 1 - base):
            app.pop_screen()
        return

    target = app.get_screen(name)
    for _ in range(max(len(stack) - 1 - (base + 1), 0)):
        app.pop_screen()
    stack = list(app.screen_stack)
    if len(stack) - 1 == base:
        app.push_screen(name)
    elif stack[-1] is not target:
        app.switch_screen(name)


class ModuleKeys:
    """Mixin for module screens: the actions behind the module keys.

    Only action methods, no event handlers (see the project notes on handler
    dispatch in mixins). The screen's ``BINDINGS`` come from ``ui/keymap.py``
    (the ``module.*`` scopes), listing every module except its own.
    """

    def _go_to(self, module: str) -> None:
        go_to_module(getattr(self, "app"), module)  # noqa: B009

    def action_goto_browser(self) -> None:
        """Go to the Object Browser."""
        self._go_to("browser")

    def action_goto_administration(self) -> None:
        """Go to Administration."""
        self._go_to("administration")

    def action_goto_monitoring(self) -> None:
        """Go to Monitoring."""
        self._go_to("monitoring")

    def action_goto_workspace(self) -> None:
        """Go to the SQL Workspace."""
        self._go_to("workspace")

    def action_goto_connections(self) -> None:
        """Go to the connection profiles."""
        self._go_to("connections")
