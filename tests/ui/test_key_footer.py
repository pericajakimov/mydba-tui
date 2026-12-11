"""The two-line footer: packing rules and the widget on a real screen."""

from __future__ import annotations

import asyncio
from typing import Any

from textual.app import App, ComposeResult
from textual.screen import Screen

from mydba_tui.ui import keymap
from mydba_tui.ui.widgets.key_footer import FooterEntry, KeyFooter, build_entries, pack

# --- pure packing ---------------------------------------------------------------


def _fn(n: int, label: str, priority: int = 1) -> FooterEntry:
    return FooterEntry(f"F{n}", label, priority, True, True)


def _other(key: str, label: str, priority: int = 1) -> FooterEntry:
    return FooterEntry(key, label, priority)


def _flat(lines: list[list[FooterEntry]]) -> list[str]:
    return [e.key for line in lines for e in line]


def test_one_line_when_everything_fits() -> None:
    entries = [_fn(1, "Help"), _fn(5, "Run"), _other("Esc", "Back")]
    lines = pack(entries, 80)
    assert len(lines) == 1
    assert _flat(lines) == ["F1", "F5", "Esc"]


def test_many_function_keys_and_the_other_keys_are_on_separate_lines_when_that_fits() -> None:
    entries = [_fn(n, "Do") for n in range(1, 6)] + [_other("^S", "Save"), _other("Esc", "Back")]
    lines = pack(entries, 40)
    assert [e.key for e in lines[0]] == ["F1", "F2", "F3", "F4", "F5"]
    assert [e.key for e in lines[1]] == ["^S", "Esc"]


def test_few_function_keys_are_packed_with_the_others_line_by_line() -> None:
    entries = [_fn(1, "Help"), _fn(10, "Exit"), _other("Esc", "Back"), _other("B", "Browser")]
    lines = pack(entries, 28)
    assert [e.key for e in lines[0]] == ["F1", "F10", "Esc"]
    assert [e.key for e in lines[1]] == ["B"]


def test_lines_are_filled_in_turn_when_the_split_would_need_three_lines() -> None:
    # Function keys alone need two lines at this width, so no forced break.
    entries = [_fn(n, "Label") for n in range(1, 9)] + [_other("^S", "Save")]
    lines = pack(entries, 60)
    assert len(lines) == 2
    assert _flat(lines) == [f"F{n}" for n in range(1, 9)] + ["^S"]


def test_a_screen_with_few_keys_gets_one_line() -> None:
    lines = pack([_other("C", "Connections"), _other("F10", "Exit", 0)], 80)
    assert len(lines) == 1


def test_entries_are_dropped_by_priority_and_priority_zero_stays() -> None:
    entries = [
        _fn(1, "Help", 0),
        _fn(2, "Menu"),
        _fn(3, "Format"),
        _other("^S", "Save", 2),
        _other("^P", "Palette", 2),
        _other("Esc", "Back", 0),
    ]
    lines = pack(entries, 16)
    shown = _flat(lines)
    assert "F1" in shown and "Esc" in shown
    assert "^S" not in shown and "^P" not in shown


def test_last_entry_of_the_worst_priority_is_dropped_first() -> None:
    entries = [_other("A", "aaaa", 2), _other("B", "bbbb", 2), _other("Esc", "Back", 0)]
    # Three lines would be needed at 10 columns, so the last priority 2 entry goes.
    assert _flat(pack(entries, 10)) == ["A", "Esc"]


def test_nothing_droppable_is_clipped_not_looped() -> None:
    entries = [_other("Esc", "Back to the previous screen", 0), _other("F10", "Exit", 0)]
    lines = pack(entries, 10)
    assert lines  # returns, no endless loop


def test_build_entries_orders_function_keys_first_and_palette_last() -> None:
    active = [
        ("ctrl+s", "save_file", "Save", "^S", True),
        ("f5", "execute", "Run", "F5", True),
        ("f1", "show_help", "Help", "F1", True),
        ("escape", "go_back", "Back", "Esc", True),
        ("f10", "quit", "Exit", "F10", True),
        ("f2", "more_actions", "Menu", "F2", True),
    ]
    entries = build_entries(active, ("^P", "Palette"))
    assert [e.key for e in entries] == ["F1", "F2", "F5", "F10", "^S", "Esc", "^P"]


