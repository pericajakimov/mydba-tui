# Keymap Review Design

Status: **Done 2026-12-08** (built, tested and confirmed by the user in the real app).

## Overview

Five parts, built in this order:

1. `ui/keymap.py`: one table of every key the app binds or documents. Screens
   build their `BINDINGS` from it.
2. `ui/navigation.py`: module hop keys (`B A M W C`, `S` reserved).
3. `ui/widgets/action_menu.py`: the modal menu used by `F2` and `F6`,
   `ui/widgets/help_modal.py`: the empty `F1` help, and
   `ui/widgets/key_footer.py`: a footer of up to two lines that replaces
   Textual's one-line `Footer` on every screen.
4. SQL Workspace: new key row, full-screen editor and results, editing fixes.
5. The other screens: letters moved or made case-insensitive, `F4` and `F1`.

Plus `docs/23-key-reference.md` and a test that keeps the document, the table
and the real bindings in line.

## Findings that shape the design

Checked in the code on 2026-12-08 (Textual 8.2.8):

- Footer: Textual's footer lists one entry per key, on one line (`height: 1`,
  horizontal layout, entries do not wrap; the rest scrolls sideways with the
  mouse). `Binding("k,K", ...)` makes two bindings, and both would show. So the
  upper case twin must be hidden (`show=False`); only the displayed key is
  shown (`key_display="K"`). The Workspace needs about 14 entries (about 95
  columns for the function keys alone), so one line cannot work at 80 columns;
  see "The two-line footer" in section 7.
- Screens are stacked: the Object Browser (`MainWorkspaceScreen`, an instance
  pushed at connect) is the base; each module is pushed on top by name from
  `App.SCREENS`. Named screens stay installed when popped, so their state
  (editor text, results, running statement) survives, as `Esc` already shows.
  `T` ("To Workspace", old `W`) pushes the Workspace over Administration, so
  the stack can be `[browser, admin, workspace]`.
- `Esc` on Administration, Monitoring and the Workspace is `pop_screen()`.
- App-level `Ctrl+N` is a priority binding with `check_action` hiding it from
  the footer when there is nothing to dismiss: the same shape works for `F1`.
- Workspace `Format` and file load do `editor.clear()` then `editor.insert()`
  (two undo steps); `load_query` sets `editor.text`, which resets the undo
  history. `TextArea.replace()` over the whole document is one history edit.
- A statement that finishes while the user is on the Workspace shows no message
  (`_finish_run` returns early when `app.screen is self`).
- `SqlTextArea` inherits Textual's `F6` (select line) and `F7` (select all).
  The Workspace priority bindings shadow them in the Workspace; elsewhere (the
  read-only DDL areas) they work but are undocumented.
- `LiveTableView` binds `R` with `priority=True`; the filter `Input` is a child
  of that view. **Checked 2026-12-08** with a scratch Textual 8.2.8 app of the
  same shape (a container with a priority `r` binding holding an `Input`):
  typing `r`, `l` and `R` went into the `Input` and no binding fired.
  Textual's `Screen` asks the focused widget (`check_consume_key`, true for a
  printable key in an `Input` or `TextArea`) before it runs a priority binding.
  So typing in the filter, the forms, the file prompt and the editor is safe,
  and no `check_action` guard is needed. A regression test on the real screens
  still goes in (section 9). Not checked: the real `ProcessListView` in a live
  app, only the same structure in isolation.

## 1. `ui/keymap.py`

One module, no imports from `mydba_tui.logging` or `mydba_tui.config` (import
cycle rules in the project memory). Plain data plus two functions.

```python
@dataclass(frozen=True)
class KeyDef:
    scope: str          # "app", "workspace", "editor", "admin", "admin.table", ...
    key: str            # Textual key name: "f5", "ctrl+s", "k", "slash"
    action: str         # action name, "" for keys only documented
    label: str          # footer label, "Run"
    display: str        # footer key text, "F5", "K", "/"
    description: str    # one line for the key reference
    show: bool = True   # in the footer
    footer_priority: int = 1  # 0 = never dropped from a full footer, higher = dropped first
    priority: bool = False
    source: str = "app" # "app" (we bind it) or "textual" (documented only)
```

