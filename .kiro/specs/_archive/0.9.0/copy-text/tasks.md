# Copy Text Tasks

Status: **Done 2026-12-09** (confirmed by the user in the real app; 1308 tests pass with
`make format lint typecheck test`).

Each build task ends with its tests passing; `make format lint typecheck test`
runs at the end of every task from 5 on. The agent never runs `make run`; the
user tries the app in task 14. Terminal checks are not part of these tasks: they
are the user's final test round (`docs/24-terminal-test-plan.md`).

Rules while building (project notes): attribute names on screens, views and
mixins start with `_cp_` or another specific prefix and are grepped against
Textual's names first; no `on_*` handler in a mixin; no import of
`mydba_tui.logging` from `config/` or `ui/keymap.py`; the UI thread sends no
statement; tests mount the real view with `run_test` (no async plugin).

## Build

- [x] 1. **Copy text builders.** `src/mydba_tui/renderers/copy_text.py`:
      `CopyDoc`, `comment_lines`, `terminate`, `sql_document` (with `Part`),
      `info_document`, `markup_to_plain`, `key_value_lines`. Pure, no Textual
      import (`markup_to_plain` imports `textual.content` inside the function).
      Tests `tests/renderers/test_copy_text.py`: comments (multi-line value,
      blank line), `terminate` (ends in a `--` comment, ends in a version comment,
      already has `;`, empty), documents, markup stripped like the display
      (`[dim]`, `[bold green]`, escaped `\[x]`), and the "paste and run" check
      (a SQL document minus its comment lines is exactly its statements).
- [x] 2. **Shared text tables.** Move `_build_table_plain` and `_build_table_text`
      from `ui/screens/workspace.py` to `renderers/table.py` as `table_text` and
      `table_rich` (same output, `fmt` argument). `workspace.py` imports them.
      Tests: output equal to the old functions for `mysql` and `simple`, with
      numeric alignment, NULL, bytes, and no rows; existing Workspace tests stay
      green.
- [x] 3. **Setting.** `Settings.clipboard` (default `auto`) in
      `config/defaults.py` and `config/settings.py`: load, validate (`auto`,
      `osc52`, `local`, `off`, either case; another value becomes `auto` with a
      warning through `logging.getLogger("mydba.config")`), and write with the
      explaining comment of requirement 5 in `save_settings`. Change the
      `result_format` comment to "every table shown as text" and fix the stale
      `Ctrl+Shift+F` in the `format_rules` comment to `F3`. Tests: round trip,
      unknown value, the written comment, an old file without the key.
- [x] 4. **Terminal facts and clipboard tools.** `utils/terminal_caps.py`
      (`guess_osc52(env) -> yes | no | unknown`, the signal table as data),
      `utils/clipboard_tools.py` (`choose_tool(platform, env, which)`,
      `write_tool(tool, text, timeout)`, `tmux_forwarding(runner)` reading
      `set-clipboard` and `allow-passthrough`, `tmux_wrap(sequence)`). Pure
      functions with the environment, `shutil.which` and the process runner passed
      in. Tests: every row of the signal table; macOS, Wayland, X11, headless
      (no tool); tmux options on, off, passthrough, unreadable; the wrapped
      sequence (every `ESC` doubled); a tool that fails or times out.
- [x] 5. **Clipboard service.** `ui/clipboard.py`: `ClipboardState`,
      `ClipboardResult`, `put(app, text, mode, done)` as in the design (Textual's
      clipboard always, OSC 52 for `auto` and `osc52` with the 74,000 byte cap,
      the tmux check, the local tool on a worker, the state table). `log_copy` in
      the logging package. Test `tests/ui/test_clipboard.py`: every
      `(mode, local tool, guess)` combination, over the size cap, in tmux, `off`
      and `local` write no sequence (a fake driver records writes), and a test
      that fails if Textual renames `App._clipboard` or `copy_to_clipboard` stops
      setting it (risk 1). `app.log` line has no text.
- [x] 6. **File prompt and hint.** Move `_FilePromptScreen` to
      `ui/widgets/file_prompt.py` (new optional `initial_name`); `workspace.py`
      imports it. Add `ui/widgets/copy_hint.py` (the last line of a modal built
      from the keymap rows). Tests: the prompt opens with the proposed name; the
      Workspace's Save, Open, Export and Save log still work.
- [x] 7. **Keys.** `ui/keymap.py`: scope `copy` with `G` (`copy_text`, "Copy") and
      `F` (`copy_file`, "Save copy", footer priority 3); `copy` added to the
      `SCREEN_SCOPES` groups of the Object Browser, every Administration group,
      the Workspace and a new `dialog:detail` group. `docs/23-key-reference.md`:
      the "Copying" section with `<!-- scope: copy -->`, the `clipboard` setting
      table, the terminal notes, and the Workspace `F2` entries. Tests: the
      existing keymap and key reference tests pass; `G` and `F` are in both cases;
      no clash inside any group (`F2` menu letters stay unique).
