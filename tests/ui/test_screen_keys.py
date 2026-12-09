"""Keys on the real screens: module hops, kill keys, typing in inputs, no stray bindings."""

from __future__ import annotations

import asyncio
import functools
import re
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from textual.widgets import DataTable, Input

import mydba_tui.ui.screens.administration as admin
from mydba_tui.app import MyDBAApp
from mydba_tui.ui import keymap
from mydba_tui.ui.screens.administration import AdministrationScreen
from mydba_tui.ui.screens.groups import GroupsScreen
from mydba_tui.ui.screens.home import HomeScreen
from mydba_tui.ui.screens.main_workspace import MainWorkspaceScreen
from mydba_tui.ui.screens.monitoring import MonitoringScreen
from mydba_tui.ui.screens.profiles import ProfilesScreen
from mydba_tui.ui.screens.workspace import WorkspaceScreen


def sync(fn: Callable[..., Awaitable[None]]) -> Callable[..., None]:
    """Run an async test body (the project has no async pytest plugin)."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> None:
        asyncio.run(fn(*args, **kwargs))

    return wrapper


def _tops(app: MyDBAApp) -> str:
    return type(app.screen).__name__


# --- the table is the only place that declares keys ---


def test_no_binding_is_declared_outside_the_key_table() -> None:
    """Keys are added in ``ui/keymap.py`` and the key reference, never directly."""
    root = Path(keymap.__file__).parent.parent
    offenders = []
    for path in root.rglob("*.py"):
        if path.name == "keymap.py":
            continue
        if re.search(r"\bBinding\(", path.read_text(encoding="utf-8")):
            offenders.append(str(path.relative_to(root)))
    assert offenders == []


@pytest.mark.parametrize(
    ("cls", "group"),
    [
        (HomeScreen, "home"),
        (MainWorkspaceScreen, "browser"),
        (MonitoringScreen, "monitoring"),
        (ProfilesScreen, "profiles"),
        (GroupsScreen, "groups"),
    ],
)
def test_screen_bindings_are_the_rows_of_its_scopes(cls: Any, group: str) -> None:
    got = {(b.key, b.action) for b in cls.BINDINGS}
    want = {(b.key, b.action) for b in keymap.screen_bindings(group)}
    assert got == want


def test_the_administration_screen_has_every_module_key_but_its_own() -> None:
    by_key = {b.key: b.action for b in AdministrationScreen.BINDINGS}
    assert by_key["b"] == "goto_browser"
    assert by_key["m"] == "goto_monitoring"
    assert by_key["w"] == "goto_workspace"
    assert by_key["c"] == "goto_connections"
    assert "a" not in by_key
    assert by_key["x"] == "reconnect" and by_key["escape"] == "go_back"


def test_every_bound_action_exists_on_the_class_that_binds_it() -> None:
    classes: dict[str, list[Any]] = {
        "app": [MyDBAApp],
        "workspace": [WorkspaceScreen],
        "home": [HomeScreen],
        "browser": [MainWorkspaceScreen],
        "administration": [AdministrationScreen],
        "monitoring": [MonitoringScreen],
        "profiles": [ProfilesScreen],
        "groups": [GroupsScreen],
        "admin.table": [admin.LiveTableView],
        "admin.live": [admin.ProcessListView],
        "admin.pane": [admin.ReplicationView, admin.InnoDbStatusView],
        "admin.processlist": [admin.ProcessListView],
        "admin.transactions": [admin.TransactionsView],
        "admin.locks": [admin.LocksView, admin.MetadataLocksView],
        "admin.innodb": [admin.InnoDbStatusView],
        "admin.topqueries": [admin.TopQueriesView],
        "editor": [],
        "nav.back": [AdministrationScreen, MonitoringScreen, ProfilesScreen],
        "nav.exit": [HomeScreen, MainWorkspaceScreen, AdministrationScreen, ProfilesScreen],
        "module.browser": [MainWorkspaceScreen, AdministrationScreen],
        "module.administration": [MainWorkspaceScreen, MonitoringScreen],
        "module.monitoring": [MainWorkspaceScreen, AdministrationScreen],
        "module.workspace": [MainWorkspaceScreen, AdministrationScreen],
        "module.connections": [MainWorkspaceScreen, AdministrationScreen],
    }
    missing = []
    for row in keymap.KEYMAP:
        if not row.action or row.action.startswith("app.") or row.scope not in classes:
            continue
        for cls in classes[row.scope]:
            if not hasattr(cls, f"action_{row.action}"):
                missing.append(f"{row.scope}: {cls.__name__} lacks action_{row.action}")
    assert missing == []


# --- module keys on the real screens ---


@sync
async def test_module_keys_hop_between_the_real_modules_and_esc_lands_on_the_browser() -> None:
    app = MyDBAApp()
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause(0.5)
        browser = MainWorkspaceScreen()
        app.push_screen(browser)
        await pilot.pause(0.5)
        for key, expected in (
            ("a", "AdministrationScreen"),
            ("m", "MonitoringScreen"),
            ("b", "MainWorkspaceScreen"),
            ("M", "MonitoringScreen"),
            ("a", "AdministrationScreen"),
            ("w", "WorkspaceScreen"),
        ):
            await pilot.press(key)
            await pilot.pause(0.4)
            assert _tops(app) == expected, key
            if expected == "WorkspaceScreen":
                break
        # From the Workspace (no letter keys there) the F2 menu has the same letters.
        await pilot.press("f2", "a")
        await pilot.pause(0.6)
        assert _tops(app) == "AdministrationScreen"
        await pilot.press("escape")
        await pilot.pause(0.4)
        assert app.screen is browser


@sync
async def test_the_module_letter_of_the_screen_you_are_on_does_nothing() -> None:
    app = MyDBAApp()
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause(0.5)
        app.push_screen(MainWorkspaceScreen())
        await pilot.pause(0.5)
        await pilot.press("a")
        await pilot.pause(0.4)
        stack = list(app.screen_stack)
        await pilot.press("a")
        await pilot.pause(0.3)
        assert list(app.screen_stack) == stack


@sync
async def test_c_goes_to_connections_from_a_module() -> None:
    app = MyDBAApp()
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause(0.5)
        app.push_screen(MainWorkspaceScreen())
        await pilot.pause(0.5)
        await pilot.press("m")
        await pilot.pause(0.4)
        await pilot.press("c")
        await pilot.pause(0.4)
        assert _tops(app) == "ProfilesScreen"


# --- letters never hijack typing ---


@sync
async def test_typing_in_the_filter_runs_no_action_and_hops_nowhere(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Priority ``R`` and every other letter key: a focused input gets the key first."""
    calls: list[str] = []
    for name in ("refresh", "toggle_live", "cycle_interval", "toggle_sleeping", "kill_query"):
        monkeypatch.setattr(
            admin.ProcessListView, f"action_{name}", lambda self, n=name: calls.append(n)
        )
    for name in ("kill_connection", "open_in_workspace"):
        monkeypatch.setattr(
            admin.ProcessListView, f"action_{name}", lambda self, n=name: calls.append(n)
        )
    monkeypatch.setattr(
        AdministrationScreen, "action_reconnect", lambda self: calls.append("reconnect")
    )
    app = MyDBAApp()
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause(0.5)
        app.push_screen(MainWorkspaceScreen())
        await pilot.pause(0.5)
        await pilot.press("a")
        await pilot.pause(0.6)
        assert _tops(app) == "AdministrationScreen"
        stack = list(app.screen_stack)
        view = app.screen.query_one(admin.ProcessListView)
        view.query_one(DataTable).focus()  # the grid has focus, as after Tab from the tab bar
        await pilot.press("slash")
        await pilot.pause(0.2)
        before = list(calls)
        calls.clear()
        typed = "rkqlihtxabmwcsRKQLIHTXABMWCS"
        await pilot.press(*typed)
        await pilot.pause(0.3)
        box = view.query_one(Input)
        assert box.has_focus
        assert box.value == typed
        assert calls == [], (before, calls)
        assert list(app.screen_stack) == stack