- `KEYMAP: tuple[KeyDef, ...]` holds every row. A `textual` row has no action
  and is never bound; it exists so the reference and the shadow test know it.
- `bindings(*scopes) -> list[Binding]` builds `Binding` objects for `app` rows.
  A single letter key becomes two bindings: the shown one (lower case, with
  `key_display` upper case) and the upper case twin with `show=False`.
  Non-letter keys (`/`, `f5`, `ctrl+s`, `shift+up`) become one binding.
- `SCREEN_SCOPES: dict[str, tuple[str, ...]]` names which scopes are active
  together (for example `"administration.processlist" -> ("app", "module",
  "admin", "admin.table", "admin.live", "admin.processlist")`). The tests use it
  to find clashes.
- `PROTECTED_KEYS`: the standard keys no app row may take (principle 1).

Screens declare `BINDINGS = bindings("workspace")` and so on. Action methods
stay where they are (`action_execute`, ...), so nothing else moves.

## 2. The key table

### SQL Workspace (`scope "workspace"`, all priority)

| Key | Action | Label |
|---|---|---|
| `F2` | `more_actions` | Menu |
| `F3` | `format_sql` | Format |
| `F4` | `switch_focus` | Focus |
| `F5` | `execute` | Run |
| `F6` | `explain_menu` | Explain |
| `F7` | `view_editor` | Editor |
| `F8` | `view_results` | Results |
| `F9` | `cancel_statement` | Cancel |
| `F10` | `quit` | Exit |
| `Ctrl+S` | `save_file` | Save |
| `Ctrl+O` | `load_file` | Open |
| `Esc` | `go_back` | Back (not priority; closes the autocomplete popup first, as today) |

`F1` (help) is on the app, see 5. Removed with no alias: `Shift+F7`, `F8`
(analyze), `Ctrl+L`, `Ctrl+R`, `Ctrl+E`, `Ctrl+Shift+E`, `Ctrl+Shift+S`,
`Ctrl+Shift+F`, `Ctrl+Shift+X`, and `F6` / `F7` for their old meanings.

### The editor (`scope "editor"`)

| Key | Action | Note |
|---|---|---|
| `Ctrl+A` | `select_all` | Replaces Textual's line start. `Home` is line start, `Ctrl+E` and `End` line end (Textual's) |
| `F6`, `F7` | none | Textual's select line / select all are switched off in `SqlTextArea` (the action `unbound` does nothing), so no hidden key lives on the editor |

All other editor keys are Textual's and are `textual` rows (undo, redo, cut,
copy, paste, word and line keys, selection keys).

### Module keys (`scope "module"`, on Browser, Administration, Monitoring)

`B A M W C` as in requirement 6a, actions `goto_browser`, `goto_administration`,
`goto_monitoring`, `goto_workspace`, `goto_connections`. `S` is a row with
`action=""` and `show=False` marked reserved, so nothing else can take it.
Each screen leaves out the row of its own module (the key then does nothing and
is not shown).

### Other keys that change

| Where | Key | Change |
|---|---|---|
| Object Browser | `F6` -> `F4` | switch panel; `R`, `X` unchanged, `B` not bound (it is the Browser) |
| Process List | `S` -> `H` (hide sleeping), `K` kill connection, `Q` kill query, `W` -> `T` | |
| Transactions | `K` kill connection (was `k`), `W` -> `T` | |
| InnoDB Locks, Metadata Locks | `K` kill blocker | |
| InnoDB Status | `W` -> `T`, `D` deadlock, `L`, `I`, `R` | pane title loses the key list |
| Replication (Admin) | `L`, `I`, `R` | pane title loses the key list |
| Groups | `U` / `N` -> `Shift+Up` / `Shift+Down` | `A E D` and `Esc` unchanged |
| Profiles | `A E D C G`, `Esc`, `F10` | letters become case-insensitive only |
| Home | `C`, `F10` | case-insensitive only |

