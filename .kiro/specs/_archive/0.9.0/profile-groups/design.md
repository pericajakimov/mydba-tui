# Profile Groups Design

Status: **Done 2026-12-07** (sections 8 to 10 record the later changes).
Requirements: `.kiro/specs/_archive/0.9.0/profile-groups/requirements.md`.
Reuses from the closed spec: `.kiro/specs/_archive/0.9.0/profile-order/design.md` (grouping
function, unknown-group rule, form fix).

## 1. Approach

The group list is a setting. It lives in `Settings.profile_groups`, is loaded
with the other settings, and is passed to the three places that need it (list,
form, status line). The grouping logic is a pure function in the model module
so the order and the unknown-group rule are unit tested without the UI.

No SQL, no new dependency, no new file in `src/`. Only the `Environment` enum,
`ENVIRONMENT_COLORS` and the `environment` field go away.

## 2. Decisions for the design step

### 2.1 When the group list is read

**Once, at app start, with the other settings** (`self.settings = load_settings()`
in `app.py`). The list, the form and the status line read `app.settings.profile_groups`.
They do not re-read `settings.yaml`.

Why:

- `save_settings` writes the in-memory `Settings` back. If the list re-read the
  file on every refresh but the app kept an older copy in memory, the next
  theme change would write the old group list over the user's hand edit. One
  source (the in-memory settings) avoids that.
- It is how every other setting already works (theme, refresh interval), so
  nothing new for the user to learn.
- Cost: a hand edit of `profile_groups` takes effect after a restart. This is
  documented. The `settings-editor` spec (0.11.0) edits the in-memory settings
  and saves, so it will make changes live without extra work.

"Rebuilt from the current group definitions each time the list is refreshed"
(requirements, story 2) is met: each refresh reads `app.settings.profile_groups`,
which is the current definition for the running app.

### 2.2 How defaults are shared with `save_settings`

- `config/defaults.py` holds the one default definition, as plain tuples (no
  imports, so no cycle):

  ```python
  DEFAULT_PROFILE_GROUPS = (
      ("DEV", "green"),
      ("QA", "#5cacee"),
      ("STAGE", "#ff8c00"),
      ("PROD", "red"),
  )
  """Default profile groups (name, colour), in display order."""
  ```

- `models/profile.py` turns it into objects, and also owns the parsing rule:

  ```python
  @dataclass(frozen=True, slots=True)
  class ProfileGroup:
      name: str
      color: str = ""

  def default_profile_groups() -> list[ProfileGroup]: ...
  def parse_profile_groups(raw: object) -> list[ProfileGroup]: ...
  ```

- `Settings` gets `profile_groups: list[ProfileGroup] = field(default_factory=default_profile_groups)`.
  Because the field always holds a full list (the defaults when the file has
  none), `save_settings` writes the same list it holds. No second copy of the
  defaults and no special case in the writer: a file without the key gets the
  default list written on the next save (requirement 1).
- `load_settings` calls `parse_profile_groups(data.get("profile_groups"))`.
- `parse_profile_groups` rules (requirement 1):
  - `raw` not a list, or no valid entry left: return `default_profile_groups()`.
  - An entry that is not a mapping, or has no non-empty `name` after
    `str(...).strip()`: ignored.
  - A duplicate name (exact, case sensitive): the first one is kept.
  - `color` missing: empty string. A colour is **kept as written**, even when
    invalid, so a save does not change what the user typed; it is checked only
    when drawing (section 2.4).
- `save_settings` writes the list with `yaml.safe_dump` (so names with `:` or
  `#`, and colours such as `#5cacee`, are quoted correctly), indented two
  spaces under the key:

  ```python
  groups_yaml = yaml.safe_dump(
      [{"name": g.name, "color": g.color} for g in settings.profile_groups],
      sort_keys=False,
      allow_unicode=True,
  )
  lines += ["profile_groups:", *("  " + ln for ln in groups_yaml.splitlines()), ""]
  ```

  plus a comment block above it explaining the key (requirement 1, last bullet).
  `asdict(settings)` already handles the nested dataclass for the change log
  (`settings_changes`).

### 2.3 The grouping function

In `models/profile.py`, after `Profile`:

