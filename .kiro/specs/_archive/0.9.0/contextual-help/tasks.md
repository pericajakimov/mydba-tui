# Contextual Help Tasks

Status: **Done 2026-12-14** (confirmed by the user in the real app; 1412 tests pass with
`make format lint typecheck test`).

Each build task ends with its tests passing. `make format lint typecheck test`
runs at the end of every task from 7 on. The agent never runs `make run`; the user
tries the app in the last task. All build tasks run in one go (the user's
preference); the agent stops early only at a task boundary if a task turns out much
larger than expected.

Rules while building (project notes):
- Attribute names on screens, widgets and mixins start with `_hp_` or another
  specific prefix, and are grepped against Textual's names first
  (`.venv/lib/python3.12/site-packages/textual/message_pump.py`, `widget.py`,
  `screen.py`). Own flags never use `_running`, `_loading` and the like.
- No `on_*` handler in a mixin; no import of `mydba_tui.logging` from `config/` or
  `ui/keymap.py`; the UI thread sends no statement.
- Tests mount the real screen with `run_test` (no async plugin); a test with a fake
  `self` does not find name clashes.
- Content follows `.kiro/steering/help-content.md`: short, bullets and tables,
  exact names, callout words, nothing that cannot be confirmed from the code or the
  MySQL documentation. A content task lists, for the user, every topic it wrote.
- A task that adds or changes a view, a key or a column also checks its help topic
  (the same rule, from the first task on).

## Build: the mechanism

- [x] 1. **Content model.** `src/mydba_tui/helpsys/__init__.py`,
      `helpsys/topics.py`: `Topic`, `Area`, `HelpLibrary` (load, `topic`, `ordered`,
      `neighbours`, `position`, `fallback`), front matter parsing with PyYAML,
      `HelpContentError`, change-time check for reloading. `src/mydba_tui/help/`
      with `_home.md`, `_area.yaml` for `getting-started`, `administration`,
      `guides`, and one tiny valid topic. `pyproject.toml` package-data
      `help/**/*.md` and `help/**/*.yaml`. Tests `tests/helpsys/test_topics.py`
      (temporary folders): a good file; every error (no title, missing or empty
      section, wrong section order, unknown front matter key, bad `order`, missing
      `summary`, a file in no area); reading order, neighbours, position, fallback
      chain (parent, then area `panel`, then none); a changed file is read again
      after its time changes; the shipped folder loads (`HelpLibrary()`).
- [x] 2. **Placeholders.** `helpsys/keys.py`: `expand(topic)` fills `{keys}` from
      `keymap.scope_rows(topic.keys_scope)` (always-on scopes and hidden twins left
      out, keys written with `reference_key`), `{keys:all}` from `keymap.KEYMAP`
      grouped by scope group, `always_line()`; an unknown placeholder or a `{keys}`
      without a `keys` scope is `HelpContentError`; braces in code spans and fences
      are left. Tests: a known group gives its rows and not `F1`/`Esc`; `{keys:all}`
      has every group; an unknown placeholder fails; braces in a code span stay;
      the output changes when a keymap row changes (monkeypatched table).
- [x] 3. **Search.** `helpsys/search.py`: `HelpIndex`, `Hit`, tokenizer
      (`innodb_lock_wait_timeout` is one token and its parts match), field weights,
      all-words-required, prefix, quoted phrase, snippet, score as in the design,
      rebuild when the library reloads. Tests `tests/helpsys/test_search.py`: a
      title hit ranks above a body hit; every word required; prefix; phrase; a
      keyword the text does not contain; no hit; snippet around the match; ties in
      reading order; an index of 100 generated topics builds and searches inside 1 s
      (a generous limit, not a benchmark).
- [x] 4. **Declaration and lookup.** `ui/help_topics.py`: the `help_topic`
      decorator (single id, `fallback`, or `topics=(...)` for views with
      `help_topic_id()`), the registry, `registered_topics()`, `resolve_topic(screen)`
      (detail modal, then first declared view above the focus, then the screen, then
      `getting-started/first-steps`). Tests with small test screens: focus in a
      declared view, focus on a tab bar (panel), a modal with its own topic and a
      dynamic `help_topic_id()`, nothing focused; the registry lists every declared
      id.
