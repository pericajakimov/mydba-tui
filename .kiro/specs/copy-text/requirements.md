# Copy Text Requirements

Status: **Done 2026-12-09** (built, tested and confirmed by the user in the real app; keys and
messages changed in review are in `design.md`, sections 12 and 13).

## Goal

Everything the user sees in `mydba` can be copied to the clipboard of the machine
they are sitting at, with one key, without the mouse. Where a view is about SQL,
the copied text is SQL that can be pasted into the SQL Workspace and run; where a
view is only information, the copied text is plain text.

The main way `mydba` is used is on a tooling server in AWS, reached over
`aws ssm start-session` or ssh from a Mac, a Linux desktop or a Windows machine.
So "the clipboard" is the clipboard of the user's own machine, not the server's.

## Decisions (agreed 2026-12-09)

1. **Keyboard first; the mouse is out of scope.** No mouse selection, no buttons.
2. **One key, `G` ("Copy"), copies the whole view.** No block selection and no
   focus frames. Copying more than needed is fine; the user deletes the rest at
   the target. If this proves too coarse, a later spec improves it.
3. **Every view prepares its copy text next to its display text.** The copy text
   can differ from what is drawn (no colours or markup, SQL comments, tables as
   text).
4. **SQL-focused views: SQL first, details as comments.** Where the main point of
   a view is a statement (Process List, Transactions, locks, grants, DDL, ...),
   the other text (connection details, metadata) goes above it as `-- ` line
   comments, so the whole text can be pasted into the Workspace and run.
5. **Information views: plain text, no comments.** Replication (status, GTID
   sets), InnoDB Status, Variables, Status, Object Browser info tabs and the like
   copy as plain text. It is not SQL and is not meant to be run.
6. **Tables are copied as text, as they are shown.** Text tables use the
   `result_format` setting in `settings.yaml` (`mysql` bordered or `simple`), for
   how they are drawn and for the copy. Other export formats are not part of
   this spec.
7. **Whole grids are exported, not copied.** `G` on a grid copies the selected
   row. A whole grid goes through the Export process (see story 8).
8. **A message after every copy**, short-lived like the other messages.
9. **One spec for all screens.** Name `copy-text` (not `sql-copy`).
10. **As compatible as possible.** `mydba` is not only for one user: the copy must
    work with the common terminals on macOS, Linux desktops and Windows (to a
    server over ssh or AWS SSM), with and without `tmux`. Where a terminal
    cannot accept a copy from a server, the app says so and offers a way out.
11. **Not in this spec:** Monitoring (graphs), connection profiles, groups and
    forms. Whole-grid export is a separate item in a later version (not 0.9.0).
12. **Variables and Status copy as `name = value`**, nothing more. No `SET`
    statement: the DBA knows what scope or server type needs.
13. **The SQL Workspace gets a context copy.** A "Copy" action (key `G` when the
    results panel has focus, and an entry in the `F2` menu) that copies the
    results when the results have focus and the SQL when the editor has focus.
    `Ctrl+A`, `Ctrl+C` in the editor stays as it is.
14. **A copy waits for a view that is still loading** (statement history, grants,
    the Top Queries sample), then copies.

## Findings (checked in the code on 2026-12-09, Textual 8.2.8)

### How the clipboard works today

- `App.copy_to_clipboard(text)` does two things: it keeps the text in Textual's
  own clipboard (what `Ctrl+V` pastes inside `mydba`), and it writes an OSC 52
  escape sequence to the terminal. Only the terminal can turn that sequence into
  a write to the system clipboard, and it does so on the **user's** machine, which
  is why it is the one mechanism that works from a server over ssh or SSM.
- The sequence is written with Textual's own framing. It is not wrapped for
  `tmux` or `screen`, which need their own setting or a wrapped sequence to pass
  it on.
