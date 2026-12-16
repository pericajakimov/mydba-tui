# Profile Groups Requirements

Status: **Done 2026-12-07** (approved and built; stories 7 and 8 added after the first build).
Replaces the closed spec `profile-order` (see `.kiro/specs/_archive/0.9.0/profile-order/`).

## Goal

Today the Connection Manager groups profiles by a fixed "environment" (PROD,
STAGE, QA, DEV), always in that order, with fixed colours. This does not fit
the main use case: `mydba` runs on a production tooling server where every
endpoint is PROD, so the fixed groups say nothing. With 20 or more endpoints
the DBA wants to group by something else: cluster, role (primaries, replicas),
application name, and so on.

The user defines the groups: a name, a colour, and an order. Each profile
belongs to exactly one of those groups. The list, the form and the status bar
use the definitions. The old fixed environments become only the default set of
groups. The original wish (DEV, QA, STAGE, PROD from top to bottom) is met by
that default set.

## Findings (checked in the code on 2026-12-07)

- Where the environment is used: the grouped list and the status bar line
  (`src/mydba_tui/ui/screens/profiles.py`, fixed `env_order` and
  `ENVIRONMENT_COLORS`), and the Environment drop-down in the profile form
  (`src/mydba_tui/ui/screens/profile_form.py`). The `Environment` enum in
  `models/profile.py` is used only by one test.
- `Profile.environment` is already a free string; nothing validates it against
  the enum. Profiles with an unknown value are not shown today, and editing one
  fails because the form's drop-down rejects a value that is not an option.
- Settings are in `settings.yaml`, loaded into the `Settings` dataclass
  (`config/settings.py`). `save_settings` **rewrites the whole file from the
  dataclass fields**. A hand-edited key that is not a field would be lost on
  the next save (for example when the theme changes). The group list therefore
  must be a `Settings` field that `save_settings` writes out.
- Profiles are in `profiles.yaml` (`config/profiles.py`, `Profile.to_dict` and
  `from_dict`).
- The Settings editor UI is a later spec (`settings-editor`, 0.11.0). Until
  then the groups are edited by hand in `settings.yaml`.
- Docs that describe the environment: `docs/05-connection-manager.md`,
  `docs/04-navigation.md`, `docs/13-configuration.md` (Environment Awareness),
  `README.md` and `ROADMAP.md` (Connection Manager row).

## Decisions (2026-12-07, with the user)

1. User-defined groups replace the fixed environments (option A). There is no
   second, fixed "environment" field.
2. The profile field is renamed from `environment` to `group`. There is no
   fallback that reads the old `environment` key and no migration code: the
   project has never left the user's laptop, so the user changes their own
   `profiles.yaml` once by hand.
3. A colour is a Rich or Textual colour name or a hex value. Anything else is
   shown as white. No other validation.
