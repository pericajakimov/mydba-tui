"""
How a copy reaches the clipboard, and what is known about whether it did.

``put`` keeps the text in Textual's own clipboard (``Ctrl+V`` pastes it inside
``mydba``), sends it to the terminal with OSC 52 (the terminal sets the clipboard
of the machine it runs on, also when ``mydba`` runs on a server over ssh or AWS
SSM), and writes it with a local tool where one can work. No terminal answers an
OSC 52 write, so the result is a *state*, not a promise:

* ``ACCEPTED``: a local tool wrote it, or the terminal is known (or declared by
  ``clipboard: osc52``) to accept it;
* ``UNKNOWN``: sent, and nothing says whether the terminal took it;
* ``REFUSED``: only ``mydba``'s own clipboard has it (the terminal is known to
  refuse, ``tmux`` cannot pass it on, the text is too large, or the mode keeps it
  inside ``mydba``).

``docs/23-key-reference.md`` explains the modes. The pieces that depend on the
machine (environment, ``which``, the process runners) are passed in through
``ClipboardEnv`` so the decisions are tested without a terminal.

``App._clipboard`` and ``App._driver`` are private names of the pinned Textual
version (Textual has no public "set the clipboard, send nothing"); a test fails
if an upgrade changes them (``tests/ui/test_clipboard.py``).
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from mydba_tui.config.defaults import CLIPBOARD_MODES, DEFAULT_CLIPBOARD
from mydba_tui.utils.clipboard_tools import (
    TmuxForwarding,
    choose_tool,
    fits_osc52,
    osc52_sequence,
    tmux_forwarding,
    tmux_wrap,
    write_tool,
)
from mydba_tui.utils.terminal_caps import Osc52, guess_osc52


class ClipboardState(Enum):
    """What is known about where a copy went."""

    ACCEPTED = "accepted"
    UNKNOWN = "unknown"
    REFUSED = "refused"


@dataclass(frozen=True)
class ClipboardResult:
    """The outcome of one copy."""

    state: ClipboardState
    oversize: bool = False
    """The text was over the OSC 52 size limit, so no sequence was sent."""
    tmux_blocked: bool = False
    """Inside ``tmux`` that cannot pass the sequence on."""
    via: str = "own"
    """The ways used, for ``app.log`` (``own+osc52+pbcopy``)."""


def _tmux_run(command: list[str]) -> str | None:
    """Run a ``tmux`` query: stdout, or ``None`` when it failed."""
    try:
        done = subprocess.run(  # noqa: S603
            command, capture_output=True, text=True, timeout=1.0, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


@dataclass
class ClipboardEnv:
    """The machine facts a copy depends on (replaceable in tests)."""

    env: Mapping[str, str] = field(default_factory=lambda: dict(os.environ))
    system: str = field(default_factory=platform.system)
    which: Callable[[str], str | None] = shutil.which
    tmux_run: Callable[[list[str]], str | None] = _tmux_run
    tool_writer: Callable[[list[str], str], bool] | None = None
    """Runs a clipboard command (default: ``write_tool``, looked up when used)."""

    @property
    def in_tmux(self) -> bool:
        return bool(self.env.get("TMUX"))


@dataclass(frozen=True)
class Gathered:
    """What the slow part found out (it may run on a worker thread)."""

    local_tool: str = ""
    """Name of the local tool that wrote the text, or empty."""
    tmux: TmuxForwarding | None = None
    """How ``tmux`` handles a sequence, or ``None`` outside ``tmux``."""


_tmux_cache: dict[str, TmuxForwarding] = {}


def reset_cache() -> None:
    """Forget what was read from ``tmux`` (tests; the user may change its config)."""
    _tmux_cache.clear()


def normalize_mode(mode: str) -> str:
    """One of ``CLIPBOARD_MODES``; anything else is ``auto``."""
    mode = (mode or "").strip().lower()
    return mode if mode in CLIPBOARD_MODES else DEFAULT_CLIPBOARD


def gather(text: str, mode: str, machine: ClipboardEnv) -> Gathered:
    """The slow part: ask ``tmux`` and run the local tool (blocking; run on a worker)."""
    mode = normalize_mode(mode)
    tmux: TmuxForwarding | None = None
    if mode in ("auto", "osc52") and machine.in_tmux:
        cached = _tmux_cache.get("forwarding")
        if cached is None:
            cached = tmux_forwarding(machine.tmux_run)
            _tmux_cache["forwarding"] = cached
        tmux = cached
    local_tool = ""
    if mode in ("auto", "local"):
        command = choose_tool(machine.system, machine.env, machine.which)
        writer = machine.tool_writer or write_tool
        if command is not None and writer(command, text):
            local_tool = command[0]
    return Gathered(local_tool=local_tool, tmux=tmux)


def decide_state(
    mode: str, gathered: Gathered, guess: Osc52, *, oversize: bool = False
) -> ClipboardState:
    """The state of a copy, from the mode and what was found out."""
    mode = normalize_mode(mode)
    if gathered.local_tool:
        return ClipboardState.ACCEPTED
    if mode in ("off", "local"):
        return ClipboardState.REFUSED
    if oversize or gathered.tmux == "none":
        return ClipboardState.REFUSED
    if mode == "osc52":
        return ClipboardState.ACCEPTED
    if guess == "yes":
        return ClipboardState.ACCEPTED
    if guess == "no":
        return ClipboardState.REFUSED
    return ClipboardState.UNKNOWN


def _store(app: Any, text: str) -> None:
    """Keep the text in Textual's own clipboard without sending anything."""
    app._clipboard = text


