"""Clipboard choices: the OSC 52 sequence, tmux, and local tools."""

from __future__ import annotations

import base64
import subprocess
from typing import Any

from mydba_tui.utils.clipboard_tools import (
    MAX_OSC52_BYTES,
    choose_tool,
    fits_osc52,
    osc52_sequence,
    tmux_forwarding,
    tmux_wrap,
    write_tool,
)


def _which(*installed: str):  # type: ignore[no-untyped-def]
    return lambda name: f"/usr/bin/{name}" if name in installed else None


def test_osc52_sequence_is_utf8_base64() -> None:
    sequence = osc52_sequence("čaša ✓")
    assert sequence.startswith("\x1b]52;c;") and sequence.endswith("\x07")
    payload = sequence[len("\x1b]52;c;") : -1]
    assert base64.b64decode(payload).decode("utf-8") == "čaša ✓"


def test_tmux_wrap_doubles_every_escape() -> None:
    wrapped = tmux_wrap("\x1b]52;c;QQ==\x07")
    assert wrapped == "\x1bPtmux;\x1b\x1b]52;c;QQ==\x07\x1b\\"


def test_size_limit_counts_utf8_bytes() -> None:
    assert fits_osc52("a" * MAX_OSC52_BYTES)
    assert not fits_osc52("a" * (MAX_OSC52_BYTES + 1))
    assert not fits_osc52("č" * (MAX_OSC52_BYTES // 2 + 1))


def test_macos_uses_pbcopy() -> None:
    assert choose_tool("Darwin", {}, _which("pbcopy")) == ["pbcopy"]
    assert choose_tool("Darwin", {}, _which()) is None


def test_wayland_prefers_wl_copy_then_x11_tools() -> None:
    env = {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}
    assert choose_tool("Linux", env, _which("wl-copy", "xclip")) == ["wl-copy"]
    assert choose_tool("Linux", {"DISPLAY": ":0"}, _which("xclip", "xsel")) == [
        "xclip",
        "-selection",
        "clipboard",
        "-in",
    ]
    assert choose_tool("Linux", {"DISPLAY": ":0"}, _which("xsel")) == [
        "xsel",
        "--clipboard",
        "--input",
    ]


def test_a_headless_server_gets_no_tool_even_when_one_is_installed() -> None:
    assert choose_tool("Linux", {}, _which("xclip", "wl-copy", "xsel")) is None


def test_other_systems_get_no_tool() -> None:
    assert choose_tool("Windows", {"DISPLAY": ":0"}, _which("xclip")) is None


class _Process:
    def __init__(self, returncode: int = 0, raises: BaseException | None = None) -> None:
        self.returncode = returncode
        self._raises = raises
        self.received: bytes | None = None

    def communicate(self, data: bytes, timeout: float) -> tuple[None, None]:
        if self._raises:
            raise self._raises
        self.received = data
        return None, None


def test_write_tool_sends_the_text_on_stdin() -> None:
    process = _Process()
    seen: dict[str, Any] = {}

    def popen(command: list[str], **kwargs: Any) -> _Process:
        seen["command"] = command
        seen["kwargs"] = kwargs
        return process

    assert write_tool(["pbcopy"], "čaša", popen=popen)  # type: ignore[arg-type]
    assert process.received == "čaša".encode()
    assert seen["kwargs"]["stdout"] is subprocess.DEVNULL
    assert seen["kwargs"]["start_new_session"] is True


def test_write_tool_reports_failure_without_raising() -> None:
    assert not write_tool(["x"], "t", popen=lambda *a, **k: _Process(returncode=1))  # type: ignore[arg-type,return-value]

    def missing(*args: Any, **kwargs: Any) -> _Process:
        raise FileNotFoundError

    assert not write_tool(["x"], "t", popen=missing)  # type: ignore[arg-type]
    timed_out = _Process(raises=subprocess.TimeoutExpired("x", 1))
    assert not write_tool(["x"], "t", popen=lambda *a, **k: timed_out)  # type: ignore[arg-type,return-value]


def _runner(values: dict[str, str | None]):  # type: ignore[no-untyped-def]
    def run(command: list[str]) -> str | None:
        return values.get(" ".join(command))

    return run


_CLIP = "tmux show-options -sv set-clipboard"
_PASS_P = "tmux show-options -pv allow-passthrough"
_PASS_G = "tmux show-options -gv allow-passthrough"


def test_tmux_set_clipboard_on_relays() -> None:
    assert tmux_forwarding(_runner({_CLIP: "on\n", _PASS_P: "off\n"})) == "relay"


def test_tmux_passthrough_on_or_all_passes_through() -> None:
    assert tmux_forwarding(_runner({_CLIP: "external\n", _PASS_P: "on\n"})) == "passthrough"
    assert tmux_forwarding(_runner({_CLIP: "external\n", _PASS_P: "all\n"})) == "passthrough"


def test_tmux_falls_back_to_the_global_passthrough_option() -> None:
    values = {_CLIP: "external\n", _PASS_P: None, _PASS_G: "on\n"}
    assert tmux_forwarding(_runner(values)) == "passthrough"


def test_tmux_with_neither_option_forwards_nothing() -> None:
    values = {_CLIP: "external\n", _PASS_P: "off\n"}
    assert tmux_forwarding(_runner(values)) == "none"


def test_tmux_unreadable_is_unknown() -> None:
    assert tmux_forwarding(_runner({})) == "unknown"
