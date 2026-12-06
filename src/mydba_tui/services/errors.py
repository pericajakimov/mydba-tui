"""
Error classification.

Turns an exception into a :class:`DbError`: a category, the MySQL errno and
SQLSTATE, the *original* message exactly as the server or driver produced it,
and an optional short hint. The hint is additive; it never replaces or edits
the original message (see ``docs/12-security.md``, Error Reporting).

This module has no UI imports. The UI formats and displays errors through
``mydba_tui.ui.errors``; the application log records them through
``mydba_tui.logging.log_error``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from mysql.connector import errors as mysql_errors

from mydba_tui.connection.guard import ConnectionBusyError


class ErrorCategory(StrEnum):
    """Broad kind of failure, used to decide how a view reacts."""

    CONNECTION_LOST = "connection_lost"
    ACCESS_DENIED = "access_denied"
    UNAVAILABLE = "unavailable"
    TIMEOUT = "timeout"
    BUSY = "busy"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class DbError:
    """A classified error.

    Attributes:
        category: The kind of failure.
        errno: MySQL errno, or None when the error carries none.
        sqlstate: SQLSTATE string, or "" when unknown.
        message: The original message, unchanged.
        hint: Short additional note, or "" when there is none.
        source: Where it happened (for example "administration.locks").
        exc_type: Name of the exception class.
    """

    category: ErrorCategory
    errno: int | None
    sqlstate: str
    message: str
    hint: str
    source: str
    exc_type: str

    @property
    def is_connection_lost(self) -> bool:
        """True when the connection to the server is gone."""
        return self.category is ErrorCategory.CONNECTION_LOST

    def short_reason(self) -> str:
        """A compact single-line reason: the hint if present, else the message."""
        text = self.hint or self.message
        text = " ".join(text.split())
        if len(text) > 120:
            text = text[:119] + "…"
        return text or self.exc_type


# --- errno table ------------------------------------------------------------

_C = ErrorCategory

# mydba's own (UI and Monitoring) connections carry fixed limits (ADR-0008); a
# timeout on them is expected on a busy server, so say what the limits are.
_TOOL_LIMIT_HINT = (
    "The statement exceeded a time limit. mydba's own queries stop waiting after "
    "5 s for locks and 10 s for a SELECT."
)

# errno -> (category, fixed hint). Hints for parsed errnos are computed below.
_ERRNO_TABLE: dict[int, tuple[ErrorCategory, str]] = {
    # Connection lost / cannot connect
    2002: (_C.CONNECTION_LOST, "Could not reach the server. Check the host, port, and network."),
    2003: (_C.CONNECTION_LOST, "Could not reach the server. Check the host, port, and network."),
    2006: (_C.CONNECTION_LOST, "The connection to the server was lost."),
    2013: (_C.CONNECTION_LOST, "The connection to the server was lost."),
    2055: (_C.CONNECTION_LOST, "The connection to the server was lost."),
    1053: (_C.CONNECTION_LOST, "The server is shutting down."),
    1152: (_C.CONNECTION_LOST, "The connection was aborted."),
    1927: (_C.CONNECTION_LOST, "This connection was killed."),
    4031: (_C.CONNECTION_LOST, "The server closed an idle connection."),
    # Access
    1044: (_C.ACCESS_DENIED, "Check the account and its privileges on this database."),
    1045: (_C.ACCESS_DENIED, "Check the user name and password."),
    1130: (_C.ACCESS_DENIED, "This host is not allowed to connect to the server."),
    1698: (_C.ACCESS_DENIED, "Check the account and its authentication method."),
    3118: (_C.ACCESS_DENIED, "The account is locked."),
    1820: (_C.ACCESS_DENIED, "The password must be reset before running statements."),
    1862: (_C.ACCESS_DENIED, "The password has expired and must be changed."),
    1227: (_C.ACCESS_DENIED, ""),
    1142: (_C.ACCESS_DENIED, ""),
    1143: (_C.ACCESS_DENIED, ""),
    1370: (_C.ACCESS_DENIED, ""),
    # Unavailable
    1049: (_C.UNAVAILABLE, ""),
    1146: (_C.UNAVAILABLE, ""),
    1109: (_C.UNAVAILABLE, ""),
    1356: (
        _C.UNAVAILABLE,
        "The view cannot be used here (a table it needs is missing or not accessible).",
    ),
    1054: (_C.UNAVAILABLE, "Not available on this server version."),
    1193: (_C.UNAVAILABLE, "Not available on this server version."),
    # Timeout / interrupted
    1317: (_C.TIMEOUT, "The statement was interrupted or exceeded a time limit."),
    3024: (_C.TIMEOUT, _TOOL_LIMIT_HINT),
    1205: (_C.TIMEOUT, _TOOL_LIMIT_HINT),
}

_PRIVILEGE_RE = re.compile(r"you need \(at least one of\) the (.+?) privilege\(s\)", re.IGNORECASE)
_DENIED_RE = re.compile(
    r"^(\w+) command denied to user .* for (table|column|routine) '(.+?)'", re.IGNORECASE
)

# Driver and socket errors that carry no errno.
_LOST_MESSAGES = (
    "mysql connection not available",
    "lost connection to",
    "server has gone away",
    "connection reset by peer",
    "broken pipe",
)
_LOST_TYPES = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)


def _hint_for(errno: int, message: str, fixed: str) -> str:
    """Compute the hint for an errno, parsing the message where it is stable."""
    if fixed:
        return fixed
    if errno == 1227:
        match = _PRIVILEGE_RE.search(message)
        return f"Needs the {match.group(1).strip()} privilege." if match else ""
    if errno in (1142, 1143, 1370):
        match = _DENIED_RE.match(message.strip())
        if match:
            return f"Missing {match.group(1).upper()} on {match.group(3)}."
        return ""
    if errno in (1049, 1146, 1109):
        lowered = message.lower()
        if "sys" in re.findall(r"[a-z_]+", lowered):
            return "The sys schema is not installed or not visible to this user."
        if "performance_schema" in lowered:
            return "performance_schema is disabled or the table is missing."
        return ""
    return ""


def _message_of(exc: BaseException) -> str:
    """The original message of an exception, without the driver's errno prefix."""
    msg = getattr(exc, "msg", None)
    if isinstance(msg, (bytes, bytearray)):
        msg = bytes(msg).decode("utf-8", "replace")
    if isinstance(msg, str) and msg:
        return msg
    try:
        text = str(exc)
    except Exception:
        text = ""
    return text


