# Keymap Review Requirements

Status: **Done 2026-12-08** (built, tested and confirmed by the user in the real app).

## Goal

One coherent keymap for the whole app that feels natural to anyone who has used
an editor, a terminal or a database tool, works in any terminal, and is
documented in one reference. Includes the SQL editor's standard editing keys and
the full-screen editor and results views.

## Findings (checked in the code on 2026-12-08, Textual 8.2.8)

- Keys came in one at a time as features were added. `F7` for EXPLAIN was
  chosen at random; nothing depends on it.
- **Textual keys** (stay as they are): `Tab` / `Shift+Tab` focus, `Ctrl+C` copy
  (also on any screen with selected text), `Ctrl+Q` quit (hidden), `Ctrl+P`
  command palette (on by default, not used by us), arrows, `PgUp` / `PgDn`,
  `Home` / `End`, `Enter`, `Space` (tree toggle), `Left` / `Right` (tabs).
  `DataTable`: also `Ctrl+Home` / `Ctrl+End`. `Input`: readline-like keys
  (`Ctrl+A` start, `Ctrl+E` end, `Ctrl+K`, `Ctrl+U`, `Ctrl+W`, `Ctrl+Shift+A`
  select all).
- **SQL editor** (`TextArea`): `Ctrl+Z` undo, `Ctrl+Y` redo, `Ctrl+X` cut,
  `Ctrl+C` copy, `Ctrl+V` paste, `Ctrl+A` line start, `Ctrl+E` line end,
  `Ctrl+W`, `Ctrl+U`, `Ctrl+K`, `Ctrl+Shift+K`, `Ctrl+D`, word and selection
  keys, and `F6` select line and `F7` select all (shadowed today by the
  workspace keys, so select all cannot be reached).
- **`Tab` in the editor** already indents: the editor is built with
  `TextArea.code_editor`, which uses `tab_behavior="indent"` (spaces up to the
  next tab stop). While the autocomplete popup is open, `Tab` accepts the
  suggestion. Textual has no dedent key; `Shift+Tab` leaves the editor (focus
  previous). (Corrected 2026-12-08; the first draft said `Tab` moved focus.)
- **Cut and copy in `TextArea`:** with no selection, `Ctrl+X` cuts the whole
  current line and `Ctrl+C` does nothing. Paste (`Ctrl+V`) reads Textual's own
  clipboard, not the system one; the terminal's own paste (`Cmd+V`,
  `Ctrl+Shift+V`) inserts text through the terminal and always works.
- **Undo today:** typing, paste, cut and autocomplete accept are undoable.
  Format and file load use `clear()` plus `insert()` (two undo steps), and a
  query sent from Administration sets `editor.text`, which wipes the undo
  history.