```python
def group_profiles(
    profiles: Iterable[Profile],
    groups: Sequence[ProfileGroup],
) -> list[tuple[ProfileGroup, list[Profile]]]:
    """Group profiles in display order.

    Defined groups come first, in the order of ``groups`` (empty ones left
    out). Profiles whose ``group`` is not defined follow, one group each, in
    order of first appearance; such a group is a ``ProfileGroup`` named after
    the stored value (``UNSET`` when empty) with an empty colour. Profiles keep
    their stored order inside a group.
    """
```

- It returns `ProfileGroup` objects (also for unknown groups) so the list and
  the status line treat both the same way: name plus colour, nothing else.
- One pass over `profiles` fills `dict[str, list[Profile]]` keyed by the stored
  `profile.group` (plain dict, insertion order gives "first appearance").
  Result: each defined group that has a key, then each remaining key.
- Keys are the stored value, not the display name, so an unknown stored
  `"UNSET"` and an empty value stay separate groups (a rare corner, kept
  simple).
- Pure: no settings, no UI, no I/O. It takes the group list as an argument.

### 2.4 Colours

A colour is valid when `textual.color.Color.parse(value)` accepts it (Textual
colour names such as `red`, hex such as `#5cacee`, `rgb(...)`). Checked on
2026-12-07 with Textual 8.2.8: `red` and `#5cacee` parse; `bogus` and the empty
string raise `ColorParseError`; Rich-only names such as `bright_red` do not
parse. The requirement text says "Rich or Textual colour name"; the design
narrows it to what Textual accepts, because Textual draws the list and the
status bar. `docs/13-configuration.md` states this. An invalid colour shows as
white.

One helper in `ui/screens/profiles.py` (used by the list and the status line):

```python
def group_style(group: ProfileGroup) -> str:
    """Return a safe markup colour: the group's colour, or ``white``."""
```

Group names are user text and go into markup, so they are escaped with
`textual.markup.escape` where they are drawn (a name with `[` must not break
the list).

## 3. Changes

### 3.1 `src/mydba_tui/config/defaults.py`

Add `DEFAULT_PROFILE_GROUPS` (section 2.2).

### 3.2 `src/mydba_tui/models/profile.py`

- Remove `Environment`. Remove the export from `models/__init__.py`; export
  `ProfileGroup`, `group_profiles`, `parse_profile_groups`,
  `default_profile_groups` instead.
- `Profile.environment` becomes `Profile.group: str = ""`. `to_dict` writes
  `"group"`; `from_dict` reads `data.get("group", "")`. No fallback to
  `environment` (decision 2). Docstring updated.
- Add `ProfileGroup`, `default_profile_groups`, `parse_profile_groups`,
  `group_profiles` (section 2). `Iterable` and `Sequence` from `collections.abc`.

### 3.3 `src/mydba_tui/config/settings.py`

- New field, `load_settings` and `save_settings` as in section 2.2. Docstring
  of `Settings` lists `profile_groups`.

### 3.4 `src/mydba_tui/ui/screens/profiles.py`

- Remove `ENVIRONMENT_COLORS` and its comment.
- `_refresh_list`: `groups = self.app.settings.profile_groups`;
  `for group, members in group_profiles(profiles, groups)`: header
  `[{style} bold]{escape(group.name)}[/{style} bold]` with
  `style = group_style(group)`; rows and the empty-list message unchanged.
- `action_add_profile`, `action_edit_profile`, `action_copy_profile` open
  `ProfileFormScreen(profile, groups=self.app.settings.profile_groups)`.
- `build_connection_status(profile, server_info, groups)`: find the group in
  `groups` by exact name; use its name and `group_style`; unknown or empty:
  show the stored value (`UNSET` when empty) in white. The one caller is
  `app.py` (`apply_connection`), which passes `self.settings.profile_groups`.
  The docstring says "group" instead of "environment".

### 3.5 `src/mydba_tui/ui/screens/profile_form.py`

- `ProfileFormScreen.__init__(self, profile, groups)`: `profile` stays
  optional (`None` for a new profile), `groups` is required and the profile
  screen passes the settings list. Checked 2026-12-07: no test constructs the
  form, and the three callers are in `profiles.py`, so no default is needed.
- Label `Group:`; the Select id `input-group`.
- Module-level, testable without mounting:

  ```python
  def group_options(current: str, groups: Sequence[ProfileGroup]) -> list[tuple[str, str]]:
      options = [(g.name, g.name) for g in groups]
      if current and current not in {g.name for g in groups}:
          options.append((current, current))
      return options
  ```

  Option labels are plain strings, so no markup escape is needed there.
