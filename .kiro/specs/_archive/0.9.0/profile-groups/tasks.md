# Profile Groups Tasks

Requirements: `.kiro/specs/_archive/0.9.0/profile-groups/requirements.md` (approved 2026-12-07).
Design: `.kiro/specs/_archive/0.9.0/profile-groups/design.md` (approved 2026-12-07).

Order: model and settings first (pure, testable), then the UI, then tests,
then the quality gates. The user tests in the real app; docs close-out and the
commit message come after the user confirms.

## 1. Model and settings

- [x] 1.1 `config/defaults.py`: add `DEFAULT_PROFILE_GROUPS` (DEV green, QA `#5cacee`,
  STAGE `#ff8c00`, PROD red).
- [x] 1.2 `models/profile.py`: add `ProfileGroup`, `default_profile_groups`,
  `parse_profile_groups`, `group_profiles`; remove `Environment`; replace
  `Profile.environment` with `Profile.group` (`to_dict`, `from_dict`, docstring).
  Update `models/__init__.py` exports.
- [x] 1.3 `config/settings.py`: add `Settings.profile_groups` (default factory),
  read it in `load_settings` with `parse_profile_groups`, write it in
  `save_settings` with the explanatory comment block and `yaml.safe_dump`.

## 2. UI

- [x] 2.1 `ui/screens/profiles.py`: remove `ENVIRONMENT_COLORS`; add `group_style`
  (Textual `Color.parse` check, fallback `white`); build the list with
  `group_profiles` and `app.settings.profile_groups`; escape group names with
  `textual.markup.escape`; pass the groups to `ProfileFormScreen` in add, edit
  and copy.
- [x] 2.2 `ui/screens/profiles.py`: `build_connection_status(profile, server_info, groups)`
  shows the group name in its colour (white and `UNSET` for unknown or empty);
  update the call in `app.py` (`apply_connection`). Search for other callers
  first (tests included).
- [x] 2.3 `ui/screens/profile_form.py`: `ProfileFormScreen(profile, groups)`;
  `Group:` label, `input-group` Select, `group_options`, first group for a new
  or empty value, extra last option for an unknown value, save without turning
  `Select.NULL` into text.
- [x] 2.4 `ui/widgets/status_bar.py`: docstring wording (environment to group).

## 3. Tests

- [x] 3.1 `tests/models/test_profile_groups.py`: `group_profiles` and
  `parse_profile_groups` cases from design section 5.
- [x] 3.2 `tests/models/test_profile.py`: `group` round trip, old `environment`
  key ignored; replace the `Environment` enum test. Fix any other test or code
  that used `environment` (`tests/config/test_profiles.py`, `tests/ui/test_reconnect.py`).
- [x] 3.3 `tests/config/test_settings.py`: missing key gives defaults; custom list
  round trip; saving another setting keeps the list; `#5cacee` is quoted in the
  file; missing `settings.yaml` writes the default groups.
- [x] 3.4 (covered by the existing missing-file test and 3.3, form options by 3.5) `tests/config/test_profiles.py`: a missing `profiles.yaml` gives an empty
  list (existing behaviour kept), and with default groups the form options are
  the four defaults with the first selected for a new profile.
- [x] 3.5 Form and status tests: `group_options` (known, unknown, empty);
  `group_style` (valid, invalid, empty); `build_connection_status` (defined,
  unknown, empty group).

## 4. Quality gates

- [x] 4.1 Run `make format lint typecheck test`; all pass. Search `src/` and
  `tests/` for leftover `environment` / `Environment` / `ENVIRONMENT_COLORS`.

## 4a. Groups screen (added 2026-12-07, requirements story 7)

- [x] 4a.1 `models/profile.py`: `group_name_error`, `count_in_group`, `rename_profile_group`.
- [x] 4a.2 `ui/screens/groups.py`: `GroupsScreen`, `GroupFormScreen`; move
  `group_style` here; `profiles.py` binding `g`, hint, refresh on close.
- [x] 4a.3 Tests: `tests/ui/test_groups_screen.py`, helper tests; `make format lint typecheck test` (909 tests).

## 4b. Groups in profiles.yaml (added 2026-12-07, requirements story 8)

- [x] 4b.1 `config/profiles.py`: `load_profile_groups`, `save_profile_groups`,
  both parts kept on save; remove `profile_groups` from `config/settings.py`.
- [x] 4b.2 Callers (`profiles.py`, `groups.py`, `app.py`) read the file; tests
  updated and added; the user's groups moved (909 tests).

## 5. User test (real app, user runs `make all`)

- [x] 5.1 The user changes `environment:` to `group:` in their own
  `~/.config/mydba/profiles.yaml` (agent offers the `sed` command or does it on
  request).
- [x] 5.2 Manual check from design section 7, plus the Groups screen (G: add, edit, rename with profiles, delete, U and N order) (list order and colours, custom
  group and bad colour after restart, renamed group's profiles at the end,
  form, unknown group, status line).

## 6. Close-out (after the user confirms)

- [x] 6.1 Docs from design section 4: `docs/05-connection-manager.md`,
  `docs/04-navigation.md`, `docs/13-configuration.md`, `README.md`, `ROADMAP.md`,
  `docs/17-decision-log.md` (MDBA-0031), `CHANGELOG.md` `[Unreleased]`,
  `docs/21-project-status.md` (Active Spec to Completed Specs, item 7 Done,
  Progress at a Glance).
- [x] 6.2 Mark the requirements and design status as done; provide one commit
  message (the user commits).
