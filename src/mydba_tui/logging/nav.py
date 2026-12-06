"""
Navigation and screen timing for the application log.

The App overrides ``push_screen``, ``pop_screen``, and ``switch_screen`` to
record the request (``record_nav``) and then call ``super()`` unchanged.
Textual's ``ScreenResume`` and ``ScreenSuspend`` events do not bubble to the
App, so each mydba screen uses the ``LoggedScreen`` mixin: on resume it logs how
long the screen took to show (request until first paint), and on suspend it
logs that the screen was left.

Everything here runs on the UI thread and touches no connection.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Any

from textual import events

_log = logging.getLogger("mydba.nav")

_STALE_S = 30.0
"""A pending navigation older than this is dropped (its target never reported)."""


@dataclass(slots=True)
class _Pending:
    kind: str  # push, pop, or switch
    target: str  # screen display name, or "" when unknown (pop)
    started: float


_pending: _Pending | None = None
_last_nav: str = "-"
_current_screen: str = "-"


def _clock() -> float:
    """Monotonic seconds (a function so tests can patch it)."""
    return time.perf_counter()


def screen_display_name(screen: object) -> str:
    """Display name of a screen: the class name without ``Screen``, in snake case.

    ``MainWorkspaceScreen`` becomes ``main_workspace``. A string (a name registered
    in ``App.SCREENS``) is used as given.
    """
    if isinstance(screen, str):
        return screen
    name = type(screen).__name__.lstrip("_").removesuffix("Screen")
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower() or "screen"


def record_nav(kind: str, target: object | None = None) -> None:
    """Record a navigation request (called by the App overrides, before ``super()``)."""
    global _pending, _last_nav
    name = screen_display_name(target) if target is not None else ""
    if _pending is not None:
        _log.debug(
            "Navigation superseded: kind=%s target=%s", _pending.kind, _pending.target or "-"
        )
    _pending = _Pending(kind, name, _clock())
    _last_nav = f"{kind}->{name}" if name else kind


def last_nav_label() -> str:
    """The last navigation request, for example ``pop`` or ``push->settings``."""
    return _last_nav


def current_screen_name() -> str:
    """Name of the screen that was last shown (``-`` before the first one)."""
    return _current_screen


def reset_nav() -> None:
    """Forget pending and last navigation (tests)."""
    global _pending, _last_nav, _current_screen
    _pending = None
    _last_nav = "-"
    _current_screen = "-"


def log_tab_shown(widget: Any, screen: str, tab: str) -> None:
    """Log (``DEBUG``) that a tab was shown, with the time until the next paint."""
    if not _log.isEnabledFor(logging.DEBUG):
        return
    started = _clock()

    def done() -> None:
        _log.debug(
            "Tab shown: screen=%s tab=%s elapsed_ms=%d",
            screen,
            tab,
            round((_clock() - started) * 1000),
        )

    widget.call_after_refresh(done)


class LoggedScreen:
    """Mixin for mydba screens: logs when a screen is left and when it is shown.

    The handlers are named ``_on_screen_resume``, ``_on_screen_suspend``, and
    ``_on_unmount``. Textual calls the handler of every class in the MRO, so these
    run in addition to the screen's own ``on_screen_resume`` and so on (and
    ``getattr(screen, "on_screen_resume")`` still finds the screen's own).
    """

    def _on_screen_suspend(self) -> None:
        _log.info("Screen left: name=%s", screen_display_name(self))

    def _on_screen_resume(self, event: events.ScreenResume) -> None:
        global _pending, _current_screen
        name = screen_display_name(self)
        _current_screen = name
        pending = _pending
        if pending is None:
            return
        age = _clock() - pending.started
        if age > _STALE_S or (pending.target and pending.target != name):
            # The request was for another screen (for example a dialog without
            # the mixin); this resume is not its result.
            if age > _STALE_S:
                _pending = None
            return
        _pending = None
        call_after_refresh = getattr(self, "call_after_refresh", None)

        def shown() -> None:
            _log.info(
                "Screen shown: name=%s via=%s elapsed_ms=%d",
                name,
                pending.kind,
                round((_clock() - pending.started) * 1000),
            )

        if callable(call_after_refresh):
            call_after_refresh(shown)
        else:
            shown()

    def _on_unmount(self) -> None:
        _log.debug("Screen unmounted: name=%s", screen_display_name(self))
