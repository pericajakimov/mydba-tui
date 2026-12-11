"""The clipboard service: modes, states, tmux, size, and the Textual names it relies on."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from textual.app import App

from mydba_tui.ui.clipboard import (
    ClipboardEnv,
    ClipboardState,
    Gathered,
    decide_state,
    finish,
    gather,
    normalize_mode,
    put,
    reset_cache,
)
from mydba_tui.utils.clipboard_tools import MAX_OSC52_BYTES, osc52_sequence, tmux_wrap


class _Driver:
    def __init__(self) -> None:
        self.writes: list[str] = []

    def write(self, data: str) -> None:
        self.writes.append(data)


class _FakeApp:
    """Records what the service does to the app (public and private parts)."""

    def __init__(self) -> None:
        self._clipboard = ""
        self._driver = _Driver()
        self.plain_writes: list[str] = []

    def copy_to_clipboard(self, text: str) -> None:
        self._clipboard = text
        self.plain_writes.append(osc52_sequence(text))


def _machine(
    env: dict[str, str] | None = None,
    system: str = "Linux",
    installed: tuple[str, ...] = (),
    tmux: dict[str, str | None] | None = None,
    tool_ok: bool = True,
) -> tuple[ClipboardEnv, list[tuple[list[str], str]]]:
    calls: list[tuple[list[str], str]] = []

    def writer(command: list[str], text: str) -> bool:
        calls.append((command, text))
        return tool_ok

    machine = ClipboardEnv(
        env=env or {},
        system=system,
        which=lambda name: f"/bin/{name}" if name in installed else None,
        tmux_run=lambda command: (tmux or {}).get(" ".join(command)),
        tool_writer=writer,
    )
    return machine, calls


@pytest.fixture(autouse=True)
def _fresh_tmux_cache() -> None:
    reset_cache()


def test_normalize_mode() -> None:
    assert normalize_mode("OSC52") == "osc52"
    assert normalize_mode("bogus") == "auto"
    assert normalize_mode("") == "auto"


# --- decide_state ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("mode", "local", "tmux", "guess", "oversize", "expected"),
    [
        ("auto", "pbcopy", None, "no", False, ClipboardState.ACCEPTED),
        ("auto", "", None, "yes", False, ClipboardState.ACCEPTED),
        ("auto", "", None, "no", False, ClipboardState.REFUSED),
        ("auto", "", None, "unknown", False, ClipboardState.UNKNOWN),
        ("auto", "", "none", "yes", False, ClipboardState.REFUSED),
        ("auto", "", "relay", "yes", False, ClipboardState.ACCEPTED),
        ("auto", "", "unknown", "unknown", False, ClipboardState.UNKNOWN),
        ("auto", "", None, "yes", True, ClipboardState.REFUSED),
        ("auto", "xclip", None, "unknown", True, ClipboardState.ACCEPTED),
        ("osc52", "", None, "no", False, ClipboardState.ACCEPTED),
        ("osc52", "", "none", "yes", False, ClipboardState.REFUSED),
        ("osc52", "", None, "yes", True, ClipboardState.REFUSED),
        ("local", "pbcopy", None, "no", False, ClipboardState.ACCEPTED),
        ("local", "", None, "yes", False, ClipboardState.REFUSED),
        ("off", "", None, "yes", False, ClipboardState.REFUSED),
    ],
)
def test_state_table(
    mode: str, local: str, tmux: Any, guess: Any, oversize: bool, expected: ClipboardState
) -> None:
    assert decide_state(mode, Gathered(local, tmux), guess, oversize=oversize) is expected


# --- gather ---------------------------------------------------------------------


def test_gather_writes_with_the_local_tool_where_one_works() -> None:
    machine, calls = _machine(system="Darwin", installed=("pbcopy",))
    assert gather("text", "auto", machine).local_tool == "pbcopy"
    assert calls == [(["pbcopy"], "text")]


def test_gather_tries_no_tool_on_a_headless_server() -> None:
    machine, calls = _machine(installed=("xclip",))
    assert gather("text", "auto", machine) == Gathered()
    assert calls == []


def test_gather_skips_the_tool_for_osc52_and_off() -> None:
    machine, calls = _machine(system="Darwin", installed=("pbcopy",))
    assert gather("t", "osc52", machine).local_tool == ""
    assert gather("t", "off", machine).local_tool == ""
    assert calls == []


def test_gather_reports_a_failed_tool_as_no_tool() -> None:
    machine, _ = _machine(system="Darwin", installed=("pbcopy",), tool_ok=False)
    assert gather("t", "auto", machine).local_tool == ""


def test_gather_reads_tmux_once_and_only_inside_tmux() -> None:
    seen: list[str] = []
    machine, _ = _machine(env={"TMUX": "/tmp/tmux-1/default,1,0"})
    machine.tmux_run = lambda command: seen.append(" ".join(command)) or "on\n"
    assert gather("t", "auto", machine).tmux == "relay"
    assert gather("t", "auto", machine).tmux == "relay"
    assert len([s for s in seen if "set-clipboard" in s]) == 1
    outside, _ = _machine()
    reset_cache()
    assert gather("t", "auto", outside).tmux is None


# --- finish ---------------------------------------------------------------------


def test_auto_stores_and_sends_the_plain_sequence() -> None:
    app = _FakeApp()
    machine, _ = _machine(env={"TERM": "xterm-kitty"})
    result = finish(app, "hello", "auto", Gathered(), machine)
    assert app._clipboard == "hello"
    assert app.plain_writes == [osc52_sequence("hello")]
    assert result.state is ClipboardState.ACCEPTED
    assert result.via == "own+osc52"


def test_off_and_local_send_nothing_to_the_terminal() -> None:
    for mode in ("off", "local"):
        app = _FakeApp()
        machine, _ = _machine()
        result = finish(app, "hello", mode, Gathered(), machine)
        assert app._clipboard == "hello"
        assert app.plain_writes == [] and app._driver.writes == []
        assert result.state is ClipboardState.REFUSED
        assert result.via == "own"


def test_over_the_size_limit_no_sequence_is_sent() -> None:
    app = _FakeApp()
    machine, _ = _machine()
    text = "a" * (MAX_OSC52_BYTES + 1)
    result = finish(app, text, "auto", Gathered(), machine)
    assert app._clipboard == text
    assert app.plain_writes == [] and app._driver.writes == []
    assert result.oversize and result.state is ClipboardState.REFUSED


def test_over_the_size_limit_with_a_local_tool_is_accepted_without_the_size_note() -> None:
    app = _FakeApp()
    machine, _ = _machine()
    result = finish(app, "a" * (MAX_OSC52_BYTES + 1), "auto", Gathered("pbcopy"), machine)
    assert result.state is ClipboardState.ACCEPTED and not result.oversize


def test_tmux_passthrough_also_sends_the_wrapped_sequence() -> None:
    app = _FakeApp()
    machine, _ = _machine(env={"TMUX": "x"})
    result = finish(app, "hello", "auto", Gathered(tmux="passthrough"), machine)
    assert app._driver.writes == [tmux_wrap(osc52_sequence("hello"))]
    assert "tmux-passthrough" in result.via


def test_tmux_that_forwards_nothing_is_refused_and_flagged() -> None:
    app = _FakeApp()
    machine, _ = _machine(env={"TMUX": "x", "TERM": "xterm-kitty"})
    result = finish(app, "hello", "auto", Gathered(tmux="none"), machine)
    assert result.state is ClipboardState.REFUSED and result.tmux_blocked


# --- put ------------------------------------------------------------------------


def test_put_with_nothing_slow_calls_done_at_once() -> None:
    app = _FakeApp()
    machine, _ = _machine(env={"WT_SESSION": "1"})
    results: list[Any] = []
    put(app, "hi", "auto", lambda result, ms: results.append((result, ms)), machine)
    assert len(results) == 1 and results[0][0].state is ClipboardState.ACCEPTED
    assert app._clipboard == "hi"


def test_put_runs_the_local_tool_on_a_worker_and_reports_back() -> None:
    class _Probe(App[None]):
        pass

    async def go() -> None:
        app = _Probe()
        machine, calls = _machine(system="Darwin", installed=("pbcopy",))
        results: list[Any] = []
        async with app.run_test() as pilot:
            put(app, "hi", "auto", lambda result, ms: results.append(result), machine)
            for _ in range(50):
                if results:
                    break
                await pilot.pause(0.05)
        assert results and results[0].state is ClipboardState.ACCEPTED
        assert calls == [(["pbcopy"], "hi")]
        assert results[0].via.endswith("pbcopy")

    asyncio.run(go())


# --- the Textual names this relies on (risk 1 of the design) ----------------------


def test_textual_still_has_the_names_the_service_uses() -> None:
    """``App._clipboard`` is what Ctrl+V pastes; ``copy_to_clipboard`` sets it and writes."""
    app = App[None]()
    assert app._clipboard == ""
    app.copy_to_clipboard("x")
    assert app._clipboard == "x"
    assert app.clipboard == "x"
    app._clipboard = "y"
    assert app.clipboard == "y"
