# Copy Text Design

Status: **Done 2026-12-09** (sections 12 and 13 record what changed while building and after the first real-app test).

## Overview

`G` copies what the user sees; `F` writes the same text to a file. Six parts,
built in this order (the order of the tasks):

1. `renderers/copy_text.py`: pure functions that build copy text (SQL with
   comment headers, plain text, tables). No Textual import.
2. `renderers/table.py` + `config/settings.py`: the text table helper moves out
   of the SQL Workspace so every view uses it with `result_format`; the new
   `clipboard` setting.
3. `utils/terminal_caps.py`, `utils/clipboard_tools.py`, `ui/clipboard.py`: how
   a text reaches the user's clipboard, and the state (accepted, unknown,
   refused) that decides the message.
4. `ui/copying.py`: `CopyDoc` and the `CopyMixin` that gives a screen, view or
   modal the actions `G` and `F`, the wait for a loading view, and the message.
5. The views: each one answers `copy_doc()` from the data it already holds.
6. Keys, footer, F2 menu, `docs/23-key-reference.md`, the other docs.

## Findings that shape the design

Checked in the code on 2026-12-09 (Textual 8.2.8) unless noted.

- **Display text and copy text can come from one place for information views.**
  Those views draw Rich-markup strings (`[dim]Engine:[/dim] InnoDB`). Textual's
  `Content.from_markup(markup).plain` gives the shown text exactly (tested with
  `[dim]`, `[bold green]` and an escaped `\[x]`). So an information view does not
  need a second formatting routine: its copy text is its display text, stripped.
  Only SQL-focused views need real builders (comments, statements).
- **`Static.content`** returns what the widget was last given (a markup string,
  a `Content`, a Rich `Text` or a Rich renderable), so a view made of `Static`s
  (Replication, InnoDB Status, the Workspace results) can be read back without
  the screen keeping a copy of every update.
- **The SQL-focused details already exist as lists of lines.** The detail modals
  build `meta_lines` for display, and `_build_workspace_snippet` and
  `_build_transaction_snippet` already build `-- label: value` headers plus the
  query for `T` ("To Workspace"). The copy text of those views is the same
  shape with `;` closing the statement.
- **Statement text is cut in the grids** (Process List 80, Transactions 80, lock
  waits 60 characters, the sys view's own cut for digests). The full text is in
  the row object (`proc.info`, `trx.query`, `lw.waiting_query`), except the
  digest sample, which `T` reads on a worker (`fetch_statement_digest_sample`).
- **Modals load parts later**, each with `BackgroundLoad`: the statement history
  (`_start_history_load`), the grants, the digest sample, each breakdown
  sub-tab (loaded only the first time its tab is shown). `BackgroundLoad.running`
  says whether a load is in flight.
- **Tables in modals are Rich `Table`s** (`_grid_content`, `_history_content`) and
  do not follow `result_format`. Only the Workspace results use it
  (`_build_table_text`, `_build_table_plain`, private to `workspace.py`).
  `docs/13-configuration.md` does not mention `result_format` at all; the comment
  that `save_settings` writes calls it "Table format for SQL Workspace query
  results".
- **Clipboard writing.** `App.copy_to_clipboard(text)` stores the text in
  `App._clipboard` (what `Ctrl+V` pastes) and writes
  `ESC ] 52 ; c ; <base64> BEL` through `driver.write`. It is not wrapped for
  `tmux` and has no size check. `App.clipboard` only reads. `Screen.copy_text`
  (`Ctrl+C`) calls it.
- **Keys.** Free letters on every screen that gets the copy keys: `G` (chosen by
  the user) and `F` (chosen here for "File"). In the SQL Workspace `F2` menu
  `G` is "Save session log", so that menu uses `Y` and `F` for the new entries.
  A focused `Input` or `TextArea` takes a letter before a binding (checked in
  `keymap-review`), so `G` and `F` are safe next to the filter box and the editor.
- **`_FilePromptScreen`** (the file dialog behind `Ctrl+S`, Export and Save log) is
  private to `workspace.py`. It does not ask before overwriting; the exporters
  refuse an existing file.
- **No terminal answers an OSC 52 write.** A terminal that ignores the sequence
  or has the setting off gives no sign. The only real signals are on the
  machine itself (environment variables) and, inside `tmux`, the tmux options.
- **Terminal variables do not cross ssh or SSM.** ssh sends `TERM` and, where the
  server's `AcceptEnv` allows, `LC_*` (Ubuntu's default allows `LANG` and
  `LC_*`; iTerm2 sets `LC_TERMINAL`). Not verified for `aws ssm start-session`.