4. Renaming a group **in `settings.yaml` by hand** moves its profiles into the
   "unknown group" at the end of the list until the profiles are changed too.
   Renaming a group **in the Groups screen** (decision 7) renames its profiles
   too. (Changed 2026-12-07; the first version of this decision was "document,
   not handle".)
5. Profiles keep their stored order inside a group (no name sorting).
6. The order of the groups is the order of the list in `settings.yaml`.
7. (2026-12-07, after the first build) Groups are managed in the app, in the
   Connection Profiles screen, not in a global Settings window: key **G** opens
   a Groups screen (see story 7). Choices: a rename also renames the profiles;
   deleting a group asks for confirmation, names the number of profiles, and
   leaves them in the unknown group; the last group cannot be deleted;
   order is changed with the plain keys **U** (up) and **N** (down), because
   Shift+arrow combinations are not delivered by every terminal; the colour is
   a text field with a live preview, and an invalid colour is refused in the
   form. Changes are saved to `settings.yaml` and applied to the running app at
   once (no restart). Hand edits still need a restart.

## User Stories and Acceptance Criteria

### 1. Define groups

As a DBA, I want to define my own groups with a name and a colour, in the order
I want, so that the Connection Manager matches how I think about my servers.

- `profiles.yaml` SHALL have a `profile_groups` key (moved from `settings.yaml`, story 8): a list of entries, each
  with `name` (text) and `color` (text). The list order is the display order.

  ```yaml
  profile_groups:
    - name: Primaries
      color: red
    - name: Replicas
      color: "#5cacee"
  ```

- WHEN `settings.yaml` has no `profile_groups` THEN the system SHALL use the
  default list DEV (green), QA (light blue `#5cacee`), STAGE (orange
  `#ff8c00`), PROD (red), in that order, and SHALL write it into the file when
  settings are saved, so the user can edit it.
- WHEN `profile_groups` is present but empty, or an entry has no `name` THEN
  the system SHALL ignore the bad entry; if no valid entry is left it SHALL use
  the default list.
- WHEN two entries have the same name THEN the system SHALL keep the first.
  Names are compared exactly (case sensitive).
- WHEN an entry has no `color` or an invalid one THEN the system SHALL show
  that group in white.
- `save_settings` SHALL write `profile_groups` back, so saving another setting
  (for example the theme) does not lose a hand-edited group list.
- The settings comment block in `settings.yaml` SHALL explain `profile_groups`.

### 2. Profile list

As a DBA, I want the list grouped and ordered by my groups, so that I find an
endpoint at once.

- WHEN the Connection Manager shows the profile list THEN the system SHALL
  show one header per group that has profiles, in the order of
  `profile_groups`, with the header in the group's colour and the group name
  as written in the definition.
- WHEN a group has no profiles THEN the system SHALL NOT show its header.
- Inside a group, profiles SHALL appear in their stored order.
- WHEN a profile's `group` is not one of the defined groups (deleted, renamed,
  typo) or is empty THEN the system SHALL show it in one last group named
  **Ungrouped** (white header), together with all other such profiles. No
  profile is ever hidden. (Changed 2026-12-07: first version showed one group
  per stored value, named after it, which looked like a real group.) The name
  `Ungrouped` is reserved: the Groups screen refuses it.
- The list SHALL be rebuilt from the current group definitions each time it is
  refreshed (after add, edit, delete, and when the screen is shown again).
- The cursor behaviour on opening the list SHALL stay as today.

### 3. Profile form

As a DBA, I want to pick the group of a profile from my defined groups.

- The form SHALL have a **Group** drop-down (replacing Environment) listing the
  defined groups in order.
- WHEN a new profile is created THEN the selected group SHALL be the first
  defined group.
- WHEN a profile is edited THEN its stored group SHALL be selected.
- WHEN the stored group is not defined (unknown) and not empty THEN the system
  SHALL add it as one extra option at the end, labelled "<value> (not
  defined)", and select it, so the form opens without error and saving keeps
  the value.
- WHEN the stored group is empty THEN the system SHALL select the first defined
  group (a `Select` cannot hold an empty value; checked 2026-12-07).

### 4. Status bar

- The status bar line after connecting SHALL show the profile's group name in
  the group's colour (`Ungrouped` in white for an unknown or empty group), in the place where the
  environment is shown today.

### 5. Profile storage

- `Profile` SHALL have a `group: str` field (default empty) replacing
  `environment`. `to_dict` writes `group`; `from_dict` reads `group`.
- The `Environment` enum and the fixed `ENVIRONMENT_COLORS` SHALL be removed.
- The default group list SHALL be defined in one place in code (with the other
  defaults) and used by settings loading, the list and the form.
- The user's own `~/.config/mydba/profiles.yaml` SHALL be changed once by
  hand: `environment: prod` becomes `group: PROD` (and likewise for the other
  values, in the new upper case names). This is a task for the user, with the
  agent offering the exact command or doing it on request.

### 6. Documentation

