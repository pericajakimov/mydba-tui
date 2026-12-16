# Grid Alignment Design

Status: **Approved 2026-12-07; built.**
Requirements: `.kiro/specs/_archive/0.9.0/grid-alignment/requirements.md` (approved 2026-12-07,
open questions answered: formatted values right-align by pattern, `NULL` stays
with the numbers).

## Where Grids Are Drawn Today

| Grid | Where | How it is drawn |
|---|---|---|
| Administration tabs (Process List, Connections, Transactions, InnoDB Locks, Metadata Locks, ...) | `LiveTableView` in `ui/screens/administration.py` | Textual `DataTable`; `_row_cells` per subclass returns `list[Text]`; columns added once in `on_mount`; `_render_table` rebuilds rows |
| Performance and other sys views | the dynamic grid subclass of `LiveTableView` (`_render_table` override, around line 3530) | same, but columns are rebuilt when the grid's columns change; values are display strings |
| Variables and Status | `KeyValueView` (`_render_table`, around line 2768) | `DataTable`, two columns (name, value) |
| SQL Workspace results | `_build_table_text` in `ui/screens/workspace.py` | one Rich `Text` with manual padding, formats `mysql` and simple; values keep their Python type |
| Breakdown detail grid | `_grid_content` in `administration.py` | Rich `Table`, display strings |
| Log file copy of results | `_build_table_plain` | plain text; **not changed** (see requirement 4) |

Object Browser sample data is vertical output (`name: value` lines), not a
grid, so it needs no alignment. Other Object Browser tabs (columns, indexes)
are Static text, not grids. Task 1.2 checked `main_workspace.py`: it has no
`DataTable` or Rich `Table`, so the Object Browser is out of scope.

## Decision: One Rule, One Helper

Add to `src/mydba_tui/renderers/table.py`, next to `styled_cell`:

```python
def is_numeric_value(val: Any, *, parse_strings: bool) -> bool: ...
def numeric_columns(rows: Sequence[Sequence[Any]], *, parse_strings: bool) -> list[bool]: ...
def align_cell(cell: Text, right: bool) -> Text: ...
def align_header(label: str, right: bool) -> Text: ...
```

Rules:

- A value is **blank** when it is `None`, an empty string, or one of the
  placeholder strings `NULL`, `-`, `—`. Blank values never decide a column.
- A **typed number** is `int`, `float` or `Decimal` (not `bool`). Always counts.
- A **numeric string** (only when `parse_strings=True`) matches one pattern: an
  optional sign, digits with optional thousands separators (`1,234`) and an
  optional fraction or exponent, then an optional unit from a fixed set
  (`%`, `ps`, `ns`, `us`, `µs`, `ms`, `s`, `min`, `h`, `d`, `byte`, `bytes`, `B`,
  `KB` to `EB`, `K` to `E`, `KiB` to `EiB`; the `ps` and `bytes` forms are what the
  `sys` formatting functions print), with an
  optional space before the unit. Anything else (`2024-01-01`, `10.0.0.1`,
  `12abc`, `0x1F`) is not numeric. A fixed unit set is used instead of "any
  letters" so that identifiers starting with digits are not mistaken for
  numbers.
- A column is **numeric** when it has at least one numeric value and every
  other value is blank. A column of only blanks stays left-aligned.
- `parse_strings=False` is used for the SQL Workspace, where real column types
  are known: a `VARCHAR` holding `"123"` is text and stays left. `True` is used
  for the Administration grids, whose cells are already display strings.

`align_cell` sets `Text.justify = "right"` on a copy of the cell (Textual's
`DataTable` honours the justify of a `Text` cell). `align_header` returns a
`Text` label with `justify="right"` for numeric columns, plain left otherwise.

## Administration `DataTable` Grids

Change `LiveTableView._render_table` (one place, used by every subclass):

1. Build the cells for **all** items (`_row_cells(item)`), not only the visible
   ones, and take the plain text of each cell. Decide the numeric columns from
   them with `numeric_columns(..., parse_strings=True)`. Using all items, not
   the filtered rows, keeps the alignment steady while the user types in the
   filter.