- Textual's own documentation says it does not work in the macOS Terminal app.
- **Terminal support for OSC 52 writes** (from public sources, not tested here;
  one list is from 2021, so every line is to be checked by a task before the
  key reference states it):

  | Terminal | OSC 52 write |
  |---|---|
  | iTerm2 (macOS) | yes, but the setting "Applications in terminal may access clipboard" must be on (to verify the default) |
  | macOS Terminal | no |
  | kitty, Alacritty, WezTerm | yes |
  | Windows Terminal | yes |
  | GNOME Terminal and other VTE terminals (Ubuntu desktop default) | no, VTE has refused it for years (to verify for current versions); remote copy is not possible there |
  | Konsole, xfce4-terminal, VS Code terminal | not known; check |
  | `tmux` | forwards a program's sequence only with `set -g set-clipboard on` (the default `external` does not); `allow-passthrough on` is the other route, with the sequence wrapped for tmux |
  | `screen` | reported yes |

  So for a Linux desktop user whose terminal is GNOME Terminal, a server copy
  cannot reach the clipboard by OSC 52. That user needs a different terminal or
  the fallback in story 5.
- No local tool can help on the server: `pbcopy`, `xclip`, `wl-copy` and `clip.exe`
  write to the machine the app runs on. On a tooling server there is no display,
  and an ssh or SSM session does not reliably set `SSH_CONNECTION`, so "am I
  remote" cannot be told from the environment alone.
- Nothing in the app calls `copy_to_clipboard` today. `Ctrl+C` is Textual's copy
  of selected text and stays as it is.
- The editor of the SQL Workspace already copies with `Ctrl+A`, `Ctrl+C`.

### What each view shows and has today