- `Select(options=group_options(p.group, groups), value=p.group or groups[0].name, ...)`.
  For a new profile `p.group` is empty, so the first group is selected. For an
  empty stored value the first group is selected (a `Select` cannot hold an
  empty value, as found in `profile-order`). An unknown non-empty value is the
  extra last option and is selected, so the form opens and saving keeps it.
- Save: `group = str(select.value) if select.value is not Select.NULL else groups[0].name`
  (the old code used a truthiness test; the exact test is a task detail, it
  must not turn `Select.NULL` into the text `"Select.NULL"`).
- `profile_form.py` has no group colour (plain drop-down), as today.

### 3.6 `src/mydba_tui/ui/widgets/status_bar.py`

Docstring wording only (environment becomes group).

### 3.7 Your own `profiles.yaml`

One-time hand change (requirement 5): `environment: prod` becomes `group: PROD`,
likewise `stage`, `qa`, `dev`. The agent offers a one-line `sed` or does it on
request. Not code, not part of the commit.

## 4. Docs

- `docs/05-connection-manager.md`: Environment section becomes Profile Groups
  (the `profile_groups` setting, colours, order, unknown-group rule, the
  restart note); Profile List and form sections updated.
- `docs/04-navigation.md`, `README.md`, `ROADMAP.md`: wording.
- `docs/13-configuration.md`: Environment Awareness becomes Profile Groups, and
  the `profile_groups` key is added to the settings reference, with the
  accepted colour forms (section 2.4).
- `docs/17-decision-log.md`: MDBA-0031 (user-defined groups replace fixed
  environments, and why; groups read once at start).
- `CHANGELOG.md` `[Unreleased]`: Changed (groups replace environments, field
  renamed to `group`), Fixed (profiles with an unknown group are shown and can
  be edited).
- `docs/21-project-status.md`: Active Spec to Completed Specs, item 7 Done,
  Progress at a Glance.
- No ADR: this is a configuration feature, not an architecture change.

## 5. Tests

`tests/models/test_profile_groups.py` (new):

- `group_profiles`: order follows the definitions with mixed input; a group
  without profiles gives no entry; stored order inside a group; unknown values
  after the defined ones, one group each, in order of first appearance; empty
  value gives a group named `UNSET`; unknown group has an empty colour.
- `parse_profile_groups`: `None`, a non-list, an empty list and a list of only
  bad entries give the defaults; entries without a name or not mappings are
  ignored; a duplicate name keeps the first; a missing colour gives `""`.

`tests/models/test_profile.py`: round trip with `group`; `environment` key in a
dict is ignored; replace the `Environment` enum test.

`tests/config/test_settings.py`: missing key gives the defaults; a custom list
survives `save_settings` then `load_settings`; saving after changing only the
theme keeps the custom list; the written file has the comment and quotes
`#5cacee` so it loads back.

`tests/ui/test_profile_form.py` (or the nearest existing form test file):
`group_options` with a known value, an unknown value (extra last option) and an
empty value (no extra option).

A small test of `group_style`: valid colour kept, invalid and empty give
`white`; and `build_connection_status` shows the group name and falls back to
white and `UNSET`.

No UI test of the list: the pure function test covers the logic. The user
checks the list in the real app.

## 6. Risks

- **Markup in names.** A group name such as `[x]` would be read as markup.
  Mitigation: `escape` where names are drawn (3.4). Covered by a test of the
  header string builder if it is a small function, otherwise by the manual
  check.
- **Existing profiles stop showing as before.** After the code change but
  before the user edits `profiles.yaml`, every profile has an empty group and
  shows under `UNSET`, in white. Nothing is hidden or lost; they still connect.
  This is the accepted result of decision 2 (no migration).
- **Hand edit while the app runs.** Changes to `profile_groups` need a restart,
  and a theme change in the running app writes the in-memory list back
  (2.1). Same as every other setting today.
- **Callers of `build_connection_status`.** Found one (`app.py:545`), plus any
  tests; the task list checks with a search before changing the signature.

## 7. Manual Check (for the user)

1. Change `environment:` to `group:` in `profiles.yaml` as in 3.7.
2. Open the Connection Manager: groups DEV, QA, STAGE, PROD from top to bottom,
   colours as before. A first run after a save has `profile_groups` in
   `settings.yaml`.