All other letters (`R X L I / D A E ...`) are unchanged but case-insensitive.

## 3. Module hop: `ui/navigation.py`

```python
MODULES = {"browser": None, "administration": "administration",
           "monitoring": "monitoring", "workspace": "workspace",
           "connections": "profiles"}

def go_to_module(app, module: str) -> None: ...
class ModuleKeys:   # mixin: only action_* methods, no event handlers
    def action_goto_browser(self): go_to_module(self.app, "browser") ...
```

`go_to_module` looks at `app.screen_stack` and finds the Object Browser
instance (the last `MainWorkspaceScreen` in the stack):

1. Target is the Browser: pop until the Browser is on top.
2. Target is already in the stack above the Browser: pop until it is on top.
3. Target is the top screen: do nothing.
4. Otherwise: pop until the Browser is on top, then push the target by name.
   With the usual stack `[browser, admin]` this is one `switch_screen`.

So a hop never stacks modules, and `Esc` always lands on the Browser, except
after `T`, where `Esc` from the Workspace still returns to the screen that sent
the SQL (stack `[browser, admin, workspace]`, case 2 handles a later hop).

- The mixin has only action methods, so it does not hit the handler dispatch
  rule in the project memory (no `on_*` or `_on_*` in the mixin).
- The calls go through `App.pop_screen` / `push_screen` / `switch_screen`, so
  `app.log` navigation timing keeps working.
- Leaving the Workspace while a statement runs uses the existing
  `on_screen_suspend` notice; no change.
- Only module screens bind these keys; modal dialogs and forms do not, so a
  letter never hops while a dialog or a form is open.
- Connections (`profiles`) is pushed above the Browser like a module; its own
  letters (`A E D C G`) are not module keys, so `C` there stays Copy.

The Workspace has no letter keys: its `F2` menu has a "Go to" group that calls
the same `go_to_module`.

## 4. Menus: `ui/widgets/action_menu.py`

`ActionMenu(ModalScreen[str | None])`:

- Built from `Sequence[MenuItem(id, letter, label)]` and optional group
  headers (a non-selectable line).
- Shows an `OptionList`; every line is `[b]E[/b]  Export last result`.
  `Up` / `Down` move, `Enter` selects, `Esc` closes with `None`.
- `on_key`: a letter (either case) that matches an item dismisses with its id.
- The caller does `app.push_screen(ActionMenu(...), callback)`; the callback
  runs the action. Attribute names avoid Textual's reserved ones (`_items`,
  `_by_letter`; checked against `message_pump.py`, `widget.py`, `screen.py`).
- Both menus are priority bindings of the Workspace, so they open from the
  editor and from the results.

### `F2` more actions

| Letter | Item | Action |
|---|---|---|
| `E` | Export last result | `export_results` |
| `D` | Direct export (stream to file) | `direct_export` |
| `L` | Clear results | `clear_results` |
| `R` | Row limit: N (cycle) | `cycle_row_limit` (the label shows the current value) |
| `G` | Save session log | `save_log` |
| `X` | Reconnect | `reconnect` |
| | *Go to* | |
| `B` | Object Browser | `go_to_module("browser")` |
| `A` | Administration | |
| `M` | Monitoring | |
| `C` | Connections | |

The action letters avoid `A B C M S W` (module letters). `S` and `W` do not
appear: Settings does not exist yet; the Workspace is where the user is. When
Settings exists, its row is added with `S` and nothing else changes.

### `F6` explain

`T` Tree, `J` JSON, `A` Analyze; `Enter` takes the highlighted one (Tree is
first). The existing `action_explain`, `action_explain_json` and
`action_explain_analyze` keep their bodies; they act on the selection or the
whole editor as before.

## 5. `F1` help (empty for now)

- An app-level priority binding `F1` -> `app.show_help`, like `Ctrl+N`.
- `show_help` pushes `HelpModal(screen_name, focus_path)` unless a `HelpModal`
  is already on top (then it closes it).