## 1. Copy text: `renderers/copy_text.py`

Plain functions, tested without Textual. Two kinds of document:

```python
@dataclass(frozen=True)
class CopyDoc:
    text: str            # what goes to the clipboard or the file
    kind: Literal["sql", "info"]   # decides the file extension and the message
    label: str           # "Process List session 4217", for the message
    complete: bool = True   # False when a part failed to load
```

(`CopyDoc` lives in `renderers/copy_text.py`; `ui/copying.py` imports it.)

### SQL-focused documents (decision 4)

```python
def comment_lines(text: str) -> str          # every line prefixed "-- " ("--" for a blank line)
def terminate(sql: str) -> str               # add ";" unless the statement already ends with one
def sql_document(title, details, parts) -> str
```

- `details` is a list of `(label, value)` pairs, written as `-- label: value`
  (a value with several lines becomes several comment lines, each prefixed, so
  nothing in a value can leave the comment).
- `parts` is a list of `Part(heading, sql | None, note | None)`. A part writes
  `-- heading`, then its statement closed with `;`, or `-- note` when there is
  none ("No active query.", "None (idle in transaction)."). Parts are separated
  by a blank line.
- `terminate`: the statement text is kept exactly (comments, version comments,
  hints, line breaks). If its last non-blank line is a `--` or `#` comment, the
  `;` goes on a new line so the comment cannot swallow it. A statement that
  already ends with `;` is left alone. An empty statement is not written.
- A test removes every `-- ` line from a document and checks that what is left is
  the statements and blank lines only. That is how "paste and run" is verified
  (decision 4).

Example, a Process List row:

```
-- Process List: session 4217
-- Connection Id: 4217
-- User: app
-- Host: 10.0.4.12:51022
-- DB: shop
-- Command: Query
-- Time: 12 s
-- State: Sending data
-- Program: orders-api

SELECT o.id, c.name
FROM orders o
JOIN customers c ON c.id = o.customer_id
WHERE o.created > NOW() - INTERVAL 1 DAY;
```

