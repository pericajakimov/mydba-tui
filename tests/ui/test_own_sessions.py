"""Marking of the tool's own sessions and the kill rules in Administration."""

from types import SimpleNamespace
from typing import Any

import pytest
from rich.text import Text

import mydba_tui.ui.screens.administration as admin
from mydba_tui.connection import ConnectionMode, ConnectionRole
from mydba_tui.services.locks import LockWait
from mydba_tui.services.metadata_locks import MetadataLockWait
from mydba_tui.services.processlist import ProcessRow
from mydba_tui.services.sessions import LEGEND, SessionRegistry
from mydba_tui.services.transactions import TransactionRow

R = ConnectionRole


def _app(mode: ConnectionMode = ConnectionMode.THREE) -> Any:
    reg = SessionRegistry()
    reg.set({R.WORKSPACE: 11, R.UI: 12, R.MONITORING: 13})
    pushed: list[Any] = []
    return SimpleNamespace(
        sessions=reg,
        connection_mode=mode,
        pushed=pushed,
        push_screen=lambda screen, callback=None: pushed.append((screen, callback)),
    )


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> Any:
    a = _app()
    monkeypatch.setattr(admin, "_app_of", lambda widget: a)
    return a


def _proc(pid: int) -> ProcessRow:
    return ProcessRow(pid, "root", "h", "db", "Query", 3, "state", "prog", "SELECT 1")


class _Notifier:
    def __init__(self, app: Any) -> None:
        self.app = app
        self.notices: list[str] = []

    def notify(self, message: str, **kwargs: Any) -> None:
        self.notices.append(message)


def _plain(cell: Text) -> str:
    return cell.plain


def test_icons_live_in_their_own_column_with_the_id_left_alone(app: Any) -> None:
    view = admin.ProcessListView()
    assert view.columns[0] == admin.ICON_HEADER and view.columns[1] == "Id"
    rows = {pid: view._row_cells(_proc(pid)) for pid in (11, 12, 13, 500)}
    assert all(len(r) == len(view.columns) for r in rows.values())
    # The ID cell is the plain number for every session, so the column aligns.
    assert {pid: _plain(r[1]) for pid, r in rows.items()} == {
        11: "11",
        12: "12",
        13: "13",
        500: "500",
    }
    assert _plain(rows[11][0]) == "▶" and _plain(rows[12][0]) == "◆"
    assert _plain(rows[13][0]) == "◆"
    assert _plain(rows[500][0]) == "●"


def test_tool_icons_are_orange_and_other_sessions_gray(app: Any) -> None:
    view = admin.ProcessListView()
    tool = view._row_cells(_proc(11))[0]
    other = view._row_cells(_proc(500))[0]
    assert "orange" in str(tool.style)
    assert "grey" in str(other.style) or "gray" in str(other.style)


def test_marks_never_change_the_row_key_or_the_filter(app: Any) -> None:
    view = admin.ProcessListView()
    assert view._row_key(_proc(11)) == "11"
    assert view._matches(_proc(11), "11")


def test_legend_is_in_the_info_line_flags(app: Any) -> None:
    for cls in (
        admin.ProcessListView,
        admin.TransactionsView,
        admin.LocksView,
        admin.MetadataLocksView,
    ):
        assert LEGEND in cls()._extra_flags()
    assert "other sessions" in LEGEND


