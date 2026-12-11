# Rendering

## Purpose

The Rendering subsystem is responsible for presenting information in a readable, consistent and terminal-friendly format.

Rendering is a core part of the user experience. The goal is not simply to print text, but to make complex database information easy to understand while working over SSH.

The rendering subsystem is independent from data retrieval. Its only responsibility is to transform already available data into a visual representation.

---

# Design Goals

The renderer should:

- Maximize readability.
- Minimize visual noise.
- Use colors consistently.
- Handle large objects gracefully.
- Support narrow terminals.
- Preserve performance.
- Remain predictable across the application.

---

# General Principles

Rendering should emphasize information, not decoration.

Visual elements must have meaning.

Examples include:

- Colors
- Alignment
- Indentation
- Grouping
- Borders
- Spacing

The same type of information should always be rendered the same way.

---

# Rendering Types

The renderer supports multiple output types.

These include:

- SQL
- DDL
- JSON
- Result tables
- Vertical output
- Metadata tables
- Trees
- Monitoring widgets
- Status panels

Each renderer has a dedicated implementation but follows the same visual guidelines.

---

# SQL Rendering

SQL displayed by the application should be:

- Syntax highlighted.
- Properly indented.
- Easy to scan.
- Scrollable.

Keywords should be visually distinct from identifiers and literals.

Version comments (`/*!80000 ... */`) and optimizer hints (`/*+ ... */`) are executable code and are shown differently from plain comments; see `docs/08-sql-workspace.md`, Syntax Highlighting. The SQL Workspace editor and every Rich view use one tokenizer and one style table, so the look is the same everywhere.

The formatting should resemble professionally formatted SQL rather than the raw output returned by MySQL.

---

# DDL Rendering

DDL uses the same syntax highlighting rules as SQL.

Long statements should remain readable without requiring horizontal scrolling whenever possible.

Objects such as:

- Tables
- Views
- Procedures
- Functions
- Events
- Triggers

all use the same renderer.

---

# JSON Rendering

JSON should always be formatted before display.

Requirements:

- Proper indentation.
- Syntax highlighting.
- Stable key ordering (when preserving the original order is not required).
- Scrollable output.

The renderer should make deeply nested JSON easy to inspect.

---

# Result Tables

The default presentation for query results is a tabular view.

Requirements:

- Column headers.
- Automatic column sizing where practical.
- Horizontal scrolling.
- Vertical scrolling.
- Stable alignment.

Numeric values should be right-aligned.

Text values should be left-aligned.

NULL values should be visually distinguishable.

## Numeric Column Rule

One shared rule (`renderers/table.py`) decides the alignment for every grid: the
Administration tables, Variables and Status, the breakdown detail grids, and the
SQL Workspace results.

- A column is numeric when it has at least one number and every other value is
  blank (`NULL`, empty, `-`, `—`). One text value makes the whole column text.
- A numeric column is right-aligned, header included. Other columns stay
  left-aligned.
- Where real types are known (SQL Workspace results), only typed numbers count;
  a `VARCHAR` holding `"123"` is text.
- Where cells are already display strings (Administration), a string counts as
  a number when it has the shape of one: sign, digits with optional thousands
  separators, fraction or exponent, and an optional unit from a fixed list
  (`%`, time units `ps` to `d`, `byte`/`bytes`, `B`, `KB` to `EB`, `KiB` to
  `EiB`, and single letters `K` to `E`). Dates, IP addresses and hex values are
  not numbers.
- The decision uses all rows, not only the filtered ones, so a filter never moves
  a column.
- Grids that only have display strings (Performance) also colour number-shaped
  values with the number colours: integers light green, fractions and values with
  a unit gold.
- Exports, the log file copy of results and vertical (`\G`) output are not
  affected.

---

# Vertical Output

The renderer supports a vertical presentation similar to the MySQL client's `\G` format.

Example:

```
*************************** 1. row ***************************

             id: 123
           name: Customer A
         status: ACTIVE
```

Requirements:

- Field names right-aligned.
- Values aligned after the separator.
- JSON values automatically formatted.
- Long values wrapped cleanly.
- Easy keyboard scrolling.

Vertical output is recommended for:

- Wide tables.
- JSON documents.
- Individual record inspection.

---

# Metadata Tables

Metadata views should prioritize readability over completeness.

Examples include:

- Columns
- Indexes
- Partitions
- Variables
- Status
- Users

Only the most useful information should be displayed by default.

Additional details remain available through dedicated views such as DDL.

---

# Tree Rendering

Hierarchical structures are displayed using a tree renderer.

