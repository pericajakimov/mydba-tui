"""
The copy actions (``G`` and ``F``) for a screen, a view or a detail modal.

A view that can be copied mixes in ``CopyMixin`` and answers ``copy_doc()`` from
the data it already holds (``renderers/copy_text.py`` builds the text). The mixin
does the rest: it waits for loads that are still running, puts the text on the
clipboard (``ui/clipboard.py``) or saves it to a file, and shows one message that
says what happened.

Rules (project notes): attribute names start with ``_cp_`` (Textual reserves many
plain names), and there are no ``on_*`` handlers here (a mixin handler runs for
every class in the MRO); the timer is stopped from ``_on_unmount``.
"""

from __future__ import annotations

import re
import time
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from rich.text import Text as RichText
from textual.content import Content
from textual.widgets import Static

from mydba_tui.logging.actions import log_copy
from mydba_tui.renderers.copy_text import CopyDoc, markup_to_plain
from mydba_tui.ui import keymap
from mydba_tui.ui.clipboard import ClipboardResult, ClipboardState, put
from mydba_tui.ui.errors import notify_failure
from mydba_tui.ui.widgets.confirm_dialog import ConfirmDialog
from mydba_tui.ui.widgets.file_prompt import FilePromptScreen

TOAST_SECONDS = 4
WARNING_SECONDS = 8
WAIT_TOAST_SECONDS = 3
WAIT_LIMIT_SECONDS = 30.0
POLL_SECONDS = 0.2


def _key_text(action: str, fallback: str) -> str:
    """The key of an action as the footer writes it (from the keymap)."""
    for row in keymap.KEYMAP:
        if row.action == action:
            return row.footer_text
    return fallback


def static_plain(widget: Static) -> str:
    """The text a ``Static`` shows now (markup stripped), or empty for anything else.

    Reads ``Static.content``, the value it was last given: a markup string, a
    ``Content`` or a Rich ``Text``.
    """
    content = widget.content
    if isinstance(content, str):
        return markup_to_plain(content)
    if isinstance(content, Content | RichText):
        return content.plain
    return ""


def file_safe(label: str) -> str:
    """A label as a file name part: letters, digits, dots and dashes only."""
    cleaned = re.sub(r"[^A-Za-z0-9.]+", "-", label).strip("-")
    return cleaned.lower() or "copy"


def proposed_file_name(doc: CopyDoc, now: datetime | None = None) -> str:
    """``mydba-<view>-<yyyymmdd-hhmmss>.sql`` (SQL text) or ``.txt``."""
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    extension = ".sql" if doc.kind == "sql" else ".txt"
    return f"mydba-{file_safe(doc.label)}-{stamp}{extension}"


def copy_message(doc: CopyDoc, result: ClipboardResult, mode: str = "auto") -> tuple[str, str, int]:
    """The message after a copy: ``(text, severity, timeout)``.

    Green (``information``) when the copy was accepted or sent to a terminal that
    may take it; a ``warning`` when the text is only in ``mydba``'s clipboard or
    the copy is incomplete. Key names come from the keymap.
    """
    save = _key_text("save_view", "F")
    count = len(doc.text)
    head = f"Copied {doc.label} ({count:,} chars)."
    severity = "information"
    timeout = TOAST_SECONDS
    tail = ""
    if result.state is ClipboardState.UNKNOWN:
        tail = f" Sent to the terminal. If it does not arrive: {save} saves it to a file."
    elif result.state is ClipboardState.REFUSED:
        severity = "warning"
        timeout = WARNING_SECONDS
        if result.oversize:
            size = max(1, round(len(doc.text.encode("utf-8")) / 1024))
            tail = (
                f" Only in mydba's clipboard: too large for the terminal ({size} KB)."
                f" {save} saves it to a file."
            )
        elif result.tmux_blocked:
            tail = (
                " Only in mydba's clipboard: tmux does not pass it on"
                " (set -g set-clipboard on). Ctrl+V pastes it here;"
                f" {save} saves it to a file."
            )
        elif mode == "off":
            tail = (
                " Only in mydba's clipboard (clipboard: off)."
                f" Ctrl+V pastes it here; {save} saves it to a file."
            )
        elif mode == "local":
            tail = (
                " Only in mydba's clipboard (no local clipboard tool works here)."
                f" Ctrl+V pastes it here; {save} saves it to a file."
            )
        else:
            tail = (
                " Only in mydba's clipboard (this terminal does not take a copy from the app)."
                f" Ctrl+V pastes it inside mydba; {save} saves it to a file."
            )
    if not doc.complete:
        severity = "warning"
        timeout = WARNING_SECONDS
        tail += " Incomplete: some data did not load."
    return head + tail, severity, timeout


