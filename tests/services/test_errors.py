"""Tests for the error classifier."""

import pytest
from mysql.connector import errors as me

from mydba_tui.services.errors import DbError, ErrorCategory, classify, redact

C = ErrorCategory


def _db(errno: int, msg: str, sqlstate: str = "HY000") -> me.DatabaseError:
    return me.DatabaseError(msg, errno=errno, sqlstate=sqlstate)


@pytest.mark.parametrize(
    ("errno", "category"),
    [
        (2002, C.CONNECTION_LOST),
        (2003, C.CONNECTION_LOST),
        (2006, C.CONNECTION_LOST),
        (2013, C.CONNECTION_LOST),
        (2055, C.CONNECTION_LOST),
        (1053, C.CONNECTION_LOST),
        (1152, C.CONNECTION_LOST),
        (1927, C.CONNECTION_LOST),
        (4031, C.CONNECTION_LOST),
        (1044, C.ACCESS_DENIED),
        (1045, C.ACCESS_DENIED),
        (1130, C.ACCESS_DENIED),
        (1698, C.ACCESS_DENIED),
        (3118, C.ACCESS_DENIED),
        (1820, C.ACCESS_DENIED),
        (1227, C.ACCESS_DENIED),
        (1142, C.ACCESS_DENIED),
        (1143, C.ACCESS_DENIED),
        (1370, C.ACCESS_DENIED),
        (1049, C.UNAVAILABLE),
        (1146, C.UNAVAILABLE),
        (1109, C.UNAVAILABLE),
        (1356, C.UNAVAILABLE),
        (1054, C.UNAVAILABLE),
        (1193, C.UNAVAILABLE),
        (1317, C.TIMEOUT),
        (3024, C.TIMEOUT),
        (1205, C.TIMEOUT),
    ],
)
def test_errno_categories(errno: int, category: ErrorCategory) -> None:
    err = classify(_db(errno, "some message"), "t")
    assert err.category is category
    assert err.errno == errno
    assert err.source == "t"


def test_unknown_errno_is_other_and_keeps_message() -> None:
    err = classify(_db(1064, "You have an error in your SQL syntax"), "t")
    assert err.category is C.OTHER
    assert err.message == "You have an error in your SQL syntax"
    assert err.hint == ""
    assert err.errno == 1064


def test_original_message_unchanged_and_no_errno_prefix() -> None:
    msg = "Access denied; you need (at least one of) the PROCESS privilege(s) for this operation"
    err = classify(_db(1227, msg, "42000"), "t")
    assert err.message == msg
    assert err.sqlstate == "42000"
    assert not err.message.startswith("1227")


def test_hint_1227_names_privilege() -> None:
    err = classify(
        _db(1227, "Access denied; you need (at least one of) the PROCESS privilege(s) for this"),
        "t",
    )
    assert err.hint == "Needs the PROCESS privilege."


def test_hint_1227_non_matching_message_has_no_hint() -> None:
    err = classify(_db(1227, "something else entirely"), "t")
    assert err.hint == ""
    assert err.message == "something else entirely"


def test_hint_1142_names_command_and_object() -> None:
    err = classify(
        _db(
            1142,
            "SELECT command denied to user 'app'@'10.0.0.1' for table 'schema_table_lock_waits'",
        ),
        "t",
    )
    assert err.hint == "Missing SELECT on schema_table_lock_waits."


def test_hint_1142_non_matching_message() -> None:
    assert classify(_db(1142, "weird text"), "t").hint == ""


def test_unknown_sys_table_hint() -> None:
    err = classify(_db(1146, "Table 'sys.schema_table_lock_waits' doesn't exist"), "t")
    assert "sys schema" in err.hint
    err = classify(_db(1049, "Unknown database 'sys'"), "t")
    assert "sys schema" in err.hint


def test_unknown_performance_schema_hint() -> None:
    err = classify(_db(1146, "Table 'performance_schema.x' doesn't exist"), "t")
    assert "performance_schema" in err.hint


def test_unknown_table_other_schema_has_no_hint() -> None:
    err = classify(_db(1146, "Table 'shop.orders' doesn't exist"), "t")
    assert err.category is C.UNAVAILABLE
    assert err.hint == ""


def test_driver_error_without_errno_connection_not_available() -> None:
    err = classify(me.InterfaceError("MySQL Connection not available."), "t")
    assert err.category is C.CONNECTION_LOST
    assert err.errno is None  # the driver reports -1, which means "none"
    assert err.message == "MySQL Connection not available."


@pytest.mark.parametrize("exc", [BrokenPipeError("x"), ConnectionResetError("y")])
def test_socket_errors_are_connection_lost(exc: Exception) -> None:
    assert classify(exc, "t").is_connection_lost


def test_lost_connection_message_without_errno() -> None:
    err = classify(me.OperationalError("Lost connection to MySQL server at 'h'"), "t")
    assert err.is_connection_lost


def test_other_exception_types() -> None:
    err = classify(ValueError("boom"), "t")
    assert err.category is C.OTHER
    assert err.message == "boom"
    assert err.exc_type == "ValueError"


def test_classify_never_raises() -> None:
    class Weird(Exception):
        def __str__(self) -> str:
            raise RuntimeError("no str")

    assert isinstance(classify(Weird(), "t"), DbError)
    assert classify(Exception(), "t").message == ""
    err = me.Error("x")
    err.msg = b"bytes message"  # type: ignore[assignment]
    assert classify(err, "t").message == "bytes message"


def test_short_reason_prefers_hint_then_message() -> None:
    process = _db(1227, "you need (at least one of) the PROCESS privilege(s)")
    assert classify(process).short_reason() == "Needs the PROCESS privilege."
    assert classify(_db(1064, "syntax   error\nnear x")).short_reason() == "syntax error near x"
    long = classify(_db(1064, "x" * 300)).short_reason()
    assert len(long) == 120 and long.endswith("…")


def test_redact_masks_passwords() -> None:
    assert redact("connect password=hunter2 host=h") == "connect password=*** host=h"
    assert redact("PWD: secret;next") == "PWD: ***;next"
    assert redact("mysql://root:s3cret@db:3306/x") == "mysql://root:***@db:3306/x"


def test_redact_leaves_clean_text() -> None:
    text = "Access denied for user 'app'@'host' (using password: YES)"
    assert redact(text) == text


@pytest.mark.parametrize("errno", [1044, 1045, 1698, 3118, 1820, 1862])
def test_login_and_account_errors_are_access_denied(errno: int) -> None:
    """The reconnect supervisor stops at once on these (a retry cannot fix them)."""
    err = classify(me.DatabaseError(msg="denied", errno=errno), "t")
    assert err.category is C.ACCESS_DENIED


@pytest.mark.parametrize("errno", [1205, 3024])
def test_tool_limit_timeouts_name_the_limits(errno: int) -> None:
    """A lock wait or max_execution_time hit says what mydba's own limits are."""
    err = classify(me.DatabaseError(msg="timeout", errno=errno), "t")
    assert err.category is C.TIMEOUT
    assert "5 s" in err.hint and "10 s" in err.hint
