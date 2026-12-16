# Profile Order Design

Status: **Closed 2026-12-07, superseded by `profile-groups`**; not implemented. The
grouping function, the unknown-value group and the form fix in this design carry over
to `profile-groups`. See the Status note in `requirements.md`.
Requirements: `.kiro/specs/_archive/0.9.0/profile-order/requirements.md` (approved).

## 1. Approach

Define the order once in `src/mydba_tui/models/profile.py` and use it from the
profile list and the profile form. Put the grouping logic in a pure function in
the same module, so the order and the unknown-environment rule can be unit
tested without starting the UI.

No SQL, no new files in `src/`, no config change, no new dependency. The values
stored in `profiles.yaml` stay `dev`, `qa`, `stage`, `prod`.

## 2. Changes

### 2.1 `src/mydba_tui/models/profile.py`

Reorder the enum (its order is the display order) and document that:

```python
class Environment(Enum):
    """Supported deployment environments.

    The member order is the display order everywhere (profile list, profile
    form): DEV, QA, STAGE, PROD. Least risky first, PROD last.
    """

    DEV = "dev"
    QA = "qa"
    STAGE = "stage"
    PROD = "prod"
```

Add next to it:

```python
ENVIRONMENT_ORDER: tuple[str, ...] = tuple(e.value for e in Environment)


def group_by_environment(profiles: Iterable[Profile]) -> list[tuple[str, list[Profile]]]:
    """Group profiles by environment in display order.

    Known environments come first in ``ENVIRONMENT_ORDER`` (empty ones are
    left out). Unknown values follow, one group each, in order of first
    appearance. Profiles keep their stored order inside a group.
    """
```

Rules for the function:

- Walk the profiles once, append each to `groups[profile.environment]` in a
  plain `dict` (insertion order gives "first appearance" for unknown values).
- Result is: for each value in `ENVIRONMENT_ORDER` that has profiles, then each
  remaining key in insertion order.
- `Profile` is defined below `Environment` in the same module, so the function
  goes after `Profile` (or uses a string annotation). Import `Iterable` from
  `collections.abc`.

`ENVIRONMENT_ORDER` is the single definition of the order (requirement 3). The
enum and the tuple cannot drift because the tuple is derived from the enum.

### 2.2 `src/mydba_tui/ui/screens/profiles.py`

In `_refresh_list`, replace the `grouped` dict and the hardcoded `env_order`
loop with `group_by_environment(profiles)`:

- Header colour: `ENVIRONMENT_COLORS.get(env, "white")` (already the fallback
  for unknown values).
- Header text: `env.upper()`, or `UNSET` when `env` is empty.
- Profile rows, the empty-list message and `name=profile.name` stay as today.
- `ENVIRONMENT_COLORS` stays here (colours are UI, not model).

The cursor behaviour is untouched (Decision 4).

### 2.3 `src/mydba_tui/ui/screens/profile_form.py`

Build the options from the enum instead of the literal list:

```python
def _environment_options(current: str) -> list[tuple[str, str]]:
    options = [(e.name, e.value) for e in Environment]
    if current and current not in ENVIRONMENT_ORDER:
        options.append((current.upper(), current))
    return options
```

- `Select(options=_environment_options(p.environment), value=p.environment or "dev", ...)`.
- The labels stay `DEV`, `QA`, `STAGE`, `PROD` (the enum names).
- An unknown value becomes a last option and is selected, so Textual does not
  raise for a value that is not in the options, and saving writes the same
  value back (requirement 2).
- Checked 2026-12-07: a `Select` given the empty string as value ends up with
  no selection (`Select.NULL`), so an empty environment cannot be kept. For an
  empty value the form offers only the four options, selects `dev` (the
  default), and saving writes `dev`. The list still shows such a profile in an
  `UNSET` group until it is edited. `_environment_options` therefore adds the
  extra option only for a non-empty unknown value, and the form passes
  `value=p.environment or "dev"`.
- `_environment_options` is a module-level function so it can be tested without
  mounting the screen.

The save code (`environment = str(environment_select.value) if ... else "dev"`)
does not change.

## 3. Docs

- `docs/05-connection-manager.md`: list the environments in the order
  Development, QA, Stage, Production (Environment section) and add one
  sentence that the profile list and the form use this order; Profile List
  section: groups shown in this order, unknown values in an extra group at the
  end.
- `CHANGELOG.md` `[Unreleased]`: Changed (order), Fixed (profiles with an
  unknown environment are shown and can be edited).
- `docs/21-project-status.md`: Active Spec to Completed Specs, backlog item 7
  marked Done, Progress at a Glance table.
- No ADR: no architecture decision.

## 4. Tests

New file `tests/models/test_profile_grouping.py` (or added to
`tests/models/test_profile.py`):

- All four environments, profiles given in mixed order: groups come out DEV,
  QA, STAGE, PROD.
- An environment with no profiles gives no group.
- Order inside a group equals the input order.
- Unknown values (`test`, `uat`) come after PROD, one group each, in order of
  first appearance; an empty string is its own group.
- `ENVIRONMENT_ORDER == ("dev", "qa", "stage", "prod")`.

Form options (a plain function test, no UI):

- Known environment gives exactly the four options in order.
- Unknown value gives the four options plus one extra option at the end.
- Empty value gives only the four options (no extra option).

The existing `test_environment_enum_values` still passes (values unchanged).
No UI test of the list is added: it would need the full app screen for a
two-line change that the pure function test covers. The user checks the list in
the real app.

## 5. Risks

- Any code that relied on enum order: `Environment` is used only in
  `models/__init__.py` exports and in `test_environment_enum_values`, which
  compares values, so reordering is safe. Checked by search on 2026-12-07.
- An empty environment cannot be preserved by the form (see 2.3); it becomes
  `dev` on save. This is the only case where the form changes a stored value,
  and it is a value that was never valid.

## 6. Manual Check (for the user)

1. Open the Connection Manager: groups are DEV, QA, STAGE, PROD from top to
   bottom, colours unchanged.
2. Add a profile: the Environment drop-down lists DEV, QA, STAGE, PROD and
   defaults to DEV.
3. In `profiles.yaml` set one profile to `environment: test`: it shows in a
   white TEST group at the end, opens in the edit form with TEST selected, and
   saves unchanged.