def _send_sequences(app: Any, text: str, gathered: Gathered) -> list[str]:
    """Send the OSC 52 sequence (plain, and wrapped for ``tmux`` when it needs that)."""
    sent = ["osc52"]
    app.copy_to_clipboard(text)  # public: stores the text and writes the plain sequence
    if gathered.tmux == "passthrough":
        driver = getattr(app, "_driver", None)
        if driver is not None:
            driver.write(tmux_wrap(osc52_sequence(text)))
            sent.append("tmux-passthrough")
    return sent


def finish(
    app: Any, text: str, mode: str, gathered: Gathered, machine: ClipboardEnv
) -> ClipboardResult:
    """The quick part, on the UI thread: store, send the sequences, decide the state."""
    mode = normalize_mode(mode)
    oversize = mode in ("auto", "osc52") and not fits_osc52(text)
    via = ["own"]
    if mode in ("auto", "osc52") and not oversize:
        via = ["own", *_send_sequences(app, text, gathered)]
    else:
        _store(app, text)
    if gathered.local_tool:
        via.append(gathered.local_tool)
    state = decide_state(mode, gathered, guess_osc52(machine.env), oversize=oversize)
    return ClipboardResult(
        state=state,
        oversize=oversize and not gathered.local_tool,
        tmux_blocked=gathered.tmux == "none" and not gathered.local_tool,
        via="+".join(via),
    )


def put(
    app: Any,
    text: str,
    mode: str,
    done: Callable[[ClipboardResult, float], None],
    machine: ClipboardEnv | None = None,
) -> None:
    """Copy ``text`` and call ``done(result, ms)`` on the UI thread.

    The text goes into Textual's clipboard at once. The slow part (``tmux`` options,
    the local tool) runs on a worker thread; with nothing slow to do, ``done`` is
    called before ``put`` returns.
    """
    machine = machine or ClipboardEnv()
    mode = normalize_mode(mode)
    started = time.perf_counter()
    _store(app, text)

    def complete(gathered: Gathered) -> None:
        result = finish(app, text, mode, gathered, machine)
        done(result, (time.perf_counter() - started) * 1000)

    slow = (mode in ("auto", "osc52") and machine.in_tmux) or (
        mode in ("auto", "local") and choose_tool(machine.system, machine.env, machine.which)
    )
    if not slow:
        complete(Gathered())
        return

    def work() -> None:
        gathered = gather(text, mode, machine)
        app.call_from_thread(complete, gathered)

    app.run_worker(work, name="copy-text", thread=True, exit_on_error=False)
