# App Look and Focus Requirements

Status: **Notes only (2026-12-16)**, not yet a requirements document. Backlog item 11c, version 0.10.0.
Written while building `schema-details`; to be turned into requirements, design and tasks when the
spec starts.

## Goal

1. **Theme-aware colours everywhere.** Colours are theme variables (`$text-primary`, `$text-accent`,
   `$text-secondary`, `$text-warning`, `$text-success`, `$text-error`, `$border`, `$border-blurred`),
   not fixed names or hex values, so every view follows the light and the dark theme and the future
   themes (`themes-and-config-polish`, 0.11.0). The schema page and the grants tables already do this
   (`ui/schema_view.py`); the user likes the result.
2. **The user always sees what has focus.** Whatever has focus has a visible frame, in every module, on
   every screen, tab, grid, tree, editor, list, modal and button row. The SQL Workspace pattern is the
   reference: `border: tall $border-blurred;` and `:focus { border: tall $border; }` on
   `#results-panel` (`ui/screens/workspace.py`). Done so far in `schema-details`: the Object Browser tree
   and the schema page (`#browser-tree`, `#schema-scroll`).

## Colour decisions made on the schema page

- Text colours are the `$text-*` variants (`$text-primary`, `$text-accent`, `$text-secondary`,
  `$text-warning`, `$text-success`, `$text-error`): the plain `$primary` family was hard to read on the
  dark theme. Grant levels: GLOBAL warning, SCHEMA primary, TABLE success, COLUMN accent, routines
  secondary (`LEVEL_STYLE`).
- A host with `%` is bold red, a finding block is warning-coloured and a clear one success-coloured.
- The audit should reuse these names and the page helpers rather than invent new colours.

## Work

- **Audit** every focusable widget and every screen: Object Browser tabs and their scroll areas,
  Administration grids and detail windows, Monitoring graphs and tabs, Connection Profiles and Groups
  lists and forms, Settings, help browser, confirm and prompt dialogs, the action menu.
- **One shared CSS rule** (a base style in one place) instead of per-screen copies, so a new widget
  gets the frame by default; a test lists the focusable widget classes and fails for one without it.
- **Colour audit**: find the colour names and hex values in the Python code and the Markdown help
  (`[cyan]`, `[yellow]`, `[red]`, `#...`, `S_JSON_*` in `renderers/table.py`) and replace them by theme
  variables where the colour has a meaning (state, level, finding); syntax highlighting keeps its own
  palette (`ui/sql_theme.py`) but is checked on the light theme.
- **Check** every screen on `textual-dark` and `textual-light` with an SVG screenshot (project note
  "visual check of Textual screens").

## Constraints

Keys stay as in `docs/23-key-reference.md`; the frame must not change layout between focused and
blurred (the border is always there, only its colour changes); a screen reader or monochrome terminal
still gets the frame because it is a border, not only a colour.

## Open questions

1. Frame style: `tall` (as the Workspace) everywhere, or `round` for modals?
2. Should the footer or status bar also name the focused area ("Tree", "Page")?