- [x] 8. **The mixin.** `ui/copying.py` (`CopyMixin`): `copy_doc`, `copy_loads`,
      `action_copy_text`, `action_copy_file`, the wait for loads (0.2 s timer, 30 s
      limit, second key cancels, stops on unmount), the messages of the design
      table with severities and timeouts (keys named from the keymap), the save
      flow (home directory, `.sql` or `.txt`, `ConfirmDialog` before overwrite,
      `notify_failure` on error), `static_plain(widget)` reading a `Static` back.
      Tests with a small test view: nothing to copy, copy now, copy after a load,
      cancelled wait, failed load (incomplete message), accepted, unknown and
      refused messages, save with and without an existing file.
- [x] 9. **Administration, SQL-focused views.** Shared detail builders
      (`session_details`, `transaction_details`, lock and metadata-lock details)
      used by both the modals' markup and the copy text; `_build_workspace_snippet`
      and `_build_transaction_snippet` call them so `T` output is unchanged. `G` /
      `F` on the Process List, Transactions, InnoDB Locks, Metadata Locks (row and
      modal), the deadlock modal, the Users modal and row (grants wait for their
      load), Top Queries and Full Scans (row reads the sample on a worker with
      `use="ui"`, modal), with the statement history stored on the modal when it
      arrives. Modals show the copy hint. Tests: each view's document (golden
      text), `T` output unchanged, wait for history and grants, no statement on
      the UI thread (`ui_thread_queries`), a focused filter `Input` types `g` and
      `f`.
- [x] 10. **Administration, information views.** `G` / `F` on Variables and Status
      (row and modal: `name = value`), Connections and the other plain grids
      (`Column: value`), Replication and InnoDB Status (read back from their
      `Static`s, the chart left out), the Performance breakdown modals (title and
      active sub-tab; Redundant Indexes adds its statements). Breakdown tables
      drawn with `table_rich` and `result_format`, horizontal scroll in the modal.
      Tests: golden documents; the table in a modal equals the Workspace table for
      the same data and both formats; the active sub-tab is the one copied.
- [x] 11. **Object Browser.** The tab choke points (`_update_tab`,
      `_update_tab_sql`, `_update_tab_with_body`, the triggers tab, the sample
      data) store a `CopyDoc` per tab, cleared when the selection changes; `G` /
      `F` copy the active tab (SQL tabs as SQL with a `-- Kind schema.name` header,
      the others as plain text with a title line). Delete the unused
      `_update_tab_plain_sql`. Tests: one object of each type, each tab, golden
      text; the copy follows tab changes.
- [x] 12. **SQL Workspace.** `g` / `f` on the screen with `check_action` hiding
      them while the editor has focus (`copy_results`); results read back from
      `#results-panel` (placeholder and running line left out); the `F2` menu
      entries `Y` ("Copy results" or "Copy SQL" by the focus when the menu opened)
      and `F` ("Save copy to file"); the editor copy takes the selection or all the
      text. Tests: `g` types a letter in the editor and copies from the results;
      the menu label follows the focus; copy of a result with a table in both
      formats; the editor copy keeps the text exactly.
- [x] 13. **Docs.** `docs/09-rendering.md` (a "Copy Text" section), `docs/13-
      configuration.md` (`clipboard` and `result_format`), `docs/23-key-reference.md`
      (checked), `docs/24-terminal-test-plan.md` (adjust to what was built),
      `docs/17-decision-log.md` (a new MDBA entry: copy text model and clipboard
      states), `docs/08-sql-workspace.md`, `docs/04-navigation.md`, `README.md`,
      `ROADMAP.md`, `CHANGELOG.md` (`[Unreleased]`), `docs/21-project-status.md`
      (Active Spec, progress table, health snapshot).
- [x] 14. **Check and hand over.** `make format lint typecheck test` all pass; the
      user tries the app (local copy in iTerm2 and macOS Terminal, a server copy
      over ssh or SSM, `F` save, the Workspace menu) and confirms. Then provide
      one commit message (workflow rule). The terminal round stays a release task.

## Notes

- Order matters: 1 to 8 are the foundation and have no screen change you can see
  except the new setting; 9 to 12 are the screens, each usable on its own; 13 is
  the docs pass before the commit.
- If task 5 finds `App._clipboard` cannot be relied on, `local` and `off` fall back
  to a plain sequence (design risk 1) and the key reference says so; no other
  task changes.
