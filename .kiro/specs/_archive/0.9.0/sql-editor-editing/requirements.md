# SQL Editor Editing Requirements

Status: **Closed 2026-12-08, merged into `keymap-review`** (see
`.kiro/specs/_archive/0.9.0/keymap-review/requirements.md`). Kept as history; its findings were
carried over.

## Goal

Standard editing in the SQL Workspace editor: undo, redo, cut, copy, paste,
select all, and the like, all by keyboard and working in any terminal. Plus two
focus layouts: the editor full screen (no results) and the results full screen
(no editor).

## Findings (checked in the code on 2026-12-08, Textual 8.2.8)

- The editor is `SqlTextArea` (a Textual `TextArea`) inside `SQLEditor`
  (`ui/widgets/sql_editor.py`). The workspace screen is
  `ui/screens/workspace.py`; its layout is a `Vertical` with `#sql-editor` and
  `#results-panel`.
- `TextArea` already binds: `Ctrl+Z` undo, `Ctrl+Y` redo, `Ctrl+X` cut,
  `Ctrl+C` copy, `Ctrl+V` paste (also `Cmd` variants on terminals that send
  them), `Ctrl+W` delete word left, `Ctrl+K` delete to end of line,
  `Ctrl+Shift+K` delete line, `Ctrl+U` delete to line start, `Ctrl+A` line
  start, `Ctrl+E` line end, shift+arrows and `Ctrl+Shift+arrows` selection.
- **Select all is `F7` in Textual, and the workspace binds `F7` to EXPLAIN with
  `priority=True`.** So select all cannot be reached from the keyboard today.
  `F6` (select line in Textual) is also taken by the workspace (switch focus).
- The workspace binds `Ctrl+E` (export results) with priority, which hides the
  editor's own `Ctrl+E` (line end). `Ctrl+S`, `Ctrl+O`, `Ctrl+L`, `Ctrl+R` are
  also workspace keys with priority.
- Copy and paste use Textual's clipboard: copy writes to the terminal clipboard
  (OSC 52) and an internal buffer; paste reads the internal buffer. Whether a
  terminal passes `Ctrl+V` or its own paste is terminal dependent. Terminal
  paste (bracketed paste) already inserts text at the cursor.
- The footer shows only workspace keys; none of the editing keys are listed
  anywhere in the app or in `docs/08-sql-workspace.md`.
- Item 3 `keymap-review` is not done. This spec adds as few keys as possible
  and must not add `Ctrl+Shift+` combinations (not delivered by every
  terminal).

## User Stories and Acceptance Criteria

### 1. Standard editing keys work and are documented
As a DBA, I want undo, redo, cut, copy, paste and select all in the editor so
that it behaves like any editor.

- WHEN the editor has focus THEN undo, redo, cut, copy, paste and select all
  SHALL each have a key that works without the mouse.
- Select all SHALL have a key that is not shadowed by a workspace key (see
  question 1).
- Cut and copy SHALL act on the selection; with no selection they SHALL do
  nothing and say nothing (or, see question 2, act on the current line).
- Paste SHALL replace the selection, and SHALL be one undo step.
- Each key SHALL be listed in `docs/08-sql-workspace.md` and a help view or
  the footer (see question 4).

### 2. Undo and redo are predictable
- Undo and redo SHALL cover typing, paste, cut, delete, format (`Ctrl+Shift+F`),
  autocomplete accept, and file load into the editor.
- Format SHALL be one undo step.
- Loading a file SHALL be undoable (decided in the design: today it replaces
  the contents; see question 3).

### 3. Full-screen editor
As a DBA, I want the editor to use the whole workspace so that I can write a
long script without the results taking space.

- A key SHALL toggle "editor only": the results panel is hidden, the editor
  fills the screen, focus stays in the editor.
- Pressing it again SHALL return to the normal split.
- Results SHALL keep arriving while hidden (a run in this layout shows a
  message that results are ready, or switches back, see question 5).

### 4. Full-screen results
As a DBA, I want the results to use the whole workspace so that I can read a
wide result set.

- A key SHALL toggle "results only": the editor is hidden, the results panel
  fills the screen and gets focus.
- Pressing it again SHALL return to the normal split and focus the editor.
- The two layouts SHALL not be on at the same time: switching from one to the
  other goes through the normal split (or directly, see question 5).

### 5. No regressions
- Every existing workspace key SHALL keep working.
- Autocomplete (Tab, Enter, Up, Down, Esc) SHALL keep working.
- Editor contents, results and the session log SHALL be unchanged by a layout
  change.
- No new `Ctrl+Shift+` key. Keys must work in any terminal; a key that some
  terminals do not deliver needs an alternative.

## Open Questions

Answer by editing this file.

1. **Select all key.** `F7` (Textual's) is EXPLAIN here and `Ctrl+A` is line
   start. Options: (a) `Ctrl+A` becomes select all (the usual meaning; line
   start stays on `Home`); (b) a function key. Recommendation: (a), and `Home`
   and `End` keep their meaning. `Ctrl+E` stays export, so `End` is the only
   line-end key.
2. **Cut and copy with no selection.** Do nothing, or act on the current line
   (as in VS Code)? Recommendation: do nothing, to keep it standard and
   predictable.
3. **Load file and undo.** Should `Ctrl+O` replace the contents as one undoable
   step? Recommendation: yes.
4. **Where are the keys shown?** Footer is full already. Options: only in the
   docs, or a small "Editor keys" help screen on a key. Recommendation: docs
   now; a help screen belongs to `keymap-review`.
5. **Layout keys.** Which keys? Not `Ctrl+Shift+`. Candidates: `F11` for editor
   only and `F12` for results only (some terminals and macOS use F11 and F12
   for the system), or one key that cycles split, editor only, results only.
   Recommendation: one cycling key so there is only one key to find and one
   to remember; propose `F4` (free in the workspace), to be confirmed in
   design against `keymap-review`. Also: when a run finishes in editor-only
   layout, switch back to the split, or only notify?
6. **Order with `keymap-review`.** The status file says items 3 to 5 were
   postponed. Do this spec first with the few keys above, or do
   `keymap-review` first? This spec assumes it goes first.
