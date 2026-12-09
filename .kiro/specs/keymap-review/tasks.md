# Keymap Review Tasks

**Done 2026-12-08** (confirmed by the user in the real app; 1131 tests pass,
`make format lint typecheck test`).
Each build task ends with its tests passing; the full `make format lint
typecheck test` runs at the end of tasks 5 to 10. The agent never runs `make
run`; the user tries the app in task 11.

## Build

- [x] 1. **Key table.** `src/mydba_tui/ui/keymap.py`: `KeyDef` (with
      `footer_priority`), `KEYMAP` rows for every app key and every Textual key
      we document, `bindings(*scopes)` (letters get a hidden upper case twin,
      other keys one binding), `SCREEN_SCOPES`, `PROTECTED_KEYS`. No import of
      `mydba_tui.logging` or `mydba_tui.config`.
      Tests: `tests/ui/test_keymap.py` (no clash inside a scope group, no
      protected key taken, no `ctrl+shift+` / `shift+f` / `alt+` / `ctrl+tab`,
      letters in both cases, twin hidden), `tests/ui/test_textual_keys.py`
      (documented Textual rows match `TextArea`, `Input`, `DataTable`, `Tree`,
      `Tabs`, `ListView`).
- [x] 2. **Two-line footer.** `ui/widgets/key_footer.py` (`KeyFooter`): reads
      `screen.active_bindings`, function keys by number then the other keys,
      packed into at most two lines, height 1 or 2, drops by `footer_priority`,
      `Ctrl+P` last. Replace `Footer()` in every screen (`administration`,
      `home`, `monitoring`, `browser`, `settings`, `workspace`,
      `main_workspace`). Tests at 60, 80 and 120 columns as in the design.
- [x] 3. **Module keys.** `ui/navigation.py` (`MODULES`, `go_to_module`,
      `ModuleKeys` mixin with action methods only). Tests: hop between every
      pair of modules, `Esc` lands on the Browser, the stack
      `[browser, admin, workspace]` after `T`, own-module key does nothing, no
      hop while an input or dialog has focus, a running statement survives.
      Check that several `pop_screen` calls in one handler work; if not, use the
      fallback in the design (Risks, point 5).
- [x] 4. **Menus and help.** `ui/widgets/action_menu.py` (`ActionMenu`),
      `ui/widgets/help_modal.py` (`HelpModal`, empty text), app-level priority
      `F1` (`show_help`, closes if already open). Check attribute names against
      Textual's reserved ones (project memory). Tests: menu by letter (both
      cases), `Up`/`Down` + `Enter`, `Esc`; `F1` opens on every screen, again
      closes, `Esc` closes.
- [x] 5. **SQL Workspace keys.** New `BINDINGS` from the table (`F2 F3 F4 F5 F6
      F7 F8 F9 F10`, `Ctrl+S`, `Ctrl+O`, `Esc`), `F2` menu (Export `E`, Direct
      export `D`, Clear `L`, Row limit `R` with the current value, Save log
      `G`, Reconnect `X`, Go to `B A M C`), `F6` menu (`T J A`), remove the old
      keys with no alias, new start message. Tests: every action reachable,
      old keys do nothing, menus open from the editor and from the results.
- [x] 6. **Full-screen views.** `_view_mode` (name checked), CSS classes on
      `#workspace-layout`, `F7`/`F8`/`F4` state machine, `#view-hint` line,
      sticky "Results are ready: press F8" message when a run finishes while
      the results are hidden. Tests: focus, hidden panels, restore, results and
      editor text kept, message shown and layout unchanged.
- [x] 7. **Editing.** `SqlTextArea`: `Ctrl+A` select all, `F6`/`F7` switched off
      (`unbound`). `Format`, file load and `load_query` use `replace()` /
      `insert()` so each is one undo step and the history is kept. Tests:
      `Ctrl+A` selects all; `Ctrl+Z` after Format and after file load restores
      the text in one step; text sent from Administration keeps the history;
      `Tab` still indents and still accepts a suggestion.
- [x] 8. **Other screens.** Object Browser (`F6` becomes `F4`, `A M W C`),
      Administration (`B M W C`; Process List `H` hide sleeping, `K` kill
      connection, `Q` kill query, `T` to Workspace; Transactions `K`, `T`;
      locks `K` blocker; InnoDB Status `T`), Monitoring (`B A W C`), Groups
      (`Shift+Up` / `Shift+Down`), Profiles and Home (letters case-insensitive),
      all `BINDINGS` built from `keymap.bindings(...)`, pane titles without key
      lists. Tests: each screen's `BINDINGS` equal the `app` rows of its
      scopes; kill keys open the right confirm text in both cases; old `S` and
      `W` meanings gone; typing the letters in the filter input, the profile
      form and the file prompt enters text and runs nothing.
- [x] 9. **Key reference.** `docs/23-key-reference.md` as in the design
      (terminal notes, clipboard note, `Ctrl+P` palette, one table per scope,
      `<!-- scope: ... -->` markers). Test `tests/ui/test_key_reference.py`:
      document and table match both ways.
- [x] 10. **Quality gates.** `make format lint typecheck test` all pass; update
      the test count in `docs/21-project-status.md` later (task 12).

## After the user confirms

- [x] 11. **User tries it in the real app** and confirms or asks for changes:
      - Workspace: `F1` to `F10`, `Ctrl+S`/`Ctrl+O`, both menus, `F4`/`F7`/`F8`
        in the three views, `Ctrl+A`, undo after Format, `Tab` indent.
      - Footer at your terminal's width (and a narrow window), `Ctrl+P` shown.
      - Administration: `/` then type `rkql` (text must appear, no refresh),
        `K` and `Q` in both cases, `H`, `T`, tab switching unchanged.
      - Module keys `B A M W C` from each module; `Esc` always to the Browser;
        a statement left running while hopping.
      - Groups `Shift+Up` / `Shift+Down`.
      - Which of the F-keys your terminal and OS really deliver (`fn` on a
        Mac, `F10` and `F1` in your terminal).
- [x] 12. **Align docs:** `docs/04-navigation.md`, `docs/08-sql-workspace.md`,
      `docs/03-ui-principles.md`, `docs/07-administration.md`,
      `docs/05-connection-manager.md` and `docs/10-monitoring.md` where they
      list keys, `docs/16-coding-standards.md` (new keys go through
      `ui/keymap.py` and the reference), `docs/17-decision-log.md` (MDBA-0033,
      the keymap principles), `docs/21-project-status.md` (move to Completed
      Specs, count the items, test count, `contextual-help` next),
      `docs/23-key-reference.md` final check, `README.md` key table,
      `ROADMAP.md`, `CHANGELOG.md` (old and new keys side by side); mark this
      spec done.
- [x] 13. **Provide the commit message** (one, code and docs together).
