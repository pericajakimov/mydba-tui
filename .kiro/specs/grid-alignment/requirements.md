# Grid Alignment Requirements

Status: **Done 2026-12-07** (approved and built; open questions answered: formatted values right-align by pattern, `NULL` stays with the numbers).

## Goal

Numbers are hard to compare when they are left-aligned: a DBA cannot see at a
glance which value is larger. In every grid of the app, numeric columns should
be right-aligned, with the header aligned the same way. Text, dates and other
values stay left-aligned.

## Findings (checked in the code on 2026-12-07)

- Cells are built as Rich `Text` by `styled_cell` in
  `src/mydba_tui/renderers/table.py`. Colour is chosen from the Python type
  (`cell_style`), but no justification is set, so every cell is left-aligned.
- Administration grids (`LiveTableView`, `KeyValueView`, the dynamic sys-view
  grid) are Textual `DataTable` widgets in
  `src/mydba_tui/ui/screens/administration.py`. Most rows there are built from
  display strings (for example `GridData.rows` in `services/performance.py`),
  so the Python type of a value is often already lost; only the text is known.
- The SQL Workspace results use the same cell renderer, and values keep their
  Python type there (int, float, Decimal).
- Some modals use Rich `Table` with `justify="right"` already (history table,
  `_grid_content` does not).
- Open design point: for string cells, a column is "numeric" only if every
  value in it is a number (or NULL, or an empty cell). Mixed columns such as
  `12 ms` or `1.5G` need a rule.

## User Stories and Acceptance Criteria

### 1. Numbers right-aligned in all grids
As a DBA, I want numeric columns right-aligned everywhere, so that I can
compare values by their digits.

- WHEN a grid column holds only numbers (int, float, Decimal), NULL or empty
  cells THEN the system SHALL right-align its cells and its header.
- WHEN a column holds anything else THEN the system SHALL keep it left-aligned.
- WHEN a grid is refreshed (live mode) or filtered THEN the alignment SHALL not
  change or flicker for the same columns.
- The rule SHALL apply to the SQL Workspace results, all Administration tabs,
  the Performance grids, the Object Browser sample data and indexes grids, and
  every other `DataTable` in the app.

### 2. One shared rule
As a maintainer, I want one place that decides the alignment, so that new grids
get it for free.

- The decision SHALL live in a shared helper next to `styled_cell` and be used
  by every grid; no grid SHALL carry its own alignment logic.

### 3. Formatted numbers
As a DBA, I want values such as `12.5 ms`, `1.5G`, `42%` and `1,234` to be
treated as numbers when the whole column has that shape.

- The system SHALL right-align a column whose values are all a number with an
  optional unit or suffix (rule to be fixed in design).

### 4. Exports unchanged
- Alignment SHALL affect only the screen. Exported files and copied values
  SHALL stay exactly as today.

## Out of Scope

- Changing number formats, thousands separators or decimal places.
- Centre alignment.
- Sorting.

## Open Questions

1. Formatted values (story 3): right-align by suffix pattern, or only pure
   numbers? Proposed: pattern (number plus optional unit).
2. Cells that show `NULL` in an otherwise numeric column: right-aligned with
   the numbers (proposed).
