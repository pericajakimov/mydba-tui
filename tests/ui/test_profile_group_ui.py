"""Tests for the group drop-down options, group colours and the status line."""

from mydba_tui.models.profile import Profile, ProfileGroup, default_profile_groups
from mydba_tui.server import ServerInfo
from mydba_tui.ui.screens.profile_form import group_options
from mydba_tui.ui.screens.profiles import build_connection_status, group_style

GROUPS = default_profile_groups()


def test_group_options_known_value() -> None:
    assert group_options("QA", GROUPS) == [(n, n) for n in ("DEV", "QA", "STAGE", "PROD")]


def test_group_options_unknown_value_is_extra_last_option() -> None:
    options = group_options("test", GROUPS)
    assert len(options) == 5
    assert options[-1] == ("test (not defined)", "test")


def test_group_options_empty_value_adds_nothing() -> None:
    assert len(group_options("", GROUPS)) == 4


def test_group_style() -> None:
    assert group_style(ProfileGroup("x", "red")) == "red"
    assert group_style(ProfileGroup("x", "#5cacee")) == "#5cacee"
    assert group_style(ProfileGroup("x", "bogus")) == "white"
    assert group_style(ProfileGroup("x", "")) == "white"


def _status(group: str) -> str:
    info = ServerInfo(vendor="oracle", version="8.4.0")
    return build_connection_status(Profile(name="db1", group=group), info, GROUPS)


def test_status_shows_defined_group_in_its_colour() -> None:
    assert _status("PROD").startswith("[bold red]PROD[/bold red] db1")


def test_status_unknown_and_empty_group_are_white() -> None:
    assert _status("test").startswith("[bold white]Ungrouped[/bold white]")
    assert _status("").startswith("[bold white]Ungrouped[/bold white]")