2. If the numeric flags differ from the ones currently applied to the header,
   update the column labels (`table.columns[key].label = align_header(...)`)
   and refresh the table. The flags are kept in `self._numeric_cols`.
3. Add the visible rows with `align_cell` applied to numeric columns.

Checks for task 1 (a short spike, before the real change): that Textual's
`Column.label` can be replaced after the column exists and the header redraws.
If it cannot, the fallback is to rebuild the columns (`table.clear(columns=True)`
and `add_column`) only when the flags change, as the dynamic grid already does.

The dynamic grid subclass already rebuilds columns when its column names
change; it must reset `_numeric_cols` there so the new header is aligned from
the first load. The placeholder "unavailable" row is not part of the decision
(items are empty, so nothing is numeric) and stays left-aligned.

The icon column (blank header, `_icon_cell`) has only blank or symbol cells and
therefore stays left-aligned without special code.

`KeyValueView._render_table` uses the same helper for its two columns. The
value column mixes numbers and text in practice, so it will mostly stay left;
a view whose values are all numeric is right-aligned, which is the stated rule.

## SQL Workspace Results

`_build_table_text` computes `numeric_columns(rows, parse_strings=False)` once.
For a numeric column:

- header: `f"{name:>{width}}"` instead of `f"{name:<{width}}"`
- cell: the padding is written **before** the styled cell, not after

This applies to both result formats (`mysql` and simple). The border, row
count, vertical (`\G`) output and `_build_table_plain` are unchanged.

## Breakdown Detail Grid

`_grid_content` passes `justify="right"` to `table.add_column` for numeric
columns (`parse_strings=True`).

## Exports and Copy

No exporter, copy or log code is touched. Alignment lives only in `Text.justify`,
header labels and display padding, never in the underlying values.

## Risks

- **A column that flips** between numeric and text as data changes (for example
  one `NULL` shown as the text `n/a`). It then changes alignment on refresh.
  Accepted: the rule is simple and predictable; the placeholders are listed.
- **Width of the header.** A right-aligned header in a narrow column is the same
  width as before; only the position of the text changes.
- **Cost.** The extra pass over cells is one regex match per cell per refresh;
  Administration grids are small (hundreds of rows at most). No query is added.

## Test Approach

- Unit tests in `tests/renderers/` for `is_numeric_value`, `numeric_columns`
  (blank handling, units, thousands separators, rejects dates, IPs, hex, mixed
  columns, all-blank column) and `align_cell`.
- `tests/workspace/`: `_build_table_text` pads left for numeric columns in both
  formats, and a text column is unchanged.
- `tests/ui/`: a `LiveTableView` subclass test with the Textual pilot: numeric
  column cells and header are right-justified, text column is not, and the
  alignment does not change when a filter hides rows.
- Existing tests for the grids must pass unchanged.

## Decisions

1. One shared rule in `renderers/table.py`; grids call it, none carry their own.
2. Fixed unit list for formatted numbers (no "any suffix").
3. Typed values in the Workspace are judged by type only; strings in
   Administration are judged by the pattern.
4. The log file copy and exports are not changed.
5. After the first real-app test (2026-12-07): Performance grids hold display
   strings, so they got `styled_display_cell` (number colours for number-shaped
   strings), and the unit list gained `ps`, `bytes`, `byte`, `EB`, `E`, `PiB`,
   `EiB` (the forms the `sys` formatting functions print).
6. Spike result (task 1.1, Textual 8.2.8): a `Text(justify="right")` cell is
   right-aligned in a `DataTable`, and a `Text(justify="right")` label given to
   `add_column` right-aligns the header. Replacing `Column.label` on an
   existing column does not redraw the header without the private
   `_clear_caches`, so the **fallback is used**: the columns are rebuilt
   (`clear(columns=True)` then `add_column`) only when the numeric flags
   change.