- **Workspace keys today:** `F5` execute, `F6` switch focus, `F7` explain,
  `Shift+F7` explain JSON, `F8` explain analyze, `F9` cancel, `F10` exit,
  `Ctrl+S` save, `Ctrl+O` open, `Ctrl+L` clear, `Ctrl+R` row limit, `Ctrl+E`
  export (hides the editor's line end), `Ctrl+Shift+E` direct export,
  `Ctrl+Shift+S` save log, `Ctrl+Shift+F` format, `Ctrl+Shift+X` reconnect,
  `Esc` back. All with `priority=True`.
- **Other screens:** plain letters (`C W A M R X L I S K /`, and `A E D C G U N`
  on profiles and groups), `Esc` back, `F10` exit, `F6` switch panel in the
  Object Browser. `Ctrl+N` (app-wide, priority) dismisses messages. Reconnect is
  `X` everywhere except the Workspace (`Ctrl+Shift+X`).
- `Ctrl+Tab` and `Ctrl+F6` are not usable: terminals do not deliver them to the
  app and Textual has no key code for `Ctrl+Tab`. `Ctrl+Shift+` keys and
  `Shift+F` keys are delivered differently by different terminals.
- `docs/04-navigation.md` promises an "F1 Help" in the footer; it does not
  exist. No document lists every key.

## Principles (agreed 2026-12-08)

1. **Usual keys beat custom keys.** A key with a standard meaning in editors or
   terminals (`Ctrl+Z`, `Ctrl+Y`, `Ctrl+X`, `Ctrl+C`, `Ctrl+V`, `Ctrl+A`,
   `Tab`, `Shift+Tab`, `Enter`, `Esc`, arrows, `Home`, `End`, `PgUp`, `PgDn`) is
   never taken by the app. Custom keys go only on keys with no standard meaning.
2. **Works in any terminal.** No `Ctrl+Shift+`, `Alt+`, `Shift+F` or `Ctrl+F`
   keys and no `Ctrl+Tab`. No list of supported terminals.
3. **Workspace actions use plain function keys.** `Ctrl+S` and `Ctrl+O` stay as
   the only `Ctrl+` keys, because they are universal and the editor does not use
   them. `F11` and `F12` are left free (some systems keep them).
4. **Rare actions go into a menu**, not onto keys.
5. **Same action, same key on every screen** (back, exit, help, refresh,
   reconnect, switch focus).
6. **Plain letters only on grid, tree and list screens**, never where text is
   typed (the editor, filter inputs, forms).
7. **Letter keys are case-insensitive.** `k` and `K` do the same thing, so Caps
   Lock never changes what a key does. Where two actions used to differ only by
   case, they get different letters.
8. **One source, one reference.** Keys are defined in one module, the footer and
   help are built from it, and one document lists every key.

## User Stories and Acceptance Criteria

### 1. SQL Workspace function keys
As a DBA, I want a short, logical row of function keys in the SQL Workspace.

| Key | Action |
|---|---|
| `F1` | Help: all keys for this screen |
| `F2` | More actions menu |
| `F3` | Format SQL |
| `F4` | Switch focus, editor and results |
| `F5` | Execute |
| `F6` | Explain menu |
| `F7` | Full-screen editor (toggle) |
| `F8` | Full-screen results (toggle) |
| `F9` | Cancel the running statement |
| `F10` | Exit |
| `Ctrl+S` / `Ctrl+O` | Save / open SQL file |
| `Esc` | Back to the previous screen |

- `F3`, `F5` and `F6` SHALL act on the selected text, or on the whole editor
  when nothing is selected.
- These keys SHALL work whichever panel has focus (priority bindings).
- The old keys (`F6` focus, `F7` explain, `Shift+F7`, `F8` analyze, `Ctrl+L`,
  `Ctrl+R`, `Ctrl+E`, `Ctrl+Shift+E`, `Ctrl+Shift+S`, `Ctrl+Shift+F`,
  `Ctrl+Shift+X`) SHALL be removed, with no alias.

### 2. The `F2` more-actions menu
- `F2` SHALL open a modal menu with one letter per item, shown next to the item:
  Export last result, Direct export (stream to file), Clear results, Cycle row
  limit, Save session log, Reconnect.
- A letter SHALL run the action and close the menu; `Up` / `Down` and `Enter`
  SHALL also work; `Esc` closes without an action.
- Actions SHALL behave exactly as before (including the refusal to reconnect
  while a statement runs).

### 3. The `F6` explain menu
- `F6` SHALL open a menu: Tree (`T`), JSON (`J`), Analyze (`A`). `Enter` takes
  the highlighted item (Tree first); `Esc` closes.
- The menu SHALL start the same explain as the old keys did.

### 4. Full-screen editor and results
- `F7` SHALL hide the results panel so the editor fills the workspace; pressing
  it again SHALL restore the split. `F8` SHALL do the same for the results with
  the editor hidden.
- From one full-screen layout, the other key SHALL go straight to the other
  layout.
- `F4` in a full-screen layout SHALL restore the split and move focus to the
  other panel. In the split it switches focus.
- The focus after `F7` SHALL be the editor; after `F8` the results panel.
- WHEN a statement finishes while the results are hidden THEN the finished
  message SHALL appear (it stays until `Ctrl+N`), and the layout SHALL NOT
  change.
- Editor contents, results and the session log SHALL be unchanged by layout
  changes.
- The current layout SHALL be visible (status bar or panel title).

### 5. Editing keys in the SQL editor
- The editor SHALL support, by keyboard: undo `Ctrl+Z`, redo `Ctrl+Y`, cut
  `Ctrl+X`, copy `Ctrl+C`, paste `Ctrl+V`, select all `Ctrl+A`, and the usual
  cursor and selection keys. `Home` / `End` are line start / end.
- `Ctrl+A` SHALL be select all (it was line start). `Ctrl+E` SHALL no longer be
  taken by the workspace; the editor's own binding is not required to stay
  `Ctrl+E`, only `End` is documented for line end.
- `Tab` in the editor SHALL keep inserting indentation and accepting an
  autocomplete suggestion while the popup is open (no change). `Shift+Tab`
  keeps Textual's meaning (focus previous).
- Cut and copy SHALL keep Textual's behaviour: `Ctrl+X` with no selection cuts
  the current line, `Ctrl+C` with no selection does nothing.
- Paste SHALL replace the selection and be one undo step (already so).
- Undo and redo SHALL cover typing, paste, cut, delete, format, autocomplete
  accept and file load; format, file load and a query sent from another screen
  SHALL each be one undo step and SHALL NOT erase the undo history.

### 6. Other screens reviewed and aligned
- Object Browser, Administration, Monitoring, Connection Profiles, Groups,
  dialogs and the forms SHALL be reviewed against the principles; gaps filled,
  no rework of keys that already follow them.
- `F10` exit and `Esc` back SHALL work on every screen; refresh, filter and
  reconnect SHALL have one key each across screens (`R`, `/`, `X`; in the
  Workspace reconnect is in the `F2` menu). `R` SHALL have the same binding
  type (priority or not) on the Object Browser, Administration and Monitoring.
- `Tab` / `Shift+Tab` SHALL move focus on every screen except in the editor.
  `F4` SHALL switch focus on every screen that has two panels (so the Object
  Browser's `F6` becomes `F4`).
- **Tab switching is unchanged** (decided 2026-12-08): Administration,
  Monitoring and Object Browser tabs, and Performance sub-tabs, keep Textual's
  behaviour (`Tab` to the tab bar, then `Left` / `Right`). No new tab keys.
- **Kill keys** (decided 2026-12-08, case-insensitive): `K` kills the
  connection on every tab that has a kill action (Process List, Transactions,
  InnoDB Locks including the blocker, Metadata Locks); `Q` kills the query
  (Process List only). Today `k` and `K` differ by case and mean different
  things on different tabs. The footer, confirmations and docs SHALL say which
  one is which.
- All letter keys on all screens SHALL be case-insensitive (principle 7). This
  covers `R X L I H T W A M B C S E D G / K Q` and any other letter binding.
- **Groups screen move keys** (decided 2026-12-08): `U` / `N` are replaced by
  `Shift+Up` / `Shift+Down` (`Ctrl+Up` / `Ctrl+Down` are taken by macOS for
  Mission Control and Spaces, so terminals never receive them).
- No plain-letter key SHALL fire while a text input or the editor has focus.
- Key hints in pane borders (for example "focused: R refresh, L live, D
  deadlock" in the Replication and InnoDB Status panes) SHALL be removed or
  built from the keymap, so they cannot go stale.

### 6a. Module keys: the same letter takes you to the same module
As a DBA, I want to jump from any module straight to another one, with the
same key everywhere, without going back through the Object Browser.

| Key | Goes to |
|---|---|
| `B` | Object Browser |
| `A` | Administration |
| `M` | Monitoring |
| `W` | SQL Workspace |
| `C` | Connections (profiles) |
| `S` | Settings (reserved; bound when the Settings module exists, not shown before) |

- These keys SHALL work on the Object Browser, Administration and Monitoring
  (and Settings when it exists). The key of the module you are in does nothing.
- The hop SHALL replace the current module screen instead of stacking on it, so
  `Esc` from any module still goes to the Object Browser in one step.
- Hopping SHALL keep the state of the module you leave as it is today when you
  press `Esc` (no extra reload, no lost data). The SQL Workspace keeps its
  editor, results and running statement, as in `docs/08-sql-workspace.md`.
- The SQL Workspace cannot use letters (the editor types them). Its `F2` menu
  SHALL have a "Go to" group with the same letters (`B`, `A`, `M`; `C` and `S`
  as they apply), and `Esc` stays "Back to the Object Browser". The letters of
  the menu's own actions are chosen in design so none clash.
- Letters that clash today are moved (decided 2026-12-08 or proposed here):
  - `S` (hide sleeping, Process List) becomes `H`, so `S` stays free for
    Settings. **Proposed.**
  - `W` ("send this SQL to the Workspace" on Process List, Transactions,
    InnoDB Locks and InnoDB Status rows) becomes `T` ("To Workspace"), so `W`
    only hops and never replaces the editor text by accident. **Proposed.**
  - `C` on the Connection Profiles screen stays "Copy" (that screen is not a
    module screen: it has `A E D C G` for managing profiles).
- Every letter key SHALL be unique on each screen (a test checks it).

### 7. Help key and footer
- `F1` SHALL be bound on every screen and open a help modal. In this spec the
  modal is **empty** (title, "Help for this screen is not written yet", `Esc`
  closes); its content, contextual explanations and key lists, belongs to the
  later spec `contextual-help`.
- The modal SHALL know the current screen and the focused part of it, so the
  later spec only adds content.
- The footer SHALL show `F1 Help` and the keys of the current screen, in the
  order of the table above, on up to two lines so that all of them fit at 80
  columns; `Ctrl+P` (Textual's command palette) SHALL stay shown, last. Keys
  that Textual itself handles (cursor keys and the like) are hidden.
- Footer and bindings SHALL come from the same key definitions (`keymap.py`).

### 8. One key reference document
- A new document `docs/23-key-reference.md` SHALL list every key the app uses:
  global keys, the SQL editor keys, then one table per screen, each key with
  what it does, marking which come from Textual.
- It SHALL include notes on terminal limits (F-keys need `fn` on a Mac laptop;
  some Linux terminals use `F1` and `F10` for their own menus; clipboard
  behaviour of copy and paste).
- `docs/04-navigation.md`, `docs/08-sql-workspace.md`, `docs/03-ui-principles.md`,
  `docs/17-decision-log.md` and `README.md` SHALL point to it and SHALL not
  repeat stale key lists.
- A test SHALL fail when a binding is missing from the reference or the
  reference lists a key that is not bound.

### 9. No regressions
- Every action that exists today SHALL stay reachable by keyboard.
- Autocomplete (`Tab`, `Enter`, `Up`, `Down`, `Esc`) SHALL keep working.
- No two actions SHALL share a key on the same screen, and no app key SHALL
  shadow a standard key from principle 1 (checked by a test).

## Out of Scope
- Content of the command palette (`Ctrl+P`) and object search:
  `search-and-command-palette`. The key itself stays, is shown in the footer
  and is documented in the key reference.
- User-configurable key bindings (`settings.yaml`): later, if asked.
- Mouse behaviour.
- The content of the help modal (`contextual-help`).

## Open Questions

1. **Select all with `Ctrl+A`:** agreed 2026-12-08; line start is `Home`.
2. **Document location:** agreed 2026-12-08: new `docs/23-key-reference.md`.
3. **Other screens in scope:** agreed 2026-12-08: review and fill gaps.
4. **Tab switching:** answered 2026-12-08: keep Textual's behaviour, no new
   keys.
5. **Help:** answered 2026-12-08: bind `F1` now with an empty modal; content in
   the new backlog spec `contextual-help`.
6. **Kill keys:** answered 2026-12-08: `K` connection, `Q` query. To verify in
   design: what `kill_blocker` does exactly.
7. **Groups move keys:** answered 2026-12-08: `Shift+Up` / `Shift+Down`.
8. **Module keys:** answered 2026-12-08 (idea from the user): `A`, `M`, `W`,
   `S` (future) are the same on every module. To confirm: `B` for the Object
   Browser, `C` for Connections, `H` for hide sleeping (replaces `S`), `T` for
   "To Workspace" (replaces `W`), and the "Go to" group in the Workspace `F2`
   menu with letters chosen in design.