- [x] 5. **Keys.** `ui/keymap.py`: scope `help` with `Ctrl+F` and `slash`
      (`focus_search`), `N` `next_topic`, `P` `previous_topic`, `[` `history_back`,
      `]` `history_forward`, `H` `help_home`, `L` `topic_list`, `C` `page_contents`,
      `R` `related_topics`, `M` `next_match`, plus `copy`; the `SCREEN_SCOPES` group
      `help` without the `module.*` scopes; the `F1` row description ("Help for the
      current screen and the part that has focus; opens the help browser"). Add
      `bracketleft` and `bracketright` names to the key name table. A stub
      "Help browser" section with `<!-- scope: help -->` in
      `docs/23-key-reference.md`. Tests: the existing keymap and key reference tests
      pass; no clash in the `help` group; letters in both cases.
- [x] 6. **The page widget.** `ui/widgets/help_page.py`: `HelpPage` with
      `async show(topic, words=())` (expand, `always_line`, `Markdown.update`, then
      `style_callouts`), `style_callouts` (isolated, falls back to bold-only when
      `_content` is missing), `highlight(words)` and `next_match()`, `scroll_to_heading`
      by title via `table_of_contents`, `LinkClicked` handling (topic ids open,
      `http(s)` links are text only, `open_links=False`), the theme CSS of the design
      (headings, code, tables, links, five callout classes). Tests with a real
      `run_test` app and a test topic: callout classes on `Tip:`, `Watch for:`,
      `Why it matters:`, `Do:`, `Note:` paragraphs in list items and block quotes
      and not on a normal paragraph; a typo word (`Tipp:`) gets no class; highlight
      and `next_match` move through blocks; heading jump; a link click on a topic id
      posts the open message; a test that fails if Textual stops giving
      `MarkdownParagraph._content` (the risk is then visible at an upgrade).
- [x] 7. **The browser screen.** `ui/screens/help_browser.py` (`HelpBrowser`
      with `CopyMixin`): layout of the design (search `Input` plus topic `Tree` or
      results `OptionList`, title bar with "n of N", `HelpPage`, "On this page" list,
      "Related topics" list), the home page (`_home.md` plus the generated listing),
      history (50 entries, `[`, `]`, truncating forward on a new open), `N`/`P`,
      `H`, `L` (narrow terminal under 100 columns shows the list as the full
      screen), `C`, `R`, `M`, search with a 120 ms pause, results with title, area
      and snippet, `Esc` in the box clears it, opening a result scrolls to its
      heading and highlights the words, errors in a file shown inside the page,
      the "no help of its own yet" note, `copy_doc()` (expanded Markdown, kind
      `info`) and `copy_missing()`. `ui/widgets/help_modal.py` is deleted;
      `App.action_show_help` opens the browser (and `F1` closes it);
      `workspace.py` uses `HelpBrowser` in its "own dialogs" check. Logging helpers
      in `logging/actions.py`: `Help open`, `Help index built`, `Help search`
      (query length only), `Help content error`. Tests `tests/ui/test_help_browser.py`
      replace `tests/ui/test_help_modal.py`: `F1` opens and closes on the Home screen,
      the Workspace and the Administration screen with focus restored; typing `nbp`
      in the box does no navigation; `Ctrl+F` and `/`; `N`, `P` at the first and last
      topic; history back and forward; results open a topic; narrow and wide layout
      (80 and 120 columns); `G` and `F` build the right `CopyDoc`; a broken file
      shows its error and the browser still works; no statement on the UI thread
      (`ui_thread_queries`).
- [x] 8. **First example topics and the completeness test.** Write
      `administration/panel`, `administration/process-list`,
      `guides/find-blocking-transaction` in the final style (front matter, both
      sections, `{keys}`, callouts, a column table, related links); declare their
      views with `@help_topic` (`AdministrationScreen`, the Process List view).
      `tests/helpsys/test_content.py` (the completeness test of the design: every
      registered id has a file, no orphan file, `related` and `parent` exist, callout
      words from the fixed set, hand-typed key names exist in the keymap, section
      length warning at 60 lines and failure at 120, front matter keys known). Tests
      for the UI path: `F1` in the Administration screen on the Process List opens
      `administration/process-list`; with the tab bar focused, `administration/panel`.
      **Checkpoint (does not block the batches):** the agent lists these three pages
      for the user to open with `make all` and judge the look, the length and the
      tone; changes to the CSS or to the style rules are made once, before the
      batches, and written into `.kiro/steering/help-content.md`.

## Build: the content

Each content task writes its topics and declares the views that show them (a view
is declared in the same task as its file, so the completeness test stays green).
Topic ids are listed here as the plan; the batch may split or merge where the code
says so. After each batch, `make format lint typecheck test` and a list of the
topics for the user to read.

- [x] 9. **General** (`getting-started`): `first-steps`, `modules-and-navigation`,
      `all-keys` (`{keys:all}`), `clipboard-and-terminals`,
      `connections-and-sessions` (the three connections, session icons),
      `messages-and-errors`, `settings-and-files` (`settings.yaml`, `profiles.yaml`,
      `app.log`, `sql.log`). The Home screen declares `getting-started/first-steps`.
- [x] 10. **Administration, the grids:** Connections, Transactions, InnoDB Locks,
      Metadata Locks, InnoDB Status, Users, Variables, Status, Replication, and the
      Performance panel with Top Queries, Users, Hosts, Waits, I/O, Tables, Indexes
      and the other sub tabs (checked against the tabs in
      `ui/screens/administration.py`). Column tables from the code, DBA notes with
      exact variable, status and `sys` names, versions and vendors where they differ.
- [x] 11. **Administration, the details:** session, transaction, lock and
      metadata-lock details, deadlock, user (with grants), key/value, statement,
      the Performance breakdown modal with its sub tabs (dynamic
      `help_topic_id()` for the current sub tab).
- [x] 12. **SQL Workspace:** the workspace, editor, results, the `F2` menu, the
      `F6` explain menu, format, export, session log. Keys from the `workspace`
      group.
- [x] 13. **Monitoring:** the panel, Overview, InnoDB, Throughput, Locks,
      Replication (what each graph and readout means, the sampling, the third
      connection).
- [x] 14. **Object Browser:** the panel and tree, the table tabs (General, Columns,
      Indexes, Partitions, Foreign Keys, Triggers, Grants, Dependencies, DDL,
      Sample Data), view, routine, trigger and event tabs, the dependency graph
      (dynamic `help_topic_id()` from the object type and the active tab).
- [x] 15. **Connections and Settings:** Connection Profiles, Groups, the profile
      form, the connect and password prompts, Settings.
- [x] 16. **DBA guides** (`guides`): `find-blocking-transaction` (revised against the
      finished views), `read-replication-lag`, `find-slowest-queries`,
      `read-innodb-deadlock`; each links to the views it uses.
- [x] 17. **Final content pass.** Every page read for length and tone against the
      steering file; `related` links and `keywords` added; every view in the
      requirements findings table has a topic (the UI test visits each declared view
      and checks `resolve_topic` and that the page opens without the fallback note).
      A test that the number of topics per area matches the views found in the code
      for the tab-based screens (a new tab without a topic fails).

## Docs and handover

- [x] 18. **Docs.** `docs/25-help-content-guide.md` (new: file shape, front matter,
      placeholders, topic ids, callout words, style rules, an example page, the
      checklist "when I change a screen, I check its help", how to add help for a new
      screen), `docs/23-key-reference.md` (the `F1` row, the "Help browser"
      section), `docs/04-navigation.md`, `docs/18-developer-guide.md` and
      `CONTRIBUTING.md` (link to the guide), `docs/16-coding-standards.md` (a new
      or changed screen includes its help topic), `docs/14-packaging.md` (help files
      as package data), `docs/02-architecture.md` (the `helpsys` package and the
      browser), `docs/17-decision-log.md` (MDBA-0035: help module), `README.md`,
      `ROADMAP.md`, `CHANGELOG.md` (`[Unreleased]`), `docs/21-project-status.md`
      (Active Spec, progress table, health snapshot).
- [x] 19. **Check and hand over.** `make format lint typecheck test` all pass; the
      user tries the app (`F1` on each module and in a detail view, the home page,
      next and previous, search, narrow and wide terminal, a light and a dark theme,
      copy and save of a page) and reads the DBA notes; findings go into
      `design.md` (Decisions). Then provide one commit message (workflow rule). The
      terminal round stays a release task.

## Notes

- The completeness test is the guard against stale help: from task 8 on, a view
  that declares a topic without a file fails the suite, and a file nobody uses
  fails it too.
- Spec and docs-only changes (this spec, the steering file, the status doc) can be
  committed before task 1, so the code diff has a clean baseline (the user's
  preference); the agent offers a separate commit message for that.