Example, an InnoDB lock wait (both statements, then the blocker's history):

```
-- Lock wait
-- Table: shop.orders
-- Wait age: 8 s
...

-- Waiting: session 4217 (app@10.0.4.12) lock mode X,REC_NOT_GAP
UPDATE orders SET status = 'paid' WHERE id = 91;

-- Blocking: session 4102 (batch@10.0.4.7) lock mode X
-- None (idle in transaction).

-- Blocking session statement history
-- #1  0.4 ms
SELECT ...;
-- #2  12.1 ms
UPDATE ...;
```

### Information documents (decision 5)

```python
def info_document(title: str, body: str) -> str   # "title\n\nbody" (title line, blank line, text)
def markup_to_plain(markup: str) -> str           # Content.from_markup(markup).plain
def key_value_lines(pairs) -> str                 # "name = value" lines, or "Label: value" for details
```

No comment prefix. A variable or status counter is `name = value`; a detail row
is `Label: value`. Wide values (GTID sets, long variables) are written whole,
one value per line, never wrapped or cut.

### Tables

`renderers/table.py` gets `table_text(columns, rows, fmt) -> str` (plain) and
`table_rich(columns, rows, fmt) -> rich.text.Text` (coloured), moved from
`workspace.py` (`_build_table_plain`, `_build_table_text`) with the same output.
Both take `fmt` from `settings.result_format` (`mysql` bordered, `simple`
plain). A table inside a SQL-focused document is written through
`comment_lines` (every line a comment). In an information document it is written
as it is.

## 2. What each view copies

`G` copies one `CopyDoc`; "row" means the selected grid row, "view" the whole
modal or tab.

| View | `copy_doc()` built from | Kind |
|---|---|---|
| Process List (grid row and session modal) | `ProcessRow`: details from one shared `session_details(proc)` (the modal's `meta_lines` become markup built from the same pairs), then `proc.info` | sql |
| Transactions (row and modal) | `TransactionRow` details, current statement, statement history | sql |
| InnoDB Locks, Metadata Locks (row and modal) | `LockWait` / `MetadataLockWait` details, waiting statement, blocking statement (or "idle"), history of the blocker | sql |
| InnoDB Status pane | the Statics `#ist-banner`, `#ist-status`, `#ist-body` read back with `Static.content` (not the chart) | info |
| InnoDB deadlock modal | `split_deadlock_blocks(dl.text)`: text blocks as comments, SQL blocks as statements; details as comments | sql |
| Replication tab | `#repl-banner`, `#repl-status`, `#repl-lag`, `#repl-body` read back | info |
| Users (row and modal) | account details as comments, each grant closed with `;` (waits for the grants) | sql |
| Variables, Status (row and modal) | `name = value` | info |
| Connections and other grids with no SQL (Performance Users, Hosts, Waits, I/O, Tables, Indexes, Memory) | selected row: `Column: value` from the column labels and the row's plain cells | info |
| Performance Top Queries and Full Scans (row and digest modal) | one builder `digest_document(digest, row, sample)`: digest details as comments, "Normalized statement", "Sample statement". From the grid, the sample is read first on a worker (as `T` does) | sql |
| Performance breakdown modals | title line, then the **active** sub-tab's table (`table_text`, `result_format`); the Redundant Indexes tab also gets its `sql_drop_index` statements as SQL | info (sql for Redundant Indexes) |
| Object Browser, DDL tab | the DDL, closed with `;` | sql |
| Object Browser, General tab of a view, routine, trigger, event | `-- Kind schema.name`, details as comments, the body as SQL | sql |
| Object Browser, Triggers tab of a table | per trigger: details as comments, then its body | sql |
| Object Browser, every other tab (General of a table, Columns, Indexes, Foreign Keys, Partitions, Grants, Dependencies, Parameters, sample data) | the tab's display markup stripped, with a title line `schema.object: Tab name` | info |
| SQL Workspace, results | the children of `#results-panel` read back (statement, table, summary), without the placeholder and the "running" line | info |
| SQL Workspace, editor | the selection, or all the text when nothing is selected, as typed (no `;` added) | sql |

Decisions made here, for the review:

- **A modal with sub-tabs copies the active sub-tab.** Sub-tabs load only when
  shown, so "everything" would cost extra statements; the user copies what is in
  front of them (the same rule as the Object Browser tabs).
- **The statement history keeps its table on screen.** It is not drawn through
  `result_format` because its cells are multi-line SQL (a text table cannot hold
  them). It is copied as numbered comments with their statements. This is the
  one table of requirement 7 that is not drawn by the shared helper.
- **Grid row without SQL** copies `Column: value` lines. The grid is not copied
  whole (that is the later `grid-export`).
- **Information documents start with a title line** (`shop.orders: Columns`), so a
  paste into a chat or a ticket says what it is.

## 3. The mixin: `ui/copying.py`

```python
class CopyMixin:
    """The G and F actions for a screen, a view or a modal."""
    def copy_doc(self) -> CopyDoc | None: ...      # None: nothing to copy
    def copy_loads(self) -> list[BackgroundLoad]: ...   # loads that must finish first
    def action_copy_text(self) -> None             # G
    def action_copy_file(self) -> None             # F
```

- Attribute names start with `_cp_` (reserved-name rule from the project notes);
  no `on_*` handlers (a mixin handler runs for every class in the MRO); the poll
  timer is stopped by `_on_unmount`.
- **Flow.** `doc = copy_doc()`. `None` shows "Nothing to copy." (warning). If any
  load in `copy_loads()` is `running`, the toast "Waiting for the data to copy
  it" shows (3 s) and a timer (0.2 s) checks again; when all loads have finished
  (success or failure) the copy runs. A second `G` or `F`, or closing the modal,
  cancels the wait. The wait ends after 30 s with a copy of what is there and
  `complete=False`. A failed load puts its error line into the document (a
  comment in a SQL document, a plain line in an information one), and the
  message says "incomplete".
- Loads that start only because of the copy (the Top Queries sample) are started by
  the view's `copy_doc` preparation with `use="ui"`, like `T`; the UI thread never
  sends a statement.
- `copy_doc()` is called on the UI thread and only reads data the view already
  holds. For markup views it strips markup; it never touches the database.
- **Where the mixin is used:** `LiveTableView` (default: the selected row;
  `ProcessListView`, `TransactionsView`, `LocksView`, `MetadataLocksView`,
  `UsersView`, `TopQueriesView` override), `KeyValueView`, `ReplicationView`,
  `InnoDbStatusView`, the detail modals, `MainWorkspaceScreen` (the active tab),
  `SQLWorkspaceScreen`.
- **Message** (`G`): `Copied <label> (<n> characters).` and a tail that depends on
  the state of section 4. `F`: `Saved <label> to <path>.`

| State | Tail | Severity | Timeout |
|---|---|---|---|
| accepted | none | information | 4 s |
| unknown | `Sent to the terminal. If it does not arrive: F saves it to a file.` | information | 4 s |
| refused | `Only in mydba's clipboard (this terminal does not take a copy from the app). Ctrl+V pastes it here; F saves it to a file.` | warning | 8 s |
| over the size limit | `Too large for the terminal (<n> KB). Saved in mydba's clipboard only; F saves it to a file.` | warning | 8 s |
| incomplete (load failed or timed out) | `Incomplete: <what> did not load.` added to any of the above | warning | 8 s |

The key names in the tails come from the keymap rows (`keymap.footer_key`), so a
changed key cannot leave a stale message. Messages are ordinary `notify`
calls; `Ctrl+N` still dismisses them.

## 4. The clipboard: `ui/clipboard.py`

```python
class ClipboardState(Enum): ACCEPTED, UNKNOWN, REFUSED
@dataclass(frozen=True)
class ClipboardResult:
    state: ClipboardState
    oversize: bool = False
    detail: str = ""        # for app.log: "osc52+pbcopy", "osc52:tmux-not-forwarding"
def put(app, text: str, mode: str, done: Callable[[ClipboardResult], None]) -> None
```

`put` runs on the UI thread, does the quick parts there and the slow part on a
worker, and calls `done` on the UI thread when the result is known (at once when
no local tool is involved).

1. **Textual's clipboard, always.** For `auto` and `osc52` this is
   `app.copy_to_clipboard(text)` (public; it also writes a plain OSC 52). For
   `local` and `off` no sequence may be sent, and Textual has no public call for
   "set the clipboard, write nothing", so the text is stored in `app._clipboard`
   directly (private; see risk 1).
2. **OSC 52** (`auto`, `osc52`): skipped when the text is over the limit (below).
   Inside `tmux` the sequence is checked first (below).
3. **Local tool** (`auto`, `local`), on a worker, 2 s timeout, errors logged at
   DEBUG and never shown: `pbcopy` on macOS; on Linux `wl-copy` when
   `WAYLAND_DISPLAY` is set, else `xclip -selection clipboard`, else `xsel
   --clipboard --input` when `DISPLAY` is set. Nothing is tried when there is no
   display (a headless server), so a server never starts a tool that cannot
   work. WSL and Windows are not targets (Linux and macOS builds only); `clip.exe`
   can be added later.
4. **Size limit.** The OSC 52 payload is capped at **74,000 bytes of UTF-8 text**
   (about 99,000 base64 characters), below the 100,000 character limit that
   xterm documents and several terminals copy. The real limits of the other
   terminals are in the terminal test plan (`docs/24-terminal-test-plan.md`,
   item D7). Over the limit the text still goes to Textual's clipboard and the
   local tool; no escape sequence is sent.
5. **`tmux`.** When `TMUX` is set, `tmux show-options -sv set-clipboard` and `tmux
   show-options -gv allow-passthrough` are read once per session (cached, run
   on the worker, 1 s timeout):
   - `set-clipboard on`: the plain sequence is enough (tmux relays it).
   - else `allow-passthrough on` or `all`: the sequence is also sent wrapped for
     tmux (`ESC P tmux; ESC <sequence with every ESC doubled> ESC \`).
   - else: nothing can reach the outer terminal; the state is **refused** and the
     docs name `set -g set-clipboard on`.
   `screen` (`STY`) is not wrapped in this spec: its limits on the length of
   a passthrough string need real tests. It stays in the terminal test plan.
6. **No DA1 or `XTGETTCAP` query.** Asking the terminal for its capabilities means
   reading the answer from the same input stream Textual reads, and not every
   terminal answers. Not in this spec; it can be added if the environment signals
   prove too weak.

### The state

| `clipboard` | Local tool wrote it | Result |
|---|---|---|
| `auto` | yes | accepted |
| `auto` | no or none | by the terminal guess: yes → accepted, no → refused, unknown → unknown; in `tmux` the tmux check above can make it refused |
| `osc52` | n/a | accepted (the user vouches for the terminal); refused in `tmux` that cannot relay it, or over the size limit |
| `local` | yes | accepted |
| `local` | no | refused |
| `off` | n/a | refused |

An oversize copy with a local tool that succeeded is accepted with the size note
dropped; without one it is refused with the size note.

**The terminal guess** (`utils/terminal_caps.py`, a pure function of the
environment mapping, tested without a terminal):

| Signal | Guess |
|---|---|
| `TERM_PROGRAM=Apple_Terminal` | no |
| `VTE_VERSION` set (GNOME Terminal and other VTE terminals) | no |
| `TERM=linux` (the console) | no |
| `WT_SESSION` (Windows Terminal), `KITTY_WINDOW_ID` or `TERM=xterm-kitty`, `WEZTERM_EXECUTABLE` or `TERM_PROGRAM=WezTerm`, `ALACRITTY_*` or `TERM=alacritty` | yes |
| `TERM_PROGRAM=iTerm.app` or `LC_TERMINAL=iTerm2` | unknown (the access setting is not visible) |
| `TERM_PROGRAM=vscode`, `KONSOLE_VERSION`, anything else (including a bare `TERM=xterm-256color` over ssh or SSM) | unknown |

These signals are from public sources and are checked by the terminal test round;
the table is data in the module so a correction is one line.

### The `clipboard` setting

`Settings.clipboard: str = "auto"` (field, load, and the lines `save_settings`
writes, because a hand-edited key that is not a field is lost on the next save).
`load_settings` accepts `auto`, `osc52`, `local`, `off` (either case); another
value is logged as a warning in `app.log` and used as `auto`. The comment written
into `settings.yaml` is the table of story 5 (what each value does and when to
use it), repeated in `docs/13-configuration.md` and `docs/23-key-reference.md`.
The comment for `result_format` is changed to say it applies to every table
shown as text (and the stale "Ctrl+Shift+F" in the `format_rules` comment is
fixed to `F3` on the way).

## 5. Save to a file (`F`)

- `_FilePromptScreen` moves to `ui/widgets/file_prompt.py` (a plain move, same
  class and behaviour, new optional `initial_name` argument that is put after the
  directory in the input). `workspace.py` imports it; its `isinstance` check still
  works.
- `F` opens it in the user's home directory with the proposed name
  `mydba-<view>-<yyyymmdd-hhmmss>.sql` (kind `sql`) or `.txt` (kind `info`);
  `<view>` is the label made file-safe.
- If the path exists, a `ConfirmDialog` asks before it is overwritten (No is
  focused first, as for every confirmation). Writing is UTF-8 with `\n` line
  ends; an error is shown with `notify_failure` ("Save failed ...").
- The file is written on the UI thread (small, local, as `Ctrl+S` does today).

## 6. Keys

New rows in `ui/keymap.py` (scope `copy`, not priority, shown):

| Key | Action | Label | Footer priority |
|---|---|---|---|
| `G` | `copy_text` | Copy | 1 |
| `F` | `copy_file` | Save copy | 3 (dropped first) |

- `SCREEN_SCOPES` gets `copy` in: `browser`, every `administration:*` group (through
  `_ADMIN_BASE`), `workspace`, and a new group `dialog:detail`
  (`("app", "dialog.close", "copy")`) used by the detail modals. `LiveTableView`,
  `KeyValueView`, the pane views and the detail modals build `BINDINGS` with
  `keymap.bindings(..., "copy")`.
- **Workspace.** `g` and `f` are screen bindings that apply only when the results panel
  has focus (`check_action` hides them while the editor has focus, so the footer
  does not offer a key that would type a letter). Same action, `copy_results`.
- **F2 menu.** Two new entries: `Y` "Copy results" or "Copy SQL" (the label is set
  when the menu opens, from the focus at that moment; the callback runs after the
  menu closes, so the focus is remembered in `_menu_origin`) and `F` "Save copy to
  file". Menu letters stay unique (`ActionMenu` raises on a repeat): E D L R G X
  B A M C plus Y F.
- **Modals** have no footer, so each shows a last line built from the keymap
  (`G Copy   F Save copy   Esc Close`) through one helper (`ui/widgets/copy_hint.py`).
- `docs/23-key-reference.md`: a new section "Copying" with `<!-- scope: copy -->`,
  the F2 entries in the Workspace tables, the `clipboard` setting and the terminal
  notes. `PROTECTED_KEYS` is unchanged; the keymap tests (no clashes per screen,
  letters in both cases, the document lists exactly the bound keys) cover the new
  rows.

## 7. Tables follow `result_format`

- `table_text`/`table_rich` replace `_grid_content` (Rich `Table`) in the breakdown
  modals and in `_render_grid_table`. The modal body becomes a `Static` of coloured
  text with `overflow-x: auto`, so a wide table scrolls sideways instead of
  folding. This is a visible change the user asked for (decision 6).
- Numeric alignment is the shared `numeric_columns` rule, unchanged.
- The `DataTable` grids are not touched.
- The Replication and Object Browser tables that are markup text stay as they
  are (they are already aligned text); their copy is the stripped text.

## 8. Logging

One INFO line per copy in `app.log` through a new `log_copy` helper next to
`log_export`: `Copy: view=<label class> action=copy|save chars=<n> state=<state>
via=<osc52+pbcopy> ms=<n>`. Never the text (the log never contains data or SQL).
Skipped local tools and the tmux check are DEBUG lines.

## 9. Tests

Pure (no Textual):
- `comment_lines`, `terminate` (statement ending in a `--` comment, a version
  comment, an existing `;`, an empty statement), `sql_document`, `info_document`,
  `markup_to_plain` (markup, escapes), `key_value_lines`.
- The "paste and run" check: a SQL document minus its comment lines is exactly its
  statements (tokenizer from `utils/sql_tokens`).
- `table_text` equals what `_build_table_plain` produced before (moved code, same
  output) for both formats; numeric alignment.
- `terminal_caps` for every row of the table above; `clipboard` state table for
  every `(mode, local, guess)` combination; size limit; tmux option parsing with
  a fake runner; local tool choice with fake environments (macOS, Wayland, X11,
  headless).
- Settings: the `clipboard` field round-trips through `save_settings` and
  `load_settings`; an unknown value becomes `auto` with a warning.

UI (`run_test`, no async plugin; see the project notes):
- For every view in the findings table: mount it with sample data, press `g`, and
  check `app.clipboard` equals the expected document and a notification of the
  right severity appeared. A test lists the view classes that must have
  `copy_doc` and fails when a new `LiveTableView` subclass has none.
- Loading wait: a modal with a running load copies only after it finishes; a
  second `g` cancels; a failed load gives an incomplete message.
- A focused filter `Input` types `g` and `f` (no copy).
- The Workspace: `g` with the editor focused types a letter; with the results
  focused copies; the F2 menu shows "Copy SQL" or "Copy results" by focus.
- `F`: the file prompt opens with the proposed name; overwrite asks; the file has
  the copy text.
- No statement on the UI thread (`ui_thread_queries` fixture) while copying the
  Top Queries row.
- Keymap and key reference tests (existing) pass with the new rows and section.

Manual (the final test round, `docs/24-terminal-test-plan.md`): every terminal
and set-up, section D.

## 10. Risks and open decisions for the review

1. **`off` and `local` set a private Textual attribute.** `App._clipboard` is what
   `Ctrl+V` pastes and what `copy_to_clipboard` sets; there is no public setter. A
   test in `tests/ui` fails if an upgrade renames it or `copy_to_clipboard`
   stops using it (the pattern used for `SqlTextArea`'s private names). If it
   breaks, `local` and `off` fall back to `copy_to_clipboard` (a plain sequence
   is sent) and the key reference says so.
2. **Detection is a guess.** Over ssh and SSM most signals are missing, so the
   common server case is *unknown*. That is stated openly in the message and the
   docs; `clipboard: osc52` removes the doubt for a user who knows their terminal.
3. **`tmux` options are read with a subprocess** on a worker; a missing `tmux`
   binary or a failing call is treated as "cannot tell" (unknown).
4. **Modal tables change look** (no folding, horizontal scroll). If narrow
   terminals suffer, a later change can add a `fold` mode; not in this spec.
5. **The statement history stays a Rich table on screen** (see section 2).
6. **The 74,000 byte cap** is below xterm's documented limit and is unverified for
   the other terminals; the test plan measures it.
7. **`F` as the save key** is a choice made here (free everywhere, "File"); the
   user can change the letter in the keymap before the tasks start.

## 11. Build order (becomes `tasks.md`)

1. `renderers/copy_text.py` and tests; move the table helpers to
   `renderers/table.py`, with tests proving the same output.
2. `clipboard` setting, `utils/terminal_caps.py`, `utils/clipboard_tools.py`,
   `ui/clipboard.py`, `log_copy`, and tests.
3. `ui/copying.py` (`CopyMixin`), `ui/widgets/file_prompt.py` (move), copy hint
   helper; keymap rows, scopes, key reference section (the keymap tests go green).
4. Administration SQL-focused views and modals: Process List, Transactions, locks,
   deadlock, Users, Top Queries and Full Scans.
5. Administration information views: Variables, Status, Replication, InnoDB
   Status, plain grids, breakdown modals (tables through `result_format`).
6. Object Browser tabs.
7. SQL Workspace: results, editor, F2 menu.
8. Docs: `docs/09-rendering.md` (Copy Text), `docs/13-configuration.md`,
   `docs/23-key-reference.md` (terminal notes), `docs/24-terminal-test-plan.md`,
   `README.md`, `ROADMAP.md`, `CHANGELOG.md`, `docs/21-project-status.md`, the
   decision log (new MDBA entry).
9. `make format lint typecheck test`; the user tries it in the real app.

## 12. Decisions made while building (2026-12-09)

- **The actions are `copy_view` and `save_view`, not `copy_text` and `copy_file`.**
  Textual's `Screen.action_copy_text` is `Ctrl+C`; a mixin on a modal screen with
  that name would have replaced it. A test fails if `CopyMixin` takes any name that
  `Screen` or `Widget` already has (only `_on_unmount`, which Textual's handler
  dispatch needs, is allowed).
- **Detail views show their details from the same pairs the copy uses**
  (`copy_docs.*_details` and `details_markup`). Visible side effects: values are
  escaped as markup, and "(InnoDB estimate)" and the session phrase next to a
  connection id are no longer dimmed.
- **Grids with SQL read what the modal reads** (`_CopyRead` in `administration.py`):
  the statement history, the grants or the digest sample are fetched on a worker
  (`use="ui"`) when `G` is pressed on a row, and the copy waits for them.
- **`T` is unchanged**: `_build_workspace_snippet` and `_build_transaction_snippet`
  keep their output (no `;`, no history).
- **A plain grid row** copies `Column: value` lines; Performance grids use the full
  values (the grid cell is cut at 60 characters).
- **Replication and InnoDB Status** copy the banner and the body; the refresh status
  line and the drawings (lag graph, history chart) are left out.
- **Workspace.** The F2 entries read "Copy results" / "Copy SQL" and "Save results
  to a file" / "Save SQL to a file". `G` and `F` are hidden (and do nothing) while
  the editor has focus. The results copy reads the shown blocks back, so it is what
  is on screen (the display row limit applies).
- **`ClipboardEnv.tool_writer` defaults to `None`** and is resolved when used, so
  `tests/conftest.py` can replace `ui.clipboard.write_tool` for every test: no test
  can write to the developer's real clipboard.
- **Not done (by design):** terminal capability queries, GNU `screen` wrapping, the
  statement history as a text table (it stays a Rich table on screen).

## 13. Changes after the first real-app test (2026-12-09)

- **Breakdown tables are `DataTable`s again**, filled by one shared routine
  (`ui/widgets/grid_table.fill_grid`): right-aligned numbers, the `ms` / `ps` number
  colours, a cursor, scrolling with the keyboard (`Tab` moves into the table). The
  `result_format` setting applies to the *copied and saved* text only, not to how a
  table is drawn. (Section 7 of this design is superseded; `table_rich` stays for the
  SQL Workspace results.)
- **One focus frame everywhere: the editor's** (`border: tall $border`, which follows the
  theme: blue in textual-dark). The results panel has the same frame (`$border-blurred`
  when not focused), the Replication and InnoDB panes and the filter boxes use `$border`
  instead of `$accent`. Both Workspace panels have a border title.
- **Workspace focus.** The editor has focus every time the Workspace is shown (the
  results when they are full screen); after a menu or file dialog closes, focus returns
  to the part that had it; `F4` works from the real focus (it used a flag that went
  stale after a return, which is why the first `F4` seemed to do nothing).
- **Workspace keys.** In the editor, where letters type: `Ctrl+G` copies the SQL (the
  selection, or all of it). `Ctrl+S` saves the SQL from any part. On the results, where the
  plain keys are free: `G` copies them and `F` saves them to a file; `Ctrl+G` does nothing
  there. The footer shows `^G Copy` with the editor focused and `G Copy`, `F Save results`
  with the results focused. There is no `Ctrl+F`: it stays free for a future search. The
  full-screen hints and the messages name what a key saves.
- **Results blocks.** The statement is highlighted like everywhere else, and a copy keeps
  the blank lines of the screen (one inside a result, two between results).