- `HelpModal` shows a title (screen name and focused part, for example "SQL
  Workspace, results") and one line "Help for this screen is not written yet."
  `Esc` closes. It is a `ModalScreen[None]`.
- `contextual-help` fills the content from a registry keyed by screen name and
  focus path, and lists the keys from `keymap.py`. Nothing in this spec has to
  change for that.
- `F1` shows in every footer as "F1 Help". The two-line footer (section 7) sorts
  function keys by number, so `F1` is always first on the first line even
  though Textual lists app-level bindings last. `F1`, `F10` and `Esc` have
  `footer_priority` 0.

## 6. SQL Workspace behaviour

### Full-screen views

Attribute `_view_mode: "split" | "editor" | "results"` (a specific name,
checked not to clash with Textual).

- `#workspace-layout` gets a class `view-editor` or `view-results`. CSS:
  `#workspace-layout.view-editor #results-panel { display: none }` and
  `#workspace-layout.view-results #sql-editor { display: none }`. Widgets stay
  mounted, so the editor text, the undo history and the results are untouched.
- `F7`: mode `editor` -> `split`, otherwise -> `editor`. `F8` likewise for
  `results`. Focus goes to the editor after `F7`, to `#results-panel` after
  `F8`. A hidden autocomplete popup is dismissed.
- `F4`: in the split it switches focus (`_focus_on_editor` as today). In a full
  screen mode it restores the split and focuses the other panel.
- A one-line `Static#view-hint` above the layout appears only outside the
  split: "Editor full screen. F7 restores, F8 results." and the mirror text.
- `_finish_run`: when the screen is the Workspace and the results panel is
  hidden, show the same sticky message used when you have left ("Statement
  finished after 3 s. Results are ready: press F8. (Press Ctrl+N to dismiss.)").
  The layout never changes by itself.
- `F5` while the editor is hidden still runs the editor text; the results show
  at once. Documented in the reference.

### Editing

- `SqlTextArea.BINDINGS`: `ctrl+a` -> `select_all`; `f6` and `f7` -> `unbound`.
- `Format` replaces the whole document with `editor.replace(text, (0, 0),
  editor.document.end)` (one history edit) instead of `clear()` plus
  `insert()`. The selection case already uses `replace`.
- `_do_load` (file) does the same. `_apply_loaded_query` replaces the whole
  document when the editor is empty and inserts at the end otherwise, with
  `replace()` / `insert()`, so the undo history is kept and it is one step.
- Autocomplete accept already uses `replace()`; no change.
- Cut, copy, paste, undo and redo are Textual's and unchanged.

## 7. Other screens

- Object Browser (`main_workspace.py`): `F6` becomes `F4` (the action name
  `switch_focus` stays), module keys `A M W C` (not `B`), `R X` unchanged and
  case-insensitive; `B` row is absent.
- Administration (`administration.py`): screen bindings from `"admin"` +
  `"module"` (`B M W C`, not `A`); table bindings from `admin.table`
  (`R`, `/`), `admin.live` (`L`, `I`); the kill and workspace letters change as
  in section 2. Confirmation texts say "connection" or "query" as before.
- Monitoring: `"monitoring"` + `"module"` (`B A W C`, not `M`), `R L I X`.
- Profiles, Groups, Home, dialogs and forms: case-insensitive letters, `F1`
  through the app, `Esc` and `F10` as today; Groups gets `Shift+Up` /
  `Shift+Down`.
- Pane border titles (`ReplicationView`, `InnoDbStatusView`) lose the "R
  refresh, L live" list and say only "focused".
- Every screen that yields `Footer()` yields `KeyFooter()` instead (see below).
- The key hint text in the Workspace start message ("Press F5 to execute SQL.
  F7 for EXPLAIN. F8 for EXPLAIN ANALYZE.") becomes "F5 runs SQL, F6 explains,
  F1 help".

### The two-line footer: `ui/widgets/key_footer.py`

`KeyFooter(Widget)` replaces `Footer` everywhere. It reads the same public data
as Textual's footer (`screen.active_bindings`, refreshed on
`screen.bindings_updated_signal`), so enabled and disabled keys, `check_action`
and the hidden upper case twins behave the same.

- Entries are one per action: the key text (`display`) and the label.
- **Order:** function keys first, by number (`F1`, `F2`, ... `F10`), then the
  other keys in the order of the key table (`Ctrl+S`, `Ctrl+O`, letters, `Esc`).
- **Layout:** entries are packed in that order into at most two lines of the
  widget's width, two spaces between entries. Line 1 normally holds the
  function keys and line 2 the rest, but it is plain packing, so any width
  works. The widget height is the number of lines used (1 or 2), so a screen
  with few keys keeps a one-line footer.
- **When two lines are not enough** (a very narrow terminal): entries are
  dropped by `footer_priority`, highest number first, last entry first. `F1`,
  `F10` and `Esc` (priority 0) are never dropped. Dropped keys are still in
  `F1` help and the key reference.
- **Size at the Workspace:** about 14 entries, roughly 125 columns in total, so
  they fit in two lines at 80 columns with nothing dropped.
- Colours come from the theme variables Textual's footer uses
  (`$footer-foreground`, `$footer-background`, `$footer-key-foreground`,
  `$footer-description-foreground`), so every theme keeps working.
- Clicking a footer entry no longer runs its action. The app is keyboard first
  and mouse use is optional; `Ctrl+N` and the rest stay keys.
- **`Ctrl+P` (Textual's command palette) is shown**, as Textual's footer does:
  the entry is read from `active_bindings[app.COMMAND_PALETTE_BINDING]` and put
  last on the last line, labelled "Palette", `footer_priority` 2. The palette
  is a Textual feature we keep and document (Textual's own commands, such as
  changing the theme, searching keys, taking a screenshot); the app adds no
  commands to it until `search-and-command-palette`. If the app ever sets
  `ENABLE_COMMAND_PALETTE = False`, the entry goes away by itself.

## 8. `docs/23-key-reference.md`

Hand-written explanations, one section per area, each key a row of a table:

1. How to read it (principles, the terminal notes: F-keys and `fn` on a Mac,
   `F1` / `F10` used by some Linux terminals, system clipboard versus the
   app's clipboard, why `Ctrl+Shift+` keys and `Ctrl+Tab` are not used).
2. Keys on every screen (`F1`, `F10`, `Esc`, `Tab`, `Ctrl+N`, `Ctrl+Q`,
   `Ctrl+P` command palette with what it offers today, `Ctrl+C`).
3. Moving around: arrows, `PgUp`/`PgDn`, `Home`/`End`, tabs, trees, grids.
4. Module keys.
5. SQL Workspace, the editor, the two menus, the layouts.
6. Object Browser, Administration (by tab), Monitoring, Connections, Groups,
   dialogs and forms.

Each row has: key, what it does, `Ours` or `Textual`. The scope heading of a
section matches a `SCREEN_SCOPES` name in a comment (`<!-- scope: workspace
-->`) so the test can read it.

## 9. Tests

- `tests/ui/test_keymap.py` (pure data, fast):
  - no two rows on the same `SCREEN_SCOPES` entry share a key;
  - no `app` row uses a key in `PROTECTED_KEYS`;
  - every single-letter row works in both cases (the bindings built have the
    upper case twin hidden);
  - `bindings()` never emits `ctrl+shift+`, `shift+f`, `alt+` or `ctrl+tab`
    for an `app` row;
  - every `app` row's action exists on the screen class that uses its scope.
- `tests/ui/test_key_reference.py`: every `app` and `textual` row appears in
  `docs/23-key-reference.md` in its scope section, and every key row in the
  document exists in the table.
- `tests/ui/test_textual_keys.py`: the `textual` rows still match Textual's
  `BINDINGS` for `TextArea`, `Input`, `DataTable`, `Tree`, `Tabs`, `ListView`
  (fails on an upgrade that changes a key, like the pinned-private-name test of
  `SqlTextArea`).
- Real bindings against the table: for each screen class, the keys in its
  `BINDINGS` equal the `app` rows of its scopes.
- Workspace (`run_test`): `F7`/`F8`/`F4` state machine (focus, hidden panels,
  restore, hint line, results kept); finishing a run while the results are
  hidden shows the sticky message; `F2` and `F6` menus (letter, `Enter`, `Esc`,
  case, both menus open from the editor); the old keys do nothing; `Ctrl+A`
  selects all and `Ctrl+Z` after Format restores the text in one step; load
  from Administration keeps the undo history.
- Navigation: hop from each module to each other, `Esc` lands on the Browser;
  hop with the stack `[browser, admin, workspace]`; the module key of the
  current screen does nothing; a letter does not hop while an input or a dialog
  has focus; running statement survives a hop.
- Kill keys: `K` and `Q` (both cases) on the right tabs open the confirm
  dialog with the right text; the old `S` and `W` meanings are gone.
- `F1`: opens the modal on every screen, again closes, `Esc` closes.
- Typing in text inputs: on Administration and Monitoring filters, the profile
  form, the file prompt and the editor, typing `r k q l i h t w a m b c s x` in
  both cases enters the text and runs no action (guards the priority `R`).
- `KeyFooter` (`run_test` at 60, 80 and 120 columns): at 80 and 120 every
  Workspace entry shows and the footer is at most two lines; function keys are
  in numeric order with `F1` first; a screen with few keys has a one-line
  footer; at 60 columns lower priority entries are dropped first and `F1`,
  `F10` and `Esc` stay; a disabled key and a hidden upper case twin do not show.

## 10. Docs to update in the same commit

`docs/04-navigation.md` (keys and reconnect table), `docs/08-sql-workspace.md`
(keybindings, layouts, menus, editing), `docs/03-ui-principles.md` (F-key
list), `docs/07-administration.md` (kill keys), `docs/05-connection-manager.md`
and `docs/10-monitoring.md` if they list keys, `docs/17-decision-log.md` (new
decision MDBA-0033: the keymap principles), `docs/21-project-status.md`,
`README.md` (key table), `ROADMAP.md`, `CHANGELOG.md`, the new
`docs/23-key-reference.md`, and a pointer line in `docs/16-coding-standards.md`:
new keys are added in `ui/keymap.py` and the reference, never directly.

## Risks and open points

1. **`R` priority and filter inputs.** Checked, not a problem (see Findings):
   a focused `Input` or `TextArea` consumes printable keys before a priority
   binding runs. What is still open is only the real screen in a live app. The
   test in section 9 covers the real screens in `run_test`, and the live check
   is one step in the user's test: open Administration, press `/`, type
   `rkql`, and see the text in the box and no refresh.
2. **Letters and `Input`.** Same rule for every letter binding (priority or
   not): a focused text widget gets the key first. The module keys are never
   priority. If the live check ever shows a hijack, the fallback is a
   `check_action` that returns False while an `Input` has focus.
3. **Footer width.** Solved by the two-line `KeyFooter` instead of hiding keys:
   the Workspace's 14 entries fit at 80 columns. The remaining risks are a new
   component to maintain (it duplicates Textual's footer logic for building
   entries) and the loss of mouse clicks on entries. If Textual changes
   `active_bindings` or the signal in an upgrade, `test_textual_keys.py` and the
   footer tests fail first.
4. **F-keys.** `F10` is used by some terminals for their menu; `F1` by some.
   The F-key row needs `fn` on a Mac laptop. Both are in the reference. Nothing
   in the code can fix it.
5. **Hop stack operations.** Several `pop_screen` calls in one handler are
   expected to update the stack at once; the navigation tests prove it. If not,
   the fallback is one `switch_screen` per hop plus a deferred second step.
6. **`Ctrl+C` copy on the results panel.** Results are `Static` blocks; the
   screen-level `Ctrl+C` copies selected text (Textual feature). Unchanged and
   documented. Whole-result copy is `sql-copy`.
7. **Existing users' muscle memory.** Many keys change. There is no alias
   period (decided in requirements). The `CHANGELOG.md` entry lists old and new
   keys side by side.