Examples include:

- Object Browser
- Dependency graphs
- Schema navigation

Tree rendering should remain compact while clearly indicating parent-child relationships.

---

# Dependency Rendering

Dependencies should distinguish between:

Incoming dependencies

Examples:

- Tables referencing this table.

Outgoing dependencies

Examples:

- Procedures using the table.
- Views using the table.
- Functions using the table.

The presentation should make object relationships easy to understand.

---

# Monitoring Widgets

Monitoring information should be visually lightweight.

Simple line graphs are preferred.

The objective is operational awareness rather than detailed performance analysis.

Typical widgets include:

- Connections
- Queries per second
- InnoDB reads
- InnoDB writes
- Replication lag

---

# Status Indicators

Status values should use consistent colors.

Suggested meanings:

- Green → Healthy
- Yellow → Warning
- Orange → Attention required
- Red → Critical
- Gray → Informational

Color should supplement text rather than replace it.

---

# Environment Colors

Environment colors are defined by the connection profile.

Recommended mapping:

| Environment | Color |
|-------------|-------|
| Production | Red |
| Stage | Orange |
| QA | Light Blue |
| Development | Green |

The current environment remains visible in the application header.

---

# Copy Text

Everything the user sees can be copied with one key, without the mouse. Each view
prepares its copy text next to its display text, from the same data
(`renderers/copy_text.py`, `ui/copy_docs.py`, `ui/copying.py`), because the two are
not always the same.

- **Views about SQL** (Process List, Transactions, locks, a deadlock, grants, a
  statement digest, DDL and definitions) copy the statements first, closed with
  `;`, and write every other line as a `-- ` comment above the statement it
  belongs to (connection details, headings, a statement history as numbered
  comments). The result can be pasted into the SQL Workspace and run.
- **Views that only inform** (Replication, InnoDB Status, Variables, Status, the
  info tabs of the Object Browser) copy as plain text, with no comments:
  `Label: value`, and `name = value` for a variable.
- **A grid row** copies the selected row. A grid that has a detail view copies the
  same text as that view; a plain grid copies `Column: value` lines. A whole grid
  is exported, not copied.
- **Tables are copied as they are shown in the SQL Workspace results**, with the
  `result_format` setting (`renderers/table.py`, `table_text`). On screen, every
  table in a grid or a detail view is drawn the same way (`ui/widgets/grid_table.py`):
  numbers right-aligned, number-shaped values coloured.
- **Where it goes.** The text is kept in the app's own clipboard (`Ctrl+V`), sent
  to the terminal with OSC 52 (which sets the clipboard of the machine the terminal
  runs on, also over ssh or AWS SSM) and written with a local tool where one works.
  No terminal answers an OSC 52 write, so the message says what was done: green for
  copied or "sent to the terminal", a warning when the text is only in the app's
  clipboard. `F` saves the same text to a file. The `clipboard` setting and the
  terminals are in `docs/13-configuration.md` and `docs/23-key-reference.md`.
- Copy changes nothing and sends no statement; a view that is still loading is
  waited for.

---

# SQL Transparency

The renderer must never modify SQL statements in a way that changes their meaning.

Formatting affects presentation only.

The SQL log always contains the original executed SQL, with its comments, version comments and hints.

---

# Loading and Unavailable States

Data arrives later than the screen. Where it is not there yet, the screen says so and stays
usable: `⟳ Loading…` (or `⟳ Loading schema.table…`) in the place the data will appear (a
tree node's child, the content panel, a dialog's section), never a blank area that looks
like "no rows". Old data stays visible while new data loads. A read that fails shows the
error in the same place (`error_markup`); a read that is not permitted shows the
"unavailable" message, not an empty list. In single-connection mode a read waits for the
running SQL Workspace statement and says so.

---

# Performance

Rendering should remain efficient.

The renderer should avoid unnecessary recomputation while scrolling or navigating.

Large result sets should be rendered incrementally whenever practical.

---

# Accessibility

The renderer should not rely solely on color.

Information should remain understandable on monochrome terminals or when using custom color themes.

Alignment, spacing and formatting must continue to communicate structure even without colors.

---

# Theme Support

Rendering should be theme-aware.

Themes may customize:

- Colors
- Highlight styles
- Borders
- Selected items
- Status colors

Rendering behavior itself remains identical across themes.

---

# Design Principles

The Rendering subsystem follows these principles:

- Readability first.
- Consistency everywhere.
- Colors with meaning.
- Excellent support for SQL and JSON.
- Efficient rendering.
- Familiar terminal appearance.
- Predictable presentation.
