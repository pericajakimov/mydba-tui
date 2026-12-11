"""The copy mixin: waiting for loads, messages, saving to a file, the log line."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from rich.text import Text
from textual.app import App, ComposeResult
from textual.content import Content
from textual.widgets import Static

from mydba_tui.renderers.copy_text import CopyDoc
from mydba_tui.ui import copying, keymap
from mydba_tui.ui.clipboard import ClipboardResult, ClipboardState
from mydba_tui.ui.copying import (
    CopyMixin,
    copy_message,
    file_safe,
    proposed_file_name,
    static_plain,
)
from mydba_tui.ui.widgets.confirm_dialog import ConfirmDialog
from mydba_tui.ui.widgets.file_prompt import FilePromptScreen


class _Load:
    """Stands in for a ``BackgroundLoad``: only ``running`` matters."""

    def __init__(self, running: bool = True) -> None:
        self.running = running


class _Host(CopyMixin, Static):
    BINDINGS = keymap.bindings("copy")
    can_focus = True

    def __init__(self, doc: CopyDoc | None, loads: list[_Load] | None = None) -> None:
        super().__init__("host")
        self.doc = doc
        self.loads = loads or []
        self.prepared = 0

    def copy_doc(self) -> CopyDoc | None:
        return self.doc

    def copy_loads(self) -> list[_Load]:
        return self.loads

    def copy_prepare(self) -> None:
        self.prepared += 1


class _App(App[None]):
    def __init__(self, host: _Host, clipboard: str = "off") -> None:
        super().__init__()
        self.host = host
        self.settings = SimpleNamespace(clipboard=clipboard)

    def compose(self) -> ComposeResult:
        yield self.host


def _notes(app: App[None]) -> list[Any]:
    return list(app._notifications)


def _run(host: _Host, body: Callable[[App[None], Any], Any], clipboard: str = "off") -> None:
    async def go() -> None:
        app = _App(host, clipboard)
        async with app.run_test() as pilot:
            host.focus()
            await pilot.pause()
            await body(app, pilot)

    asyncio.run(go())


_DOC = CopyDoc("-- note\nSELECT 1;", "sql", "Process List session 7")


# --- messages -----------------------------------------------------------------


def _text(doc: CopyDoc = _DOC, **kw: Any) -> tuple[str, str, int]:
    state = kw.pop("state", ClipboardState.ACCEPTED)
    mode = kw.pop("mode", "auto")
    return copy_message(doc, ClipboardResult(state, **kw), mode)


def test_accepted_is_a_plain_green_message() -> None:
    text, severity, timeout = _text()
    assert text == "Copied Process List session 7 (17 chars)."
    assert severity == "information" and timeout == 4


def test_unknown_names_the_save_key_and_stays_green() -> None:
    text, severity, _ = _text(state=ClipboardState.UNKNOWN)
    assert "Sent to the terminal" in text and "F saves it to a file" in text
    assert severity == "information"


def test_refused_is_a_warning_that_says_where_the_text_is() -> None:
    text, severity, timeout = _text(state=ClipboardState.REFUSED)
    assert "Only in mydba's clipboard" in text and "Ctrl+V" in text and "F saves" in text
    assert severity == "warning" and timeout == 8


def test_refused_reasons_have_their_own_wording() -> None:
    assert "too large" in _text(state=ClipboardState.REFUSED, oversize=True)[0]
    assert "tmux" in _text(state=ClipboardState.REFUSED, tmux_blocked=True)[0]
    assert "clipboard: off" in _text(state=ClipboardState.REFUSED, mode="off")[0]
    assert "no local clipboard tool" in _text(state=ClipboardState.REFUSED, mode="local")[0]


def test_incomplete_is_always_a_warning() -> None:
    doc = CopyDoc("x", "info", "view", complete=False)
    text, severity, _ = _text(doc)
    assert "Incomplete" in text and severity == "warning"


def test_the_save_key_in_messages_comes_from_the_keymap(monkeypatch: pytest.MonkeyPatch) -> None:
    assert copying._key_text("save_view", "?") == "F"
    assert copying._key_text("no_such_action", "?") == "?"


# --- file names and Static reading -------------------------------------------------


def test_proposed_file_names() -> None:
    now = datetime(2026, 12, 9, 14, 5, 7)
    assert proposed_file_name(_DOC, now) == "mydba-process-list-session-7-20261209-140507.sql"
    info = CopyDoc("x", "info", "shop.orders: Columns")
    assert proposed_file_name(info, now) == "mydba-shop.orders-columns-20261209-140507.txt"
    assert file_safe("///") == "copy"


def test_static_plain_reads_markup_content_and_rich_text() -> None:
    async def go() -> None:
        class _A(App[None]):
            def compose(self) -> ComposeResult:
                yield Static("[dim]Engine:[/dim] InnoDB", id="a")
                yield Static(Content.from_markup("[bold]x[/bold]"), id="b")
                yield Static(Text("plain"), id="c")

        app = _A()
        async with app.run_test() as pilot:
            await pilot.pause()
            assert static_plain(app.query_one("#a", Static)) == "Engine: InnoDB"
            assert static_plain(app.query_one("#b", Static)) == "x"
            assert static_plain(app.query_one("#c", Static)) == "plain"

    asyncio.run(go())


# --- the actions ----------------------------------------------------------------


def test_nothing_to_copy_is_a_warning() -> None:
    host = _Host(None)

    async def body(app: App[None], pilot: Any) -> None:
        await pilot.press("g")
        await pilot.pause()
        assert [n.message for n in _notes(app)] == ["Nothing to copy."]
        assert _notes(app)[0].severity == "warning"
        assert app.clipboard == ""

    _run(host, body)


def test_g_copies_at_once_and_says_so() -> None:
    host = _Host(_DOC)

    async def body(app: App[None], pilot: Any) -> None:
        await pilot.press("g")
        await pilot.pause()
        assert app.clipboard == _DOC.text
        (note,) = _notes(app)
        assert note.message.startswith("Copied Process List session 7")
        assert note.severity == "warning"  # clipboard: off keeps it in mydba only
        assert host.prepared == 1

    _run(host, body, clipboard="off")


def test_g_in_either_case() -> None:
    host = _Host(_DOC)

    async def body(app: App[None], pilot: Any) -> None:
        await pilot.press("G")
        await pilot.pause()
        assert app.clipboard == _DOC.text

    _run(host, body)


def test_g_waits_for_a_running_load_then_copies(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(copying, "POLL_SECONDS", 0.05)
    load = _Load(running=True)
    host = _Host(_DOC, [load])

    async def body(app: App[None], pilot: Any) -> None:
        await pilot.press("g")
        await pilot.pause(0.2)
        assert app.clipboard == ""
        assert _notes(app)[0].message == "Waiting for the data to copy it."
        load.running = False
        await pilot.pause(0.3)
        assert app.clipboard == _DOC.text

    _run(host, body)


def test_a_second_key_cancels_the_wait() -> None:
    load = _Load(running=True)
    host = _Host(_DOC, [load])

    async def body(app: App[None], pilot: Any) -> None:
        await pilot.press("g")
        await pilot.pause(0.1)
        await pilot.press("g")
        await pilot.pause(0.1)
        assert _notes(app)[-1].message == "Copy cancelled."
        load.running = False
        await pilot.pause(0.5)
        assert app.clipboard == ""
        assert host._cp_timer is None

    _run(host, body)


def test_the_wait_ends_after_the_limit_with_an_incomplete_copy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(copying, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(copying, "WAIT_LIMIT_SECONDS", 0.2)
    host = _Host(_DOC, [_Load(running=True)])

    async def body(app: App[None], pilot: Any) -> None:
        await pilot.press("g")
        await pilot.pause(0.6)
        assert app.clipboard == _DOC.text
        assert "Incomplete" in _notes(app)[-1].message

    _run(host, body)


def test_the_wait_stops_when_the_host_goes_away() -> None:
    host = _Host(_DOC, [_Load(running=True)])

    async def body(app: App[None], pilot: Any) -> None:
        await pilot.press("g")
        await pilot.pause(0.1)
        assert host._cp_timer is not None
        await host.remove()
        await pilot.pause()
        assert host._cp_timer is None

    _run(host, body)


def test_the_log_line_has_the_size_but_never_the_text(applog: Callable[[], str]) -> None:
    host = _Host(CopyDoc("SECRET statement text", "sql", "view"))

    async def body(app: App[None], pilot: Any) -> None:
        await pilot.press("g")
        await pilot.pause()

    _run(host, body)
    log = applog()
    assert "Copy: view=_Host action=copy chars=21 state=refused via=own" in log
    assert "SECRET" not in log


# --- saving ---------------------------------------------------------------------


def test_f_opens_the_file_prompt_with_the_proposed_name() -> None:
    host = _Host(_DOC)

    async def body(app: App[None], pilot: Any) -> None:
        await pilot.press("f")
        await pilot.pause()
        screen = app.screen
        assert isinstance(screen, FilePromptScreen)
        value = screen.query_one("#file-path-input").value  # type: ignore[attr-defined]
        assert value.endswith(".sql") and "mydba-process-list-session-7-" in value

    _run(host, body)


def test_a_chosen_path_writes_the_text(tmp_path: Path) -> None:
    host = _Host(_DOC)
    target = tmp_path / "copy.sql"

    async def body(app: App[None], pilot: Any) -> None:
        host._cp_write_file(_DOC, str(target))
        await pilot.pause()
        assert target.read_text(encoding="utf-8") == _DOC.text + "\n"
        assert _notes(app)[-1].message == f"Saved Process List session 7 to {target}."

    _run(host, body)


def test_an_existing_file_asks_before_it_is_overwritten(tmp_path: Path) -> None:
    host = _Host(_DOC)
    target = tmp_path / "copy.sql"
    target.write_text("old", encoding="utf-8")

    async def body(app: App[None], pilot: Any) -> None:
        host._cp_write_file(_DOC, str(target))
        await pilot.pause()
        assert isinstance(app.screen, ConfirmDialog)
        assert target.read_text(encoding="utf-8") == "old"
        await pilot.press("escape")  # No is the safe answer
        await pilot.pause()
        assert target.read_text(encoding="utf-8") == "old"
        host._cp_write_file(_DOC, str(target))
        await pilot.pause()
        app.screen.dismiss(True)
        await pilot.pause()
        assert target.read_text(encoding="utf-8") == _DOC.text + "\n"

    _run(host, body)


def test_a_write_error_is_reported_not_raised(tmp_path: Path) -> None:
    host = _Host(_DOC)

    async def body(app: App[None], pilot: Any) -> None:
        host._cp_write_file(_DOC, str(tmp_path / "no-such-dir" / "copy.sql"))
        await pilot.pause()
        assert any(n.severity == "error" for n in _notes(app))

    _run(host, body)


def test_the_mixin_takes_no_name_that_textual_uses() -> None:
    """``Screen.action_copy_text`` is Ctrl+C; the mixin must not shadow it (or anything else)."""
    from textual.screen import Screen
    from textual.widget import Widget

    ours = {name for name in vars(CopyMixin) if not name.startswith("__")}
    taken = {n for n in ours - {"_on_unmount"} if hasattr(Screen, n) or hasattr(Widget, n)}
    assert taken == set(), taken
    assert "action_copy_text" not in ours