- `docs/05-connection-manager.md` (Environment and Profile List sections),
  `docs/04-navigation.md`, `docs/13-configuration.md` (Environment Awareness
  becomes Profile Groups and the `profile_groups` setting), `README.md` and
  `ROADMAP.md` SHALL describe groups instead of environments.
- A decision log entry (next free number, MDBA-0031) SHALL record: user-defined
  groups replace fixed environments, and why (tooling server, all endpoints in
  one environment).
- `CHANGELOG.md` `[Unreleased]` and `docs/21-project-status.md` SHALL be
  updated when the spec is done.

### 8. Where the groups are stored (changed 2026-12-07)

The group list is part of the profile data, so it lives in **`profiles.yaml`**,
not in `settings.yaml`: a top-level `profile_groups` key next to `profiles`.
This replaces the `settings.yaml` location in story 1 and decision 7's "saved
to `settings.yaml`". Everything else in story 1 (entry format, defaults for a
missing or invalid list, duplicate names, colours) applies unchanged.

- `settings.yaml` SHALL NOT contain `profile_groups`; `Settings` has no such field.
- A missing `profiles.yaml` is created with the default groups and no profiles.
  A `profiles.yaml` without the key uses the default groups and gets the key on
  the next save of the file.
- Saving profiles SHALL keep the groups in the file, and saving groups SHALL
  keep the profiles.
- The list, the form and the status line read the groups from `profiles.yaml`
  (the list and form each time they open); a hand edit takes effect the next
  time the screen is opened, without a restart.
- The user's own groups were moved by hand from `settings.yaml` (once).

### 7. Groups screen (added 2026-12-07)

As a DBA, I want to manage groups where I manage profiles.

- In the Connection Profiles screen, **G** SHALL open the Groups screen
  (listed in the key hint). Closing it (Esc) SHALL refresh the profile list.
- The Groups screen SHALL list the groups in order, each in its colour with the
  number of profiles that use it. Keys: **A** add, **E** edit, **D** delete,
  **U** move up, **N** move down, **Esc** close. Add and edit open a form
  (Name, Colour, a live preview of the name in that colour; Save and Cancel).
- The form SHALL refuse an empty name, a name already used by another group
  (exact, case sensitive) and a non-empty colour that is not valid.
- WHEN a group is renamed THEN its profiles SHALL be renamed to the new name
  in `profiles.yaml` in the same step.
- WHEN a group is deleted THEN a confirmation SHALL name the number of profiles
  using it; the profiles keep their stored name (they show in the unknown
  group). The last remaining group SHALL NOT be deletable.
- Every change (add, edit, delete, move) SHALL be saved to `settings.yaml` and
  applied to `app.settings.profile_groups` at once.

## Out of Scope

- A general settings window (`settings-editor`, 0.11.0); it no longer covers
  profile groups, which have their own screen (story 7).
- Copying a group; a colour picker; re-reading `settings.yaml` while the app runs.
- Reading the old `environment` key (Decision 2).
- Collapsing groups, search, or filtering in the list.
- More than one group per profile, nested groups, or tags.
- Name sorting inside a group (Decision 5).

## Open Questions

None at this stage. The design step decides when the group list is read (at
start and on every list refresh, or once), how defaults are shared with
`save_settings`, and the function signature for grouping.

## Test Approach (for the design step)

- Unit tests for the grouping function: order follows the definitions; empty
  groups give no header; stored order inside a group; unknown and empty values
  after the defined groups, one group each, in order of first appearance.
- Unit tests for settings: default list when the key is missing, empty, or all
  entries invalid; bad and duplicate entries ignored; round trip through
  `save_settings` and `load_settings` keeps a custom list; saving another
  setting keeps it.
- Unit tests for the form options: defined groups in order; unknown value added
  as an extra option; empty value selects the first group.
- `Profile` round trip with `group`.
- Manual check by the user in the real app (list order and colours, form, status
  bar, a profile with an unknown group).