def test_transactions_and_locks_get_icon_columns_too(app: Any) -> None:
    trx = TransactionRow("1", 11, "u", "h", "d", "RUNNING", "t", 5, 0, "")
    view = admin.TransactionsView()
    cells = view._row_cells(trx)
    assert len(cells) == len(view.columns) and _plain(cells[0]) == "▶"

    lw = LockWait(3, "s", "t", "RECORD", 500, "u", "h", "X", "q", 12, "u2", "h", "S", "")
    view = admin.LocksView()
    cells = view._row_cells(lw)
    assert len(cells) == len(view.columns)
    assert view.columns.count(admin.ICON_HEADER) == 2
    icons = [_plain(c) for c, h in zip(cells, view.columns, strict=True) if h == admin.ICON_HEADER]
    assert icons == ["●", "◆"]  # waiting: another session; blocking: the tool's UI session

    mdl = MetadataLockWait(
        wait_age_secs=1,
        object_schema="s",
        object_name="t",
        waiting_pid=11,
        waiting_account="a",
        waiting_lock_type="SHARED",
        waiting_query="q",
        blocking_pid=500,
        blocking_account="b",
        blocking_lock_type="EXCLUSIVE",
    )
    view = admin.MetadataLocksView()
    cells = view._row_cells(mdl)
    assert len(cells) == len(view.columns)
    icons = [_plain(c) for c, h in zip(cells, view.columns, strict=True) if h == admin.ICON_HEADER]
    assert icons == ["▶", "●"]


def test_detail_text_names_the_session(app: Any) -> None:
    assert admin._session_phrase(app, 11) == "your SQL Workspace session"
    assert admin._session_phrase(app, 12) == "mydba UI session"
    assert admin._session_phrase(app, 13) == "mydba Monitoring session"
    assert admin._session_phrase(app, 500) == ""
    assert "mydba UI session" in admin._session_tag(app, 12)
    assert admin._session_tag(app, 500) == ""


def test_ui_and_monitoring_sessions_cannot_be_killed(app: Any) -> None:
    for pid in (12, 13):
        for query_only in (True, False):
            view = _Notifier(app)
            assert admin._kill_decision(view, pid, query_only=query_only) is None
            assert "tool session" in view.notices[0]


def test_other_sessions_are_killed_as_before(app: Any) -> None:
    view = _Notifier(app)
    decision = admin._kill_decision(view, 500, query_only=False)
    assert decision is not None and decision.warning == "" and view.notices == []


def test_process_list_kill_query_on_the_workspace_session_warns(app: Any) -> None:
    view = _Notifier(app)
    view._selected_process = lambda: _proc(11)  # type: ignore[attr-defined]
    admin.ProcessListView._confirm_kill(view, query_only=True)  # type: ignore[arg-type]
    dialog = app.pushed[0][0]
    assert "your own SQL Workspace session" in dialog._message
    assert "cancels the running statement" in dialog._message


def test_process_list_kill_on_the_workspace_session_gets_the_strong_warning(app: Any) -> None:
    view = _Notifier(app)
    view._selected_process = lambda: _proc(11)  # type: ignore[attr-defined]
    admin.ProcessListView._confirm_kill(view, query_only=False)  # type: ignore[arg-type]
    message = app.pushed[0][0]._message
    assert "rolled back" in message and "temporary tables" in message


def test_process_list_refuses_to_kill_a_tool_session(app: Any) -> None:
    view = _Notifier(app)
    view._selected_process = lambda: _proc(13)  # type: ignore[attr-defined]
    admin.ProcessListView._confirm_kill(view, query_only=False)  # type: ignore[arg-type]
    assert app.pushed == [] and "tool session" in view.notices[0]


def test_blocker_kills_use_the_same_rules(app: Any) -> None:
    lw = LockWait(3, "s", "t", "RECORD", 500, "u", "h", "X", "q", 12, "u2", "h", "S", "")
    view = _Notifier(app)
    view._selected_lock = lambda: lw  # type: ignore[attr-defined]
    admin.LocksView.action_kill_blocker(view)  # type: ignore[arg-type]
    assert app.pushed == [] and "tool session" in view.notices[0]


def test_single_mode_refuses_the_workspace_session(monkeypatch: pytest.MonkeyPatch) -> None:
    a = _app(ConnectionMode.SINGLE)
    a.sessions.set({R.WORKSPACE: 11})
    monkeypatch.setattr(admin, "_app_of", lambda widget: a)
    view = _Notifier(a)
    assert admin._kill_decision(view, 11, query_only=True) is None
    assert "single-connection" in view.notices[0]
