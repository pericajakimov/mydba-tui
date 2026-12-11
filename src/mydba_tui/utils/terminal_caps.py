"""
What can be told about the user's terminal from the environment.

There is no answer from a terminal to an OSC 52 clipboard write, so ``mydba``
cannot see whether a copy arrived. It can only judge from signals that the
terminal leaves in the environment. Over ssh or AWS SSM most of these are not
sent to the server (ssh sends ``TERM`` and, where the server allows it,
``LC_*``), so there the answer is often ``unknown``.

The signals are from public sources (``docs/23-key-reference.md`` lists what was
tested and what is only documented), and are plain data here so a correction is
one line. A pure function of the environment mapping: tested without a terminal.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

Osc52 = Literal["yes", "no", "unknown"]

# (variable, value or None for "any value", answer). First match wins; the
# refusing terminals come first.
_SIGNALS: tuple[tuple[str, str | None, Osc52], ...] = (
    ("TERM_PROGRAM", "Apple_Terminal", "no"),
    ("VTE_VERSION", None, "no"),  # GNOME Terminal and other VTE terminals
    ("TERM", "linux", "no"),  # the Linux console
    ("WT_SESSION", None, "yes"),  # Windows Terminal
    ("KITTY_WINDOW_ID", None, "yes"),
    ("TERM", "xterm-kitty", "yes"),
    ("WEZTERM_EXECUTABLE", None, "yes"),
    ("TERM_PROGRAM", "WezTerm", "yes"),
    ("ALACRITTY_SOCKET", None, "yes"),
    ("ALACRITTY_LOG", None, "yes"),
    ("TERM", "alacritty", "yes"),
    # iTerm2 accepts it only when "Applications in terminal may access clipboard"
    # is on; the setting cannot be seen, so these are explicitly unknown.
    ("TERM_PROGRAM", "iTerm.app", "unknown"),
    ("LC_TERMINAL", "iTerm2", "unknown"),
)


def guess_osc52(env: Mapping[str, str]) -> Osc52:
    """Does the user's terminal accept an OSC 52 clipboard write?

    Returns:
        ``"yes"`` or ``"no"`` when a known signal is present, else ``"unknown"``
        (VS Code, Konsole, a bare ``TERM=xterm-256color`` over ssh, and so on).
    """
    for name, value, answer in _SIGNALS:
        have = env.get(name)
        if have is None or have == "":
            continue
        if value is None or have == value:
            return answer
    return "unknown"