def classify(exc: BaseException, source: str = "") -> DbError:
    """Classify an exception. Never raises.

    Args:
        exc: The exception to classify.
        source: Where it happened, for logs (for example "administration.locks").

    Returns:
        A :class:`DbError` that carries the original message unchanged.
    """
    try:
        return _classify(exc, source)
    except Exception:  # classification must never make an error worse
        return DbError(_C.OTHER, None, "", "", "", source, exc.__class__.__name__)


def _classify(exc: BaseException, source: str) -> DbError:
    message = _message_of(exc)
    exc_type = exc.__class__.__name__

    # Not a server error: another thread (a running SQL Workspace statement)
    # owns the single connection right now.
    if isinstance(exc, ConnectionBusyError):
        return DbError(
            _C.BUSY,
            None,
            "",
            message,
            "Wait for it to finish, then press R to refresh.",
            source,
            exc_type,
        )

    errno: int | None = None
    sqlstate = ""
    if isinstance(exc, mysql_errors.Error):
        raw = getattr(exc, "errno", None)
        # The driver uses -1 for "no errno".
        errno = raw if isinstance(raw, int) and raw > 0 else None
        sqlstate = str(getattr(exc, "sqlstate", "") or "")

    if errno is not None and errno in _ERRNO_TABLE:
        category, fixed = _ERRNO_TABLE[errno]
        return DbError(
            category, errno, sqlstate, message, _hint_for(errno, message, fixed), source, exc_type
        )

    lowered = message.lower()
    if isinstance(exc, _LOST_TYPES) or any(m in lowered for m in _LOST_MESSAGES):
        return DbError(
            _C.CONNECTION_LOST,
            errno,
            sqlstate,
            message,
            "The connection to the server was lost.",
            source,
            exc_type,
        )

    return DbError(_C.OTHER, errno, sqlstate, message, "", source, exc_type)


# --- redaction (for the application log only) -------------------------------

# "using password: YES/NO" is part of MySQL's access-denied text, not a secret.
_REDACT_KV = re.compile(r"(?i)\b(password|passwd|pwd)(\s*[=:]\s*)(?!(?:yes|no)\b)([^\s;&,]+)")
_REDACT_URL = re.compile(r"(?i)([a-z][a-z0-9+.\-]*://)([^/\s:@]+):([^/\s@]+)@")


def redact(text: str) -> str:
    """Mask password-like patterns. Used for logs; never for displayed text."""
    text = _REDACT_KV.sub(lambda m: f"{m.group(1)}{m.group(2)}***", text)
    return _REDACT_URL.sub(lambda m: f"{m.group(1)}{m.group(2)}:***@", text)
