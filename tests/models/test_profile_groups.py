"""Tests for profile groups: parsing the setting and grouping profiles."""

from mydba_tui.models.profile import (
    Profile,
    ProfileGroup,
    default_profile_groups,
    group_profiles,
    parse_profile_groups,
)

GROUPS = [ProfileGroup("A", "red"), ProfileGroup("B", "green"), ProfileGroup("C")]


def _p(name: str, group: str) -> Profile:
    return Profile(name=name, group=group)


def test_group_profiles_follows_definition_order() -> None:
    result = group_profiles([_p("1", "C"), _p("2", "A"), _p("3", "B")], GROUPS)
    assert [g.name for g, _ in result] == ["A", "B", "C"]


def test_group_without_profiles_gives_no_entry() -> None:
    result = group_profiles([_p("1", "C")], GROUPS)
    assert [g.name for g, _ in result] == ["C"]


def test_stored_order_inside_group() -> None:
    result = group_profiles([_p("z", "A"), _p("a", "B"), _p("m", "A")], GROUPS)
    assert [p.name for p in result[0][1]] == ["z", "m"]


def test_unknown_and_empty_groups_are_one_ungrouped_group_at_the_end() -> None:
    profiles = [_p("1", "x"), _p("2", "A"), _p("3", ""), _p("4", "y")]
    result = group_profiles(profiles, GROUPS)
    assert [g.name for g, _ in result] == ["A", "Ungrouped"]
    assert [p.name for p in result[1][1]] == ["1", "3", "4"]
    assert result[1][0].color == ""


def test_group_names_are_case_sensitive() -> None:
    result = group_profiles([_p("1", "a")], GROUPS)
    assert [g.name for g, _ in result] == ["Ungrouped"]


def test_parse_defaults_for_bad_input() -> None:
    expected = ["DEV", "QA", "STAGE", "PROD"]
    for raw in (None, "text", [], [{"color": "red"}, "x", {"name": "  "}]):
        assert [g.name for g in parse_profile_groups(raw)] == expected
    assert default_profile_groups()[1] == ProfileGroup("QA", "#5cacee")


def test_parse_ignores_bad_entries_and_duplicates() -> None:
    raw = [
        {"name": "A", "color": "red"},
        "junk",
        {"color": "blue"},
        {"name": "A", "color": "blue"},
        {"name": "B"},
    ]
    assert parse_profile_groups(raw) == [ProfileGroup("A", "red"), ProfileGroup("B", "")]


def test_group_name_error() -> None:
    from mydba_tui.models.profile import group_name_error

    assert group_name_error("", GROUPS) == "Name is required."
    assert group_name_error("Ungrouped", GROUPS) is not None
    assert group_name_error("A", GROUPS) is not None
    assert group_name_error("a", GROUPS) is None  # case sensitive
    assert group_name_error("A", GROUPS, editing="A") is None  # unchanged name
    assert group_name_error("B", GROUPS, editing="A") is not None


def test_count_and_rename_profile_group() -> None:
    from mydba_tui.models.profile import count_in_group, rename_profile_group

    profiles = [_p("1", "A"), _p("2", "B"), _p("3", "A")]
    assert count_in_group(profiles, "A") == 2
    assert rename_profile_group(profiles, "A", "Z") == 2
    assert [p.group for p in profiles] == ["Z", "B", "Z"]
    assert rename_profile_group(profiles, "missing", "Q") == 0