class CopyMixin:
    """The ``G`` (copy) and ``F`` (save to a file) actions.

    A host overrides ``copy_doc`` and, when it loads data, ``copy_loads`` (the
    loads that must finish first) and ``copy_prepare`` (start a load that only
    the copy needs). Mix it in before the Textual base class.
    """

    _cp_timer: Any = None
    _cp_action: str = "copy"
    _cp_waited: float = 0.0

    # --- What a host provides ---

    def copy_doc(self) -> CopyDoc | None:
        """The text to copy, or ``None`` when there is nothing."""
        raise NotImplementedError

    def copy_loads(self) -> Sequence[Any]:
        """``BackgroundLoad`` objects that must finish before the copy."""
        return ()

    def copy_prepare(self) -> None:
        """Start a load that only the copy needs (default: nothing)."""

    def copy_missing(self) -> str:
        """The message when there is nothing to copy."""
        return "Nothing to copy."

    # --- The actions ---

    def action_copy_view(self) -> None:
        """``G``: copy to the clipboard."""
        self._cp_request("copy")

    def action_save_view(self) -> None:
        """``F``: save to a file."""
        self._cp_request("save")

    # --- Internals ---

    def _cp_host(self) -> Any:
        return self

    def _cp_busy(self) -> bool:
        return any(getattr(load, "running", False) for load in self.copy_loads())

    def _cp_request(self, action: str) -> None:
        host = self._cp_host()
        if self._cp_timer is not None:
            self._cp_cancel()
            host.notify("Copy cancelled.", timeout=WAIT_TOAST_SECONDS)
            return
        self.copy_prepare()
        if self._cp_busy():
            host.notify("Waiting for the data to copy it.", timeout=WAIT_TOAST_SECONDS)
            self._cp_action = action
            self._cp_waited = 0.0
            self._cp_timer = host.set_interval(POLL_SECONDS, self._cp_poll)
            return
        self._cp_run(action, incomplete=False)

    def _cp_poll(self) -> None:
        self._cp_waited += POLL_SECONDS
        busy = self._cp_busy()
        if busy and self._cp_waited < WAIT_LIMIT_SECONDS:
            return
        action = self._cp_action
        self._cp_cancel()
        self._cp_run(action, incomplete=busy)

    def _cp_cancel(self) -> None:
        timer, self._cp_timer = self._cp_timer, None
        if timer is not None:
            timer.stop()

    def _on_unmount(self, event: Any = None) -> None:
        """Stop a pending wait when the host goes away (runs next to the host's own)."""
        self._cp_cancel()

    def _cp_run(self, action: str, *, incomplete: bool) -> None:
        host = self._cp_host()
        doc = self.copy_doc()
        if doc is None or not doc.text.strip():
            host.notify(self.copy_missing(), severity="warning", timeout=TOAST_SECONDS)
            return
        if incomplete:
            doc = replace(doc, complete=False)
        if action == "save":
            self._cp_save(doc)
        else:
            self._cp_copy(doc)

    def _cp_copy(self, doc: CopyDoc) -> None:
        host = self._cp_host()
        mode = getattr(getattr(host.app, "settings", None), "clipboard", "auto")
        view = type(host).__name__

        def done(result: ClipboardResult, ms: float) -> None:
            text, severity, timeout = copy_message(doc, result, str(mode))
            host.notify(text, severity=severity, timeout=timeout, markup=False)
            log_copy(
                view=view,
                action="copy",
                chars=len(doc.text),
                state=result.state.value,
                via=result.via,
                ms=ms,
                complete=doc.complete,
            )

        put(host.app, doc.text, str(mode), done)

    def _cp_save(self, doc: CopyDoc) -> None:
        host = self._cp_host()

        def chosen(path: str) -> None:
            host.call_after_refresh(self._cp_write_file, doc, path)

        host.app.push_screen(
            FilePromptScreen("Save copy as:", chosen, initial_name=proposed_file_name(doc))
        )

    def _cp_write_file(self, doc: CopyDoc, path: str) -> None:
        host = self._cp_host()
        target = Path(path)
        if target.exists():

            def answer(overwrite: bool | None) -> None:
                if overwrite:
                    self._cp_write_now(doc, target)

            host.app.push_screen(ConfirmDialog(f"{target} exists. Overwrite it?"), answer)
            return
        self._cp_write_now(doc, target)

    def _cp_write_now(self, doc: CopyDoc, target: Path) -> None:
        host = self._cp_host()
        started = time.perf_counter()
        try:
            target.write_text(doc.text + "\n", encoding="utf-8")
        except OSError as exc:
            notify_failure(host, "Save failed", exc, "copy.save")
            return
        severity = "information" if doc.complete else "warning"
        suffix = "" if doc.complete else " Incomplete: some data did not load."
        host.notify(
            f"Saved {doc.label} to {target}.{suffix}",
            severity=severity,
            timeout=TOAST_SECONDS,
            markup=False,
        )
        log_copy(
            view=type(host).__name__,
            action="save",
            chars=len(doc.text),
            state="saved",
            via="file",
            ms=(time.perf_counter() - started) * 1000,
            complete=doc.complete,
        )
