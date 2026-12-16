# Grid Alignment Tasks

Status: **Done, 2026-12-07** (953 tests; tested in the real app by the user). (tasks 1 to 5 done, 947 tests).

Requirements: `.kiro/specs/_archive/0.9.0/grid-alignment/requirements.md` (approved 2026-12-07).
Design: `.kiro/specs/_archive/0.9.0/grid-alignment/design.md` (approved 2026-12-07).

Order: the pure helper first (testable alone), then the grids, then tests and
the quality gates. The user tests in the real app; the docs close-out and the
commit message come after the user confirms.

## 1. Check and inventory

- [x] 1.1 Spike: in a throwaway test or script, confirm that a Textual
  `DataTable` redraws the header after `table.columns[key].label` is replaced,
  and that a `Text(justify="right")` cell is right-aligned. If the label cannot
  be replaced, use the fallback in the design (rebuild the columns only when
  the numeric flags change). Record the result under *Decisions* in `design.md`.
- [x] 1.2 Inventory the Object Browser tabs (columns, indexes, and so on) and
  any other grid not listed in the design. Add each real grid to the design
  table, or note it as out of scope.

## 2. Shared helper

- [x] 2.1 `renderers/table.py`: add `is_numeric_value`, `numeric_columns`,
  `align_cell`, `align_header` (rules in the design: blanks, typed numbers,
  numeric strings with the fixed unit list, `parse_strings` flag).

## 3. Grids

- [x] 3.1 `ui/screens/administration.py`, `LiveTableView._render_table`: decide
  numeric columns from the cells of all items, keep them in `self._numeric_cols`,
  update the header labels when the flags change, align the visible cells.
- [x] 3.2 Dynamic sys-view grid (`_render_table` override): reset
  `_numeric_cols` when the column names change; header aligned from the first
  load.
- [x] 3.3 `KeyValueView._render_table`: same helper for the name and value
  columns.
- [x] 3.4 `_grid_content` (breakdown detail grid): `justify="right"` for numeric
  columns.
- [x] 3.5 `ui/screens/workspace.py`, `_build_table_text`: numeric columns get a
  right-aligned header and left padding, in both result formats
  (`parse_strings=False`). `_build_table_plain` and the vertical output stay as
  they are.

## 4. Tests

- [x] 4.1 `tests/renderers/`: unit tests for the helper (blanks, typed numbers,
  `1,234`, `12.5 ms`, `42%`, `1.5G`, rejects dates, IPs, hex, `12abc`; mixed
  column; all-blank column; `parse_strings` off).
- [x] 4.2 `tests/workspace/`: `_build_table_text` pads left for numeric columns
  in both formats; text columns unchanged.
- [x] 4.3 `tests/ui/`: a `LiveTableView` subclass with the pilot: numeric cells
  and header right-justified, text column not, alignment stable when a filter
  hides rows.

## 5. Quality gates

- [x] 5.1 `make format lint typecheck test` all pass. Existing tests unchanged.

## 6. Close-out (after the user has tested in the real app)

- [x] 6.1 Docs: `docs/09-rendering.md`, `docs/03-ui-principles.md`, `README.md`
  if it mentions grids, `ROADMAP.md`, `CHANGELOG.md` (`[Unreleased]`),
  `docs/21-project-status.md` (backlog row 8 done, Completed Specs, test count).
  Mark this file `Status: Done, <date>`.
- [x] 6.2 One commit message for code and docs.