def test_build_entries_counts_an_action_once() -> None:
    active = [
        ("d", "show_deadlock", "Deadlock", "D", True),
        ("enter", "show_deadlock", "Deadlock", "Enter", True),
    ]
    assert len(build_entries(active)) == 1


def test_build_entries_takes_priority_from_the_key_table() -> None:
    entries = {
        e.label: e
        for e in build_entries(
            [
                ("f1", "show_help", "Help", "F1", True),
                ("ctrl+s", "save_file", "Save", "^S", True),
                ("r", "refresh", "Refresh", "R", True),
            ]
        )
    }
    assert entries["Help"].priority == 0
    assert entries["Save"].priority == 2
    assert entries["Refresh"].priority == 1


# --- the widget on a screen ---------------------------------------------------------


class _WorkspaceLike(Screen[None]):
    BINDINGS = keymap.bindings("app", "workspace")

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        """``Ctrl+N`` shows only while there are messages, as on the real app."""
        return False if action == "clear_messages" else super().check_action(action, parameters)

    def compose(self) -> ComposeResult:
        yield KeyFooter()


class _FewKeys(Screen[None]):
    BINDINGS = keymap.bindings("home", "nav.exit")

    def compose(self) -> ComposeResult:
        yield KeyFooter()


class _TestApp(App[None]):
    def __init__(self, screen: Screen[None]) -> None:
        super().__init__()
        self._first = screen

    def on_mount(self) -> None:
        self.push_screen(self._first)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "clear_messages":
            return False
        return super().check_action(action, parameters)


async def _footer_text(screen: Screen[None], width: int) -> tuple[str, int]:
    app = _TestApp(screen)
    async with app.run_test(size=(width, 24)) as pilot:
        await pilot.pause()
        footer = app.screen.query_one(KeyFooter)
        plain = footer.render().plain
        return plain, footer.size.height


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


def test_workspace_footer_shows_every_key_at_80_and_120_columns() -> None:
    wanted = [
        "F1",
        "F2",
        "F3",
        "F4",
        "F5",
        "F6",
        "F7",
        "F8",
        "F9",
        "F10",
        "^S",
        "^G",
        "^O",
        "Esc",
        "^P",
    ]
    for width in (80, 120):
        plain, height = _run(_footer_text(_WorkspaceLike(), width))
        assert height <= 2, (width, height)
        for key in wanted:
            assert key in plain, (width, key, plain)


def test_workspace_footer_function_keys_are_in_numeric_order_with_f1_first() -> None:
    plain, _ = _run(_footer_text(_WorkspaceLike(), 120))
    positions = [plain.index(f"F{n} ") for n in (1, 2, 3, 4, 5, 6, 7, 8, 9)]
    assert positions == sorted(positions)
    assert plain.startswith("F1 Help")
    assert plain.rstrip().endswith("Palette")


def test_few_keys_gives_a_one_line_footer() -> None:
    plain, height = _run(_footer_text(_FewKeys(), 100))
    assert height == 1
    assert "Connections" in plain and "F10" in plain


def test_narrow_terminal_drops_low_priority_keys_but_keeps_f1_f10_and_esc() -> None:
    plain, height = _run(_footer_text(_WorkspaceLike(), 50))
    assert height <= 2
    for key in ("F1", "F10", "Esc"):
        assert key in plain, plain
    assert "^P" not in plain


def test_hidden_upper_case_twin_and_hidden_rows_do_not_show() -> None:
    class _Process(Screen[None]):
        BINDINGS = keymap.bindings("admin.processlist", "admin.innodb")

        def compose(self) -> ComposeResult:
            yield KeyFooter()

    plain, _ = _run(_footer_text(_Process(), 120))
    assert plain.count("Kill Conn") == 1
    assert plain.count("Deadlock") == 1
