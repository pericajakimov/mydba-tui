"""
Ways to put text on a clipboard, as plain functions.

* the OSC 52 escape sequence (the terminal sets the clipboard of the machine it
  runs on, also when ``mydba`` runs on a server), with the wrapping ``tmux``
  needs;
* a local tool (``pbcopy``, ``wl-copy``, ``xclip``, ``xsel``), only where one can
  work: a headless server has no display, so no tool is tried there.

The environment, ``shutil.which`` and the process runners are passed in, so the
choices are tested without a desktop. Nothing here imports Textual.
"""

from __future__ import annotations

import base64
import subprocess
from collections.abc import Callable, Mapping
from typing import Literal

MAX_OSC52_BYTES = 74_000
"""Largest text sent as OSC 52 (UTF-8 bytes). About 99,000 base64 characters, below
the 100,000 character limit xterm documents; the other terminals are measured in the
terminal test round (``docs/24-terminal-test-plan.md``)."""

TMUX_PASSTHROUGH_PREFIX = "\x1bPtmux;"
TMUX_PASSTHROUGH_SUFFIX = "\x1b\\"


def osc52_sequence(text: str) -> str:
    """The OSC 52 sequence that sets the clipboard to ``text`` (UTF-8, base64)."""
    payload = base64.b64encode(text.encode("utf-8")).decode("ascii")
    return f"\x1b]52;c;{payload}\x07"


def tmux_wrap(sequence: str) -> str:
    """Wrap an escape sequence so ``tmux`` passes it to the outer terminal.

    Every ESC inside is doubled, as tmux's passthrough requires. It works only when
    tmux has ``allow-passthrough on``.
    """
    return TMUX_PASSTHROUGH_PREFIX + sequence.replace("\x1b", "\x1b\x1b") + TMUX_PASSTHROUGH_SUFFIX


def fits_osc52(text: str) -> bool:
    """True when the text is small enough to send as OSC 52."""
    return len(text.encode("utf-8")) <= MAX_OSC52_BYTES


def choose_tool(
    system: str, env: Mapping[str, str], which: Callable[[str], str | None]
) -> list[str] | None:
    """The local clipboard command for this machine, or ``None``.

    Args:
        system: ``platform.system()`` (``Darwin``, ``Linux``, ...).
        env: The environment.
        which: ``shutil.which``.

    Returns:
        The command (it reads the text from stdin), or ``None`` when no tool can
        work here: another system, no display (a headless server), or no tool
        installed.
    """
    if system == "Darwin":
        return ["pbcopy"] if which("pbcopy") else None
    if system != "Linux":
        return None
    if env.get("WAYLAND_DISPLAY") and which("wl-copy"):
        return ["wl-copy"]
    if env.get("DISPLAY"):
        if which("xclip"):
            return ["xclip", "-selection", "clipboard", "-in"]
        if which("xsel"):
            return ["xsel", "--clipboard", "--input"]
    return None


def write_tool(
    command: list[str],
    text: str,
    timeout: float = 2.0,
    popen: Callable[..., subprocess.Popen[bytes]] = subprocess.Popen,
) -> bool:
    """Run a clipboard command with the text on stdin; True when it succeeded.

    Runs for at most ``timeout`` seconds. ``xclip`` and ``wl-copy`` fork a helper
    that keeps the selection and let the first process go at once, so the standard
    streams are detached. Errors are not raised (the caller logs them).
    """
    try:
        process = popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        process.communicate(text.encode("utf-8"), timeout=timeout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return False
    return process.returncode == 0


TmuxForwarding = Literal["relay", "passthrough", "none", "unknown"]
"""``relay``: tmux relays a program's sequence (``set-clipboard on``). ``passthrough``:
it passes a wrapped sequence on (``allow-passthrough``). ``none``: neither is on.
``unknown``: the options could not be read."""


def tmux_forwarding(run: Callable[[list[str]], str | None]) -> TmuxForwarding:
    """How ``tmux`` handles a clipboard sequence from a program in a pane.

    Args:
        run: Runs a command and returns its stdout, or ``None`` when it failed
            (no ``tmux`` binary, a timeout, a non-zero exit).
    """
    clipboard = run(["tmux", "show-options", "-sv", "set-clipboard"])
    passthrough = run(["tmux", "show-options", "-pv", "allow-passthrough"])
    if passthrough is None:
        passthrough = run(["tmux", "show-options", "-gv", "allow-passthrough"])
    if clipboard is not None and clipboard.strip() == "on":
        return "relay"
    if passthrough is not None and passthrough.strip() in ("on", "all"):
        return "passthrough"
    if clipboard is None and passthrough is None:
        return "unknown"
    return "none"