@sync
async def test_typing_in_a_profile_form_runs_no_action() -> None:
    from mydba_tui.config.profiles import load_profile_groups
    from mydba_tui.ui.screens.profile_form import ProfileFormScreen

    app = MyDBAApp()
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause(0.5)
        form = ProfileFormScreen(None, load_profile_groups())
        app.push_screen(form)
        await pilot.pause(0.5)
        field = next(iter(form.query(Input)))
        field.focus()
        await pilot.press(*"abmwcsx")
        await pilot.pause(0.2)
        assert field.value == "abmwcsx"
        assert isinstance(app.screen, ProfileFormScreen)


# --- kill keys ---


def _letters(cls: Any) -> dict[str, str]:
    return {b.key: b.action for b in cls.BINDINGS}


def test_process_list_kill_keys_in_both_cases() -> None:
    keys = _letters(admin.ProcessListView)
    for key in ("k", "K"):
        assert keys[key] == "kill_connection"
    for key in ("q", "Q"):
        assert keys[key] == "kill_query"
    assert keys["h"] == "toggle_sleeping" and keys["H"] == "toggle_sleeping"
    assert keys["t"] == "open_in_workspace" and keys["T"] == "open_in_workspace"
    assert "s" not in keys and "w" not in keys


def test_other_tabs_kill_the_connection_or_the_blocker_with_k_in_both_cases() -> None:
    for cls, action in (
        (admin.TransactionsView, "kill_connection"),
        (admin.LocksView, "kill_blocker"),
        (admin.MetadataLocksView, "kill_blocker"),
    ):
        keys = _letters(cls)
        assert keys["k"] == action and keys["K"] == action, cls.__name__
        assert "q" not in keys and "Q" not in keys, cls.__name__


def test_t_replaces_w_for_to_workspace_on_every_tab_that_has_it() -> None:
    for cls in (
        admin.ProcessListView,
        admin.TransactionsView,
        admin.InnoDbStatusView,
        admin.TopQueriesView,
    ):
        keys = _letters(cls)
        assert keys["t"] == "open_in_workspace" and keys["T"] == "open_in_workspace"
        assert "w" not in keys and "W" not in keys


def test_the_kill_actions_confirm_the_right_kind(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[bool] = []
    monkeypatch.setattr(
        admin.ProcessListView, "_confirm_kill", lambda self, *, query_only: seen.append(query_only)
    )
    view = admin.ProcessListView()
    view.action_kill_query()
    view.action_kill_connection()
    assert seen == [True, False]


def test_groups_move_keys_are_shift_arrows() -> None:
    keys = _letters(GroupsScreen)
    assert keys["shift+up"] == "move_up" and keys["shift+down"] == "move_down"
    assert "u" not in keys and "n" not in keys
    assert keys["a"] == "add_group" and keys["A"] == "add_group"


def test_pane_titles_no_longer_list_keys() -> None:
    source = Path(admin.__file__).read_text(encoding="utf-8")
    assert "focused — R refresh" not in source