| Where | What is shown | Built from | Copy text (this spec) |
|---|---|---|---|
| Object Browser, DDL tab | `SHOW CREATE` text | one `Static` (`_update_tab_sql`) | the DDL, as SQL |
| Object Browser, General tab of a view, routine, trigger, event | metadata, then the definition or body | `Static` metadata plus `Static` body (`_update_tab_with_body`) | metadata as `--` comments, then the SQL |
| Object Browser, Triggers tab of a table | one body per trigger | one `Static` per trigger | each trigger's details as comments, then its SQL |
| Object Browser, other tabs (General of a table, Columns, Indexes, Foreign Keys, Partitions, Dependencies, Grants, sample data, and so on) | information, some as tables | `Static` per tab | plain text; tables per `result_format` |
| Process List | grid, `Info` cut at 80 characters; detail modal | `DataTable`; `Static`s | row or modal: connection details as `--` comments, then the full query (the Workspace snippet `T` already builds the same shape in `_build_workspace_snippet`) |
| Connections | grid | `DataTable` | selected row as plain `Column: value` lines |
| Transactions | grid; modal with the statement and a statement history table | `DataTable`; `Static`s | details as comments, the current statement, the history as numbered comments with each statement |
| InnoDB Locks, Metadata Locks | grid; modal with waiting and blocking statements and the blocker's history | `DataTable`; `Static`s | details and who-is-who as comments, then each statement under its heading comment |
| InnoDB Status | summary pane; deadlock modal | `Static`s | pane as plain text; deadlock: its text as comments with its SQL blocks as SQL |
| Replication | banner, status, lag, body (all channels' details, GTID sets) | four `Static`s | all details of the tab as plain text |
| Users | grid; detail modal with the account summary and the `GRANT` statements | `DataTable`; `Static`s | summary as comments, then the grants, each ending with `;` |
| Variables, Status | key/value grid; detail modal with the full name and value | `DataTable`; `Static`s | modal: `name = value`; grid row: the same |
| Performance, Top Queries and Full Scans | grid with digest text cut by the sys view; modal with the normalized and the sample statement | `DataTable`; `Static`s | row details as comments, then the full statement (the sample when the server has one, else the normalized text, as `T` does) |
| Performance, other grids (Users, Hosts, Waits, I/O, Tables, Indexes, Memory) | grid; breakdown modal with several text tables | `DataTable`; Rich `Table` in `Static`s | grid row: `Column: value` lines; modal: every table as text per `result_format` under a heading line |
| Performance, Redundant Indexes breakdown | a table with a `sql_drop_index` column | Rich `Table` | table as text, plus the `ALTER TABLE ... DROP INDEX` statements as SQL |
| Monitoring | graphs, readouts, an instant-metrics strip | `Static`, plot widgets | not copied (out of scope) |
| SQL Workspace | editor; results blocks | `SqlTextArea`; `Static`s | context copy: results focused copies the results (statement, table per `result_format`, summary), editor focused copies the selection or all the SQL |
| Connection profiles, groups, forms | profiles, groups | `ListView`, forms | not copied (out of scope) |

### Other findings

- The tables inside modals (`_grid_content`, `_history_content`) are Rich `Table`
  objects today; they are not drawn through the `result_format` setting. Only the
  SQL Workspace results use it (`_build_table_text`, `_build_table_plain`).
- The Export process (`exporters`, `export_result_set`) exists only in the SQL
  Workspace. The Administration grids have no export.
- **The key is `G`** ("grab", next to `C` for Copy; chosen by the user 2026-12-09,
  first proposed as `Y`). `G` is free on every screen that gets the copy key (no
  app or Textual binding). It is used elsewhere in two places that do not
  clash: on the Connection Profiles screen `G` opens the groups (profiles are
  not copied), and in the SQL Workspace `F2` menu `G` is "Save session log"
  (the menu's own letter for "Copy" and "Save copy to file" is chosen in design
  so no letter repeats in that menu). `C` is Connections, `Ctrl+Y` is redo.

## Principles

1. Keys work in any terminal: no `Ctrl+Shift+`, `Alt+`, `Shift+F`. `G` is a
   plain letter, case-insensitive (built by `keymap.bindings`).
2. Standard keys keep their meaning; `Ctrl+C` is not changed.
3. The key is added to `ui/keymap.py` first, then to `docs/23-key-reference.md`.
4. Copy changes nothing on the server and sends no statement. Where the text must
   be read first, a worker reads it (no query on the UI thread).
5. The copy text never contains secrets: no passwords, and nothing from
   connection profiles.
6. What is copied is what is true at the moment of the copy: the data the view
   holds, not a fresh read (except the Top Queries sample, as `T` does).

## User Stories and Acceptance Criteria

### 1. One copy key on every information screen
As a DBA, I want to press one key on any screen or modal that shows information
and have what I see on my clipboard.

- `G` SHALL be bound on every screen, tab and modal listed in the findings table
  and shown in the footer as `G Copy`.
  Modals that have no footer SHALL show the key in their title row or last line,
  built from the keymap.
- On a grid, `G` SHALL copy the selected row (the same text as the row's detail
  modal when it has one, built from the same data; the modal and the grid SHALL
  NOT each have their own formatting code). With no row selected, a message says
  so.
- In a modal, `G` SHALL copy the whole modal content.
- On a tab of a screen (Replication, InnoDB Status, Object Browser tabs), `G`
  SHALL copy the whole tab content.
- **SQL Workspace.** The editor types letters, so `G` cannot be its key. The
  `F2` menu SHALL have one "Copy" entry whose label follows the focus: "Copy
  results" when the results panel has focus, "Copy SQL" when the editor has
  focus (the selection, or all the text when nothing is selected). With the
  results panel focused, `G` SHALL do the same as "Copy results". `Ctrl+A`,
  `Ctrl+C` in the editor keeps working as today (Textual copies the selection,
  no message); the menu entry adds the message. The menu SHALL know which part
  had focus when it was opened, and `docs/23-key-reference.md` SHALL list both.
- A typing field never loses a letter: a focused filter input still types `g`
  (a focused input takes letters before bindings).
- The key SHALL be one row per scope in `ui/keymap.py`, listed in
  `docs/23-key-reference.md`; the existing key reference test covers both.

### 2. A copy text is built next to every display text
- Where a view prepares text for display, it SHALL prepare the copy text from the
  same data, in the same place, so the two cannot drift apart. There SHALL be one
  shared way to ask a view for its copy text (design decides the shape; a view
  that has no copy text SHALL be found by a test).
- The copy text SHALL contain no Rich markup, colours, ellipsis from a cut grid
  cell or loading marker; it SHALL contain the full values (the full query, not
  the cut cell).
- While a view is still loading, `G` SHALL wait for the load to finish (it
  shows "Waiting for the data to copy it"), then copy. If the load fails, the
  copy SHALL contain what is there with the error line as plain text or comment
  (by the view's kind), and the message SHALL say it is incomplete. It SHALL
  NOT copy the word "Loading". A second `G` or `Esc` while waiting cancels the
  wait.

### 3. SQL-focused views: SQL first, details as comments
- Statements SHALL be copied as they are: line breaks, comments, version comments
  and hints kept, nothing added to them. Each statement keeps or gets a closing
  `;` so a pasted block runs.
- Every other text of the view (connection details, thread and transaction
  data, headings, metadata) SHALL be written as `-- ` line comments above the
  statement it belongs to, one comment line per line of text. A heading line
  ("Waiting", "Blocking") comes before its statement.
- Tables inside such a view (the statement history) SHALL be written as comment
  lines, each statement of the history as its own line group: a numbered
  comment with its duration, then the statement.
- The pasted result SHALL run in the SQL Workspace without edits (a test parses
  every SQL-focused copy text with the shared tokenizer and checks that all
  non-comment, non-statement lines are absent).

### 4. Information views: plain text
- Replication, InnoDB Status, Variables, Status, Object Browser info tabs and
  the other non-SQL views SHALL copy as plain text, labels and values as they are
  shown (`Label: value`; a variable as `name = value`), with no `-- ` comments.
- Wide values (GTID sets, long variable values) SHALL be copied whole, not
  wrapped or cut, one value per line.

### 5. The clipboard of the user's machine
- A copy SHALL always write to Textual's clipboard (so `Ctrl+V` in `mydba` pastes
  it) and to the terminal through OSC 52, which reaches the clipboard of the
  machine the terminal runs on, whether `mydba` runs there or on a server.
- When the app runs on a machine that has a system clipboard tool and a display
  (macOS: `pbcopy`; Linux with a display: `wl-copy` or `xclip` or `xsel`), the
  copy SHALL also be written there, so the local app works in a terminal that
  ignores OSC 52 (macOS Terminal). On a server without a display this part SHALL
  be skipped without an error.
- The OSC 52 sequence SHALL be written so it also passes through `tmux` and
  `screen` where those allow it (design decides the wrapping), and the text
  SHALL be encoded as UTF-8.
- **Setting `clipboard`** (agreed 2026-12-09). `settings.yaml` gets this key, and
  `docs/13-configuration.md`, the comment `config` writes into `settings.yaml`
  and `docs/23-key-reference.md` SHALL explain each value in these words (or
  better):

  | Value | What it does | Use it when |
  |---|---|---|
  | `auto` (default) | Always keeps the text in `mydba`'s own clipboard (`Ctrl+V` pastes it inside the app). Sends it to the terminal with OSC 52, so the clipboard of the machine the terminal runs on is set. Also writes it with a local tool (`pbcopy` on macOS; `wl-copy`, `xclip` or `xsel` on a Linux desktop with a display) when the app runs where one works. Chooses the message colour from what it can tell about the terminal (below). | Almost always. |
  | `osc52` | Own clipboard and OSC 52 only, no local tool. Tells the app that the terminal accepts OSC 52, so the message is the green one without any check. | You work over ssh or SSM and know your terminal accepts OSC 52 (iTerm2 with the setting on, kitty, WezTerm, Windows Terminal), and `auto` shows the warning by mistake. |
  | `local` | Own clipboard and the local tool only; no escape sequence is sent to the terminal. | `mydba` runs on your own machine in a terminal that ignores OSC 52 (macOS Terminal, GNOME Terminal), or a terminal that prints the sequence as garbage. |
  | `off` | Own clipboard only. Nothing is sent to the terminal or to the system. The message is the warning one. | Policy or taste: a program on a server must not write to your clipboard (OSC 52 lets it), or you only paste inside `mydba`. |

  The default is `auto`. An unknown value is reported at start-up and treated
  as `auto`.
- **What the app can and cannot know.** There is no answer from a terminal to an
  OSC 52 write, so the app cannot see whether the text arrived. It can only
  judge from signals, and the signal depends on where it runs: environment
  variables of the terminal (`TERM_PROGRAM=Apple_Terminal`, `VTE_VERSION` for
  GNOME Terminal and other VTE terminals, `WT_SESSION`, `KITTY_WINDOW_ID`,
  `LC_TERMINAL=iTerm2`, `TMUX`, `STY`), the terminal's answer to a capability
  query where it gives one (design checks `DA1` attribute 52 and `XTGETTCAP`),
  and the `clipboard` setting. On the same machine these are reliable. Over ssh
  or SSM most of those variables are **not** sent to the server (ssh sends
  `TERM` and, when allowed, `LC_*`), so there the result is often "unknown".
  The app SHALL use three states and show the matching message (story 6):
  *accepted* (known to work, or `osc52` set), *refused* (known not to work, or
  `local` / `off` set), *unknown*.
- **A server has no clipboard.** A headless server (an Ubuntu tooling server over
  ssh or SSM) has no display, so no `xclip`, `xsel` or `wl-copy` can work there,
  and nothing it could write is ever visible on your machine. Only OSC 52,
  carried back through the terminal session, can reach your clipboard. A
  forwarded display (`ssh -X`) is the one exception, and then the local tool
  works as on a desktop.
- A very large text SHALL be handled: the limit that terminals accept SHALL be
  found in design (measured or documented), and a copy over the limit SHALL say
  so in the message and name the fallback (below), not fail silently.
- Because no program can tell for sure whether the terminal accepted the sequence,
  the message SHALL say what it did, not promise that the system clipboard
  changed (story 6). `docs/23-key-reference.md` SHALL explain this and list what
  to set up per terminal and for `tmux`.
- **Fallbacks when the terminal cannot take OSC 52** (GNOME Terminal, macOS
  Terminal against a server, tmux without the setting): the text is in Textual's
  clipboard, so `Ctrl+V` in the SQL Workspace editor pastes it and `Ctrl+S`
  saves it to a file. The key reference SHALL describe this as the last resort
  and SHALL list, per terminal, what to set up or which terminal to use. Whether
  the dedicated "save to a file" action is in story 5a.
- **Terminal checks are a release-time job.** The terminals and set-ups to try
  are listed in `docs/24-terminal-test-plan.md`. The user runs them in the
  final test round before 1.0 (as far as the machines allow), and the result is
  recorded in that document and in the key reference (tested, or "from
  documentation"). The tasks of this spec only write the plan and use what is
  known; they do not wait for the round. The reminder is in `ROADMAP.md`
  (1.0.0), `docs/21-project-status.md` and the backlog item
  `release-1-0-readiness`.

### 5a. Save the copy text to a file (agreed 2026-12-09)
As a DBA on a server whose terminal cannot hand text to my clipboard, I want to
write the copy text to a file I can fetch.

- A second action, "Save copy to file", SHALL be reachable from every screen,
  tab and modal where `G` works, by one key in the keymap (the letter is chosen
  in design; not `S`, which is reserved for Settings) and, in the SQL Workspace,
  as an entry of the `F2` menu next to "Copy". It builds the same copy text as
  `G` (including the wait for a loading view) and writes it instead of copying.
- It SHALL reuse the file dialog the Workspace uses for `Ctrl+S`, with a
  proposed name (`mydba-<view>-<yyyymmdd-hhmmss>.sql` for SQL-focused text,
  `.txt` for the rest) in the user's home directory, and ask before overwriting.
- A message SHALL say where the file is. Failures (no permission, no space) say
  why, as other file errors do.
- The *refused* and *unknown* messages of story 6 SHALL name this key, so the
  way out is in front of the user at the moment the copy might not have arrived.
- The file contains only the copy text, never secrets (principle 5).

### 6. Message
- Every copy SHALL show one message that disappears by itself after a few
  seconds, like the other messages (not kept until `Ctrl+N`). It names the view
  and the size, for example "Copied Process List row 4217 (1,240 characters)".
  Its colour and its second half depend on the state of story 5:

  | State | Message | Severity |
  |---|---|---|
  | accepted | "Copied ... to the clipboard." | information (green) |
  | unknown | "Copied ... and sent to the terminal. If it does not arrive: <key> saves it to a file." | information (green) |
  | refused | "Copied ... to mydba's clipboard only (this terminal does not take a copy from the app). Ctrl+V pastes it inside mydba; <key> saves it to a file." | warning |
  | a local tool wrote it | "Copied ... to the clipboard." (state *accepted*, whatever OSC 52 says) | information (green) |

- Nothing to copy SHALL show a warning ("Nothing to copy").
- A failure to write to a local clipboard tool SHALL NOT show an error when OSC 52
  was written; it is logged in `app.log` at DEBUG.

### 7. Tables follow `result_format`
- Text tables in modals and views (breakdowns, statement history, Replication
  tables, Object Browser tables) SHALL be drawn and copied through the same
  helper as the SQL Workspace results, using the `result_format` setting.
- The comment in `settings.yaml` for `result_format` SHALL say it applies to
  every table shown as text, not only the Workspace results (`config` writes it).
- Aligned numbers (right-aligned numeric columns, `docs/09-rendering.md` Numeric
  Column Rule) SHALL be the same in the display and in the copy.
- The `DataTable` grids keep their look; their copy is the selected row.

### 8. Export for the Administration grids (later, not this spec)
- A whole grid is exported through the same Export process as the SQL Workspace
  results. Decided 2026-12-09: this is its own backlog item `grid-export`, in a
  later version than 0.9.0 (listed in `ROADMAP.md` and `docs/21-project-status.md`).
  This spec only makes sure the row copy does not take a key the export will need.

### 9. No regressions
- `T`, `K`, `Q`, `H`, `Ctrl+C` and every other key keep working; no two actions
  share a key on one screen (the keymap test).
- `G` does not run a statement on the UI thread (`Query on UI thread` stays
  absent from `app.log`).
- `docs/09-rendering.md` has a "Copy Text" section; `docs/23-key-reference.md`,
  `docs/13-configuration.md` (`result_format`), `README.md`, `ROADMAP.md`,
  `CHANGELOG.md`, `docs/21-project-status.md` and the decision log are updated
  when the spec is done.

## Out of Scope
- The mouse: selecting text, buttons, clicks.
- Selecting part of a view with the keyboard (a later spec if `G` is too coarse).
- Other copy formats (TSV, Markdown, JSON, `INSERT`); the Export process owns
  those.
- Exporting a whole Administration grid (story 8, its own item).
- Monitoring, connection profiles, groups and forms.
- `SET GLOBAL` or `SET SESSION` statements for variables.
- Reading the system clipboard (`Ctrl+V` stays as it is).
- The content of the `F1` help (`contextual-help`).

## Open Questions

All answered 2026-12-09: terminals (as compatible as possible), grid export (own
later item), waiting on a loading view, Workspace context copy, Monitoring and
profiles out, variables as `name = value`, the `clipboard` setting (four values,
each explained), the warning for a terminal that refuses OSC 52, a green message
for the unknown state with the way out named, a save-to-file action (story 5a),
terminal checks left to the final test round (`docs/24-terminal-test-plan.md`).

To decide in design (not questions for the user): the letter of the save-to-file
key; the OSC 52 wrapping for `tmux` and `screen`; the size limit of a copy;
how the app reads the terminal's signals; the shape of the copy-text interface
that every view implements.