3. Edit `settings.yaml`: add a group, rename one, set a bad colour; restart.
   The new group shows in the form; the renamed group's old profiles are in a
   white group at the end; the bad colour is white.
4. Add a profile: the Group drop-down lists your groups and starts on the
   first.
5. Set a profile's `group` to something undefined: it shows at the end in
   white, opens in the form with that value selected, and saves unchanged.
6. Connect: the status line starts with the group name in its colour.

## 8. Addition 2026-12-07: Groups screen (story 7)

- New `src/mydba_tui/ui/screens/groups.py`: `GroupsScreen` (list with counts;
  keys A, E, D, U, N, Esc) and `GroupFormScreen` (Name, Colour, live preview).
  `is_valid_color` and `group_style` moved here from `profiles.py`
  (`profiles.py` imports them; no import cycle).
- `profiles.py`: binding `g` (`action_manage_groups`), key hint line, refresh
  of the list when the Groups screen closes.
- Pure helpers in `models/profile.py`: `group_name_error`, `count_in_group`,
  `rename_profile_group`.
- Every change builds the new list, assigns `app.settings.profile_groups`, and
  calls `save_settings`; a failed save shows an error and keeps the screen.
  This is the same in-memory settings object the rest of the app reads, so
  the list and the form see the change at once and the "read once at start"
  rule of 2.1 still holds for hand edits.
- A rename saves the settings first, then renames the profiles in
  `profiles.yaml` (`load_profiles`, `rename_profile_group`, `save_profiles`).
- Delete: refused for the last group; otherwise `ConfirmDialog` with the
  profile count. Profiles are not changed.
- Move keys are `u` and `n` (plain letters, any terminal; no Shift+arrows).
- Tests: `tests/ui/test_groups_screen.py` (move, add, validation, rename moves
  profiles, delete and last group, `g` opens and Esc returns) and the helper
  tests in `tests/models/test_profile_groups.py`.

## 9. Changes 2026-12-07 (after testing)

- **Ungrouped:** `group_profiles` now puts every profile with an empty or
  undefined group into one last group named `Ungrouped` (`UNGROUPED_NAME`,
  white). It replaces "one group per stored value" and `UNSET` (section 2.3).
  The status line shows `Ungrouped` too. `group_name_error` reserves the name.
  The form's extra option for an undefined stored value is labelled
  `<value> (not defined)`; its value is still the stored text.
- **Stuck cursor in the Groups screen:** the list rebuild is now async
  (`_rebuild_list`: await `clear()`, await `extend()`, then set the index and
  focus the list). Before, the index was set while old rows were still being
  removed. I could not reproduce it in a test run with one pause, so this is
  fixed by construction; the user confirms in the real app.

## 10. Change 2026-12-07: groups live in `profiles.yaml` (requirements story 8)

Reason: group management is in the Connection Profiles screen, so the groups
belong to the profile data. This replaces sections 2.1 and 2.2 where they say
`Settings.profile_groups` and "read once at start".

- `config/profiles.py`: `load_profile_groups(path)` (defaults when the file or
  key is missing; never writes), `save_profile_groups(groups, path)` (keeps the
  profiles), `save_profiles` keeps the groups; one private `_write_file`
  writes both keys (`profile_groups` first) with a header comment that
  explains the key. `load_profiles` on a missing file creates the file with the
  default groups.
- `config/settings.py`: the field, the loading, the writer block and the comment
  are removed. `DEFAULT_PROFILE_GROUPS`, `ProfileGroup`, `parse_profile_groups`
  and `default_profile_groups` stay (in `defaults.py` and `models/profile.py`).
- Callers read groups with `load_profile_groups()`: `ProfilesScreen._groups`
  (each refresh and each form), `GroupsScreen._current`, and
  `apply_connection` in `app.py` for the status line. There is no in-memory
  copy, so there is nothing to keep in sync and no restart is needed after a
  hand edit.
- A rename in the Groups screen still saves the groups first and then the
  profiles (two writes of the same file; each keeps the other part).
- Tests: `tests/config/test_profiles.py` (first-run defaults, missing key,
  both parts kept), `tests/config/test_settings.py` (no `profile_groups` in
  settings.yaml), `tests/ui/test_groups_screen.py` (uses the file).
- The user's `settings.yaml` groups were copied into `profiles.yaml` with the
  app's own functions; backup `settings.yaml.bak-groups`.
