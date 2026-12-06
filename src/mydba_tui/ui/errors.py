"""
Error presentation helpers.

One format for every failure shown in the UI: a category label, the errno, the
original server message (escaped, never edited), and an optional dim hint line.
Also the shared path views use to report a failure: classify, log, and react to
a lost connection.
"""

from __future__ import annotations

from typing import Any

from rich.markup import escape as rich_escape

from mydba_tui.logging import log_error
from mydba_tui.logging.actions import log_live
from mydba_tui.services.errors import DbError, ErrorCategory, classify

ERROR_TIMEOUT = 8
"""Seconds an error toast stays visible."""

CONNECTION_ERROR_TIMEOUT = 12
"""Seconds a connection error toast stays visible."""

_LABELS = {
    ErrorCategory.CONNECTION_LOST: "Connection lost",
    ErrorCategory.ACCESS_DENIED: "Access denied",
    ErrorCategory.UNAVAILABLE: "Unavailable",
    ErrorCategory.TIMEOUT: "Timed out",
    ErrorCategory.BUSY: "Connection busy",
    ErrorCategory.OTHER: "Error",
}


def error_label(err: DbError) -> str:
    """Human label for an error's category.

    Errnos 2002 and 2003 mean "could not connect" (there was no connection to
    lose), so they get their own label.
    """
    if err.errno in (2002, 2003):
        return "Cannot connect"
    return _LABELS[err.category]


def _headline(err: DbError) -> str:
    """Plain-text first line: label, errno, original message."""
    head = error_label(err)
    if err.errno is not None:
        head += f" (errno {err.errno})"
    message = err.message.strip() or (err.exc_type if err.category is ErrorCategory.OTHER else "")
    return f"{head}: {message}" if message else head


def error_markup(err: DbError, *, reconnect: str = "") -> str:
    """Rich markup for an inline error (banner, info line, panel).

    Args:
        err: The classified error.
        reconnect: Reconnect hint line to add for a lost connection.

    Returns:
        Markup with the server text escaped. Hint lines are dim.
    """
    lines = [f"[red]✖ {rich_escape(_headline(err))}[/red]"]
    if err.hint:
        lines.append(f"[dim]  → {rich_escape(err.hint)}[/dim]")
    if reconnect and err.is_connection_lost:
        lines.append(f"[dim]  → {rich_escape(reconnect)}[/dim]")
    return "\n".join(lines)


def error_text(err: DbError, *, reconnect: str = "") -> str:
    """Plain-text version of :func:`error_markup` (for toasts and logs)."""
    lines = [_headline(err)]
    if err.hint:
        lines.append(f"→ {err.hint}")
    if reconnect and err.is_connection_lost:
        lines.append(f"→ {reconnect}")
    return "\n".join(lines)


def reconnect_hint(screen: object) -> str:
    """Name the reconnect key that works on the given screen."""
    name = type(screen).__name__
    if name == "WorkspaceScreen":
        return "Press Ctrl+Shift+X to reconnect."
    if name in ("MainWorkspaceScreen", "BrowserScreen", "AdministrationScreen", "MonitoringScreen"):
        return "Press X to reconnect."
    return "Reconnect from the Object Browser (X)."


def _current_hint(widget: Any) -> str:
    screen = getattr(widget, "screen", None) or getattr(widget, "app", None)
    return reconnect_hint(screen)


def _mark_lost(widget: Any, err: DbError, role: Any = None) -> None:
    """Tell the app a connection is gone (status bar, live updates, auto-reconnect).

    Args:
        widget: Any widget or screen.
        err: The classified error.
        role: The :class:`ConnectionRole` of the connection that failed. None
            means the connection the UI thread uses.
    """
    app = getattr(widget, "app", None)
    mark = getattr(app, "mark_connection_lost", None)
    if callable(mark):
        if role is None:
            mark(err)
        else:
            mark(err, role)


def _reconnecting_by_itself(widget: Any, role: Any) -> bool:
    """True when the app's supervisor is retrying the failed role in the background."""
    app = getattr(widget, "app", None)
    lost = getattr(app, "lost", None)
    if not isinstance(lost, dict):
        return False
    role = role or getattr(app, "tool_role", None)
    state = lost.get(role)
    return getattr(state, "kind", "") == "reconnecting"


def notify_error(widget: Any, err: DbError, *, context: str = "") -> None:
    """Show an error toast using the shared format and timeouts.

    Args:
        widget: Any widget or screen with ``notify``.
        err: The classified error.
        context: Optional prefix such as "Failed to load schemas".
    """
    body = error_text(err, reconnect=_current_hint(widget) if err.is_connection_lost else "")
    if context:
        body = f"{context}\n{body}"
    timeout = CONNECTION_ERROR_TIMEOUT if err.is_connection_lost else ERROR_TIMEOUT
    widget.notify(body, title=error_label(err), severity="error", timeout=timeout, markup=False)


def notify_failure(
    widget: Any,
    action: str,
    exc: BaseException,
    source: str = "",
    *,
    mark_lost: bool = True,
    role: Any = None,
) -> DbError:
    """Classify, log, and toast a failed action (kill, export, load, save).

    Args:
        widget: Any widget or screen with ``notify``.
        action: Short description, for example "Kill failed".
        exc: The exception (database or otherwise).
        source: Where it happened, for the log.
        mark_lost: Mark the app's connection as lost when the error says so.
            Pass False for connect and reconnect attempts, where there was no
            live connection to lose.

    Returns:
        The classified error.
    """
    err = classify(exc, source)
    log_error(err, exc)
    if mark_lost and err.is_connection_lost:
        _mark_lost(widget, err, role)
    notify_error(widget, err, context=action)
    return err


def report_view_error(view: Any, exc: BaseException, source: str, role: Any = None) -> DbError:
    """Shared failure path for views that load data.

    Classifies and logs the error. For a lost connection it marks the app,
    stops the view's live updates (if on), and says so. The caller renders the
    returned error with :func:`error_markup`.

    When the app is already reconnecting that connection in the background (UI
    and Monitoring roles), live updates stay on: the view skips ticks while the
    connection is down and carries on by itself when it is restored.

    Args:
        view: The view that failed to load.
        exc: The exception.
        source: Where it happened, for the log.
        role: The connection role the load used (None: the UI thread's).
    """
    err = classify(exc, source)
    log_error(err, exc)
    if err.is_connection_lost:
        _mark_lost(view, err, role)
        if _reconnecting_by_itself(view, role):
            return err
        stop = getattr(view, "_stop_live", None)
        if callable(stop) and getattr(view, "_live", False):
            stop()
            view.notify("Live updates stopped: connection lost.", severity="warning")
            log_live(type(view).__name__, "stopped")
    return err
