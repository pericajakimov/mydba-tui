# Profile Order Requirements

Status: **Closed 2026-12-07, superseded by `profile-groups`** (`.kiro/specs/_archive/0.9.0/profile-groups/`).
No code was written.

Why closed: while reviewing the design the user pointed out the main use case.
`mydba` runs on a production tooling server where every endpoint is PROD, so a
fixed order of fixed environments helps nobody. With 20 or more endpoints the DBA
wants groups of their own choosing (cluster, role, application). User-defined
groups (name, colour, order) replace the fixed environments, and the default
group list DEV, QA, STAGE, PROD in that order covers what this spec asked for.
This spec is kept as history only; do not implement it.

Original status: Requirements approved 2026-12-07 (all proposals accepted).

## Goal

The Connection Manager lists profiles grouped by environment. Today the groups
are in the order PROD, STAGE, QA, DEV. The user wants the reverse: DEV, QA,
STAGE, PROD. Everyday work happens in DEV and QA, so those groups should be at
the top, and PROD (the dangerous group) comes last.

## Findings (checked in the code on 2026-12-07)

- The order is a **fixed list in code**, not a sort rule and not a config
  setting: `env_order = ["prod", "stage", "qa", "dev"]` in
  `ProfilesScreen._refresh_list` (`src/mydba_tui/ui/screens/profiles.py`).
- The same order is used in two more places, which must stay consistent with
  the list:
  - the Environment drop-down in the profile form
    (`src/mydba_tui/ui/screens/profile_form.py`: PROD, STAGE, QA, DEV);
  - the `Environment` enum (`src/mydba_tui/models/profile.py`).
- Inside a group, profiles are shown in the order they are stored in
  `profiles.yaml`. They are not sorted by name.
- A profile whose `environment` is not one of the four values (for example a
  hand-edited file with `environment: test`) is **not shown at all**, because
  the loop only walks the four known groups. This is an existing gap, fixed
  here (Decision 3). Editing such a profile would also fail today, because the
  form's drop-down rejects a value that is not one of its options.
- `docs/05-connection-manager.md` lists the environments as Production, Stage,
  QA, Development (Environment section) and the profile list as grouped by
  environment, without naming an order.

## User Stories and Acceptance Criteria

### 1. Profile list order

As a DBA, I want the profile list to show DEV first and PROD last, so that the
environments I use most are at the top and PROD is the last, deliberate choice.

- WHEN the Connection Manager shows the profile list THEN the system SHALL
  show the environment groups in the order DEV, QA, STAGE, PROD.
- WHEN an environment has no profiles THEN the system SHALL NOT show its group
  header (unchanged).
- WHEN the list is refreshed (after add, edit, delete, duplicate, or returning
  to the screen) THEN the system SHALL keep the same group order.
- The group header colours (DEV green, QA light blue, STAGE orange, PROD red)
  SHALL stay as they are.
- Inside a group, profiles SHALL stay in the stored order (not sorted).
- WHEN a profile has an `environment` that is not DEV, QA, STAGE or PROD THEN
  the system SHALL show it in an extra group after PROD, with the header in
  white showing the stored value in upper case (an empty value shows as
  `UNSET`). Several unknown values give one group each, in the order they first
  appear in the file. No profile is ever hidden.
- WHEN the list opens THEN the cursor behaviour SHALL stay as today.

### 2. Same order in the profile form

As a DBA, I want the Environment drop-down in the profile form to use the same
order as the list, so that the app is consistent.

- WHEN the profile form shows the Environment drop-down THEN the system SHALL
  list DEV, QA, STAGE, PROD in that order.
- The default for a new profile SHALL stay `dev`. A profile that is edited
  SHALL keep its stored environment as the selected value.
- WHEN a profile with an unknown environment is edited THEN the system SHALL
  add that value as one extra option at the end of the drop-down and select it,
  so the form opens without error and saving does not change the value.

### 3. One source of the order

As a maintainer, I want the order defined once, so that the list, the form and
the docs cannot drift apart.

- The environment order SHALL be defined in one place in code (for example the
  `Environment` enum order or one ordered tuple next to it) and used by both
  the profile list and the profile form.
- The stored values in `profiles.yaml` (`dev`, `qa`, `stage`, `prod`) SHALL NOT
  change. No migration is needed and existing files keep working.

### 4. Documentation

- `docs/05-connection-manager.md` SHALL state the display order (DEV, QA,
  STAGE, PROD) in the Environment and Profile List sections, and list the
  environments in that order.
- `CHANGELOG.md` (`[Unreleased]`) and `docs/21-project-status.md` SHALL be
  updated when the spec is done.

## Out of Scope

- A setting to choose the order (the order is fixed).
- Sorting profiles by name inside a group.
- New environments or renaming existing ones.
- Changing colours, labels, or the status bar.

## Decisions (2026-12-07)

1. The order is fixed, not a setting. A setting belongs with `settings-editor`.
2. Profiles are not sorted by name inside a group.
3. Profiles with an unknown environment are shown in an extra group at the end
   (included in this spec).
4. Cursor behaviour on opening the list does not change.

## Test Approach (for the design step)

- Unit test: profiles in all four environments produce group headers in the
  order DEV, QA, STAGE, PROD.
- Unit test: the form's Environment options are in the same order, and an
  unknown environment is added as an extra option.
- Unit test: unknown and empty environments get their own groups after PROD.
- Manual check by the user in the real app.
