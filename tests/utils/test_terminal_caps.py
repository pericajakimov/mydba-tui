"""What the environment says about the terminal (OSC 52)."""

from __future__ import annotations

import pytest

from mydba_tui.utils.terminal_caps import guess_osc52


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({"TERM_PROGRAM": "Apple_Terminal", "TERM": "xterm-256color"}, "no"),
        ({"VTE_VERSION": "7600", "TERM": "xterm-256color"}, "no"),
        ({"TERM": "linux"}, "no"),
        ({"WT_SESSION": "abc"}, "yes"),
        ({"KITTY_WINDOW_ID": "1"}, "yes"),
        ({"TERM": "xterm-kitty"}, "yes"),
        ({"WEZTERM_EXECUTABLE": "/x"}, "yes"),
        ({"TERM_PROGRAM": "WezTerm"}, "yes"),
        ({"ALACRITTY_SOCKET": "/tmp/s"}, "yes"),
        ({"TERM": "alacritty"}, "yes"),
        ({"TERM_PROGRAM": "iTerm.app"}, "unknown"),
        ({"LC_TERMINAL": "iTerm2"}, "unknown"),
        ({"TERM_PROGRAM": "vscode"}, "unknown"),
        ({"KONSOLE_VERSION": "230804"}, "unknown"),
        ({"TERM": "xterm-256color"}, "unknown"),
        ({}, "unknown"),
    ],
)
def test_signals(env: dict[str, str], expected: str) -> None:
    assert guess_osc52(env) == expected


def test_an_empty_value_is_no_signal() -> None:
    assert guess_osc52({"VTE_VERSION": ""}) == "unknown"


def test_a_refusing_terminal_wins_over_an_inherited_accepting_one() -> None:
    """Apple Terminal started from inside another terminal's environment."""
    env = {"TERM_PROGRAM": "Apple_Terminal", "WT_SESSION": "x"}
    assert guess_osc52(env) == "no"
