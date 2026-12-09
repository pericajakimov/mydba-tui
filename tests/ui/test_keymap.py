"""The key table (``ui/keymap.py``): clashes, protected keys, terminal limits, letters."""

from __future__ import annotations

import pytest

from mydba_tui.ui import keymap
from mydba_tui.ui.keymap import KEYMAP, PROTECTED_KEYS, SCREEN_SCOPES


def test_no_two_rows_share_a_key_on_one_screen() -> None:
    """Inside one group of scopes that are active together, a key means one thing."""
    problems = []
    for group in SCREEN_SCOPES:
        seen: dict[str, str] = {}
        for row in keymap.scope_rows(group):
            key = row.key.lower() if len(row.key) == 1 else row.key
            # The same key twice for the same action is the hidden twin pattern,
            # not a clash (admin.pane and admin.table never mix in one group).
            if key in seen and seen[key] != row.action:
                problems.append(f"{group}: {row.key} is {seen[key]} and {row.action}")
            seen[key] = row.action
    assert not problems, problems


def test_every_scope_in_screen_scopes_exists() -> None:
    known = {row.scope for row in KEYMAP}
    for group, scopes in SCREEN_SCOPES.items():
        for scope in scopes:
            assert scope in known, f"{group} names unknown scope {scope}"


def test_no_app_row_takes_a_protected_key() -> None:
    problems = []
    for row in KEYMAP:
        if row.key in PROTECTED_KEYS and row.action not in PROTECTED_KEYS[row.key]:
            problems.append(f"{row.scope}: {row.key} -> {row.action}")
    assert not problems, problems


def test_no_key_a_terminal_may_not_deliver() -> None:
    """No ``Ctrl+Shift+``, ``Shift+F``, ``Alt+`` or ``Ctrl+Tab`` (any-terminal rule)."""
    bad = [f"{r.scope}: {r.key}" for r in KEYMAP if keymap.is_forbidden_key(r.key)]
    assert not bad, bad


@pytest.mark.parametrize("key", ["ctrl+shift+f", "shift+f7", "alt+x", "ctrl+tab"])
def test_forbidden_key_check_catches_the_known_bad_keys(key: str) -> None:
    assert keymap.is_forbidden_key(key)


@pytest.mark.parametrize("key", ["f5", "ctrl+s", "shift+up", "k", "slash"])
def test_forbidden_key_check_allows_good_keys(key: str) -> None:
    assert not keymap.is_forbidden_key(key)


def test_letter_rows_build_a_shown_binding_and_a_hidden_upper_case_twin() -> None:
    built = keymap.bindings("admin.processlist")
    by_key = {b.key: b for b in built}
    for row in keymap.rows("admin.processlist"):
        assert row.key.lower() in by_key and row.key.upper() in by_key
        shown, twin = by_key[row.key.lower()], by_key[row.key.upper()]
        assert shown.show is True
        assert shown.key_display == row.key.upper()
        assert twin.show is False
        assert twin.action == shown.action


def test_non_letter_rows_build_one_binding() -> None:
    built = keymap.bindings("workspace")
    assert [b.key for b in built if b.key == "f5"] == ["f5"]
    f5 = next(b for b in built if b.key == "f5")
    assert f5.priority is True
    assert f5.key_display == "F5"
    ctrl_s = next(b for b in built if b.key == "ctrl+s")
    assert ctrl_s.key_display == "^S"


def test_every_letter_binding_is_in_both_cases() -> None:
    """Rule: all letter keys are case-insensitive."""
    for scope in {row.scope for row in KEYMAP}:
        keys = {b.key for b in keymap.bindings(scope)}
        for key in keys:
            if len(key) == 1 and key.isalpha():
                assert key.lower() in keys and key.upper() in keys, (scope, key)


def test_reserved_row_is_not_bound_but_blocks_the_letter() -> None:
    assert keymap.bindings("module.settings") == []
    reserved = [r for r in KEYMAP if r.source == "reserved"]
    assert [(r.key, r.scope) for r in reserved] == [("s", "module.settings")]


def test_module_letters_are_the_same_everywhere() -> None:
    letters = {row.scope: row.key for row in KEYMAP if row.scope.startswith("module.")}
    assert letters == {
        "module.browser": "b",
        "module.administration": "a",
        "module.monitoring": "m",
        "module.workspace": "w",
        "module.connections": "c",
        "module.settings": "s",
    }


def test_a_screen_does_not_bind_the_key_of_its_own_module() -> None:
    assert "b" not in {b.key for b in keymap.bindings(*SCREEN_SCOPES["browser"])}
    assert "a" not in {b.key for b in keymap.bindings(*SCREEN_SCOPES["administration:table"])}
    assert "m" not in {b.key for b in keymap.bindings(*SCREEN_SCOPES["monitoring"])}


def test_kill_keys_are_the_agreed_letters() -> None:
    """K kills a connection (or the blocker), Q kills a query; no row uses `s`/`w` for them."""
    process = {r.key: r.action for r in keymap.rows("admin.processlist")}
    assert process["k"] == "kill_connection"
    assert process["q"] == "kill_query"
    assert process["h"] == "toggle_sleeping"
    assert process["t"] == "open_in_workspace"
    assert "s" not in process and "w" not in process


def test_footer_texts() -> None:
    assert keymap.footer_key("f5") == "F5"
    assert keymap.footer_key("ctrl+s") == "^S"
    assert keymap.footer_key("escape") == "Esc"
    assert keymap.footer_key("k") == "K"
    assert keymap.reference_key("ctrl+shift+left") == "Ctrl+Shift+Left"
    assert keymap.reference_key("pageup") == "PgUp"


def test_keys_by_footer_priority_zero_are_the_always_visible_ones() -> None:
    always = {r.key for r in KEYMAP if r.footer_priority == 0}
    assert always == {"f1", "escape", "f10"}


def test_each_scope_group_lists_f1_through_the_app_scope() -> None:
    """F1 help is on every screen (the app scope is in every group)."""
    for group, scopes in SCREEN_SCOPES.items():
        assert "app" in scopes, group
