# Contextual Help Requirements

Status: **Done 2026-12-14** (see `design.md`, section 12, for what changed while building). Draft 1 had
contextual help only; the user widened it the same day to a full help module
with a home page, topic navigation and search. The spec keeps its name
`contextual-help`; its scope is the whole help module.

## Goal

`mydba` gets a built-in help module, like a small documentation browser inside
the terminal. It has three ways in and one set of content:

1. **Contextual (`F1`).** Opens the help at the topic for what the user is
   looking at: the whole panel when no part of it has focus, one sub tab when it
   has focus, a detail view or modal when one is open.
2. **Home page.** A listing of all topics, grouped by area, from which any topic
   can be opened. Reachable from every help page, and from `F1` anywhere.
3. **Search.** Full-text search over all topics, part of the module from the
   start, not added later.

Every topic has two kinds of content:

1. **Using the app here.** What the view shows, what each column or field means,
   how to move around, its keys, how to go back.
2. **DBA notes.** MySQL knowledge about the thing on screen: why it matters, what
   to look for, how it correlates with other views, what to do about it.

Besides the topics for views there are general topics (getting started, keys,
clipboard and terminals, connections and sessions) and DBA guides that cross
views ("find a blocking transaction", "read a replication lag").

The text is not written in Python. It lives in Markdown files, one per topic,
that anyone can open and edit without touching code, in the same way the SQL
statements live in `.sql` files.

## Decisions (agreed 2026-12-14)

1. **Full help plus contextual help.** One module, one set of files. `F1`
   opens it at the right topic; the same page is reachable by browsing or search.
2. **Granular context.** Panel, then sub tab, then detail view; the most specific
   topic that exists for the current focus is opened; if there is none, its
   parent.
3. **Two kinds of content per topic**, as two sections: "Using this view" and
   "DBA notes". General topics and guides use the same two headings.
4. **Content in files, per topic**, in `src/mydba_tui/help/<area>/<topic>.md`, next
   to `src/mydba_tui/sql/`. Markdown, loaded by a small loader like
   `services/sql_loader.py`, shipped as package data.
5. **Keys come from the keymap, not from the text.** A `{keys}` placeholder in a
   file is filled from `ui/keymap.py`, so help cannot drift from the bindings.
6. **A home page and next/previous navigation**, like a classic docs explorer.
7. **Search is part of the module from the beginning.**
8. **`G` copies and `F` saves the open help page** like every other
   information view (`copy-text`).
9. **Not in `docs/`.** `docs/` is developer documentation. Help files are part of
   the product and ship inside the package (also in the single-file executables
   planned for 1.0).

## Research: what exists (2026-12-14)

- **Textual `MarkdownViewer`** (in Textual 8.2.8, already a dependency). A
  browser-like widget on top of `Markdown`: an optional table of contents of the
  page's headings, `back()` and `forward()` over a visited-page history, and
  `go(path)` to open a local `.md` file. It gives us rendering, tables, code and
  per-page outline for free. It does not know our topics, our `{keys}`
  placeholders, a topic tree, search, or "next topic". It is a good building
  block, not the whole module.
- **Frogmouth** (Textualize, a Markdown browser built with Textual): navigation
  stack, history, bookmarks, table of contents, local and remote files. It is
  an application, not a widget library, so it cannot be embedded; it is the model
  for the layout (side pane plus document) and for the history and bookmark ideas.
  It has no full-text search.
- **Other TUIs** (Harlequin, Dolphie, Posting) keep help as a short keys list or
  a single modal. No ready-made "help system" widget for Textual was found. A
  small custom module on top of `MarkdownViewer` or `Markdown` is the usual
  approach.
- **Search, options:**

  | Option | Verdict |
  |---|---|
  | A small in-memory index in pure Python (tokenise, title and heading hits weigh more than body hits, prefix and phrase match, a snippet of the matching line) | **Proposed.** About 60 to 100 small files, so the index builds in milliseconds on first use. No new dependency, works in the executables, content edits are seen after a restart. |
  | SQLite FTS5 (in Python's standard `sqlite3`; FTS5 is present here, SQLite 3.55) | Works and ranks with BM25, but not every Python build has FTS5; it needs a fallback anyway. More than the size needs. Kept as a later option if the content grows large. |
  | `rank_bm25`, `whoosh`, `tantivy` and similar | Extra dependency for a tiny corpus; `whoosh` is unmaintained. Not proposed. |

- **Mouse versus keyboard.** Links inside Textual's Markdown are activated by
  mouse click; whether they can be reached by keyboard is to be verified in design.
  `mydba` is keyboard first, so navigation between topics must not depend on
  links: next, previous, back, forward, the topic tree and a "Related topics" list
  at the end of each page are the keyboard paths. Links in the text may exist for
  mouse users.

## Findings (checked in the code on 2026-12-14, Textual 8.2.8)

- `F1` is bound on every screen and `App.action_show_help` opens `HelpModal`
  (`ui/widgets/help_modal.py`). The modal is empty on purpose: it shows
  "Help for this screen is not written yet." and a title built from the screen
  class name and the first name of the focus path.
- `focus_path(screen)` returns the names of the focused widget and its parents up
  to the screen (widget id, else class name). It does not know which `TabPane` is
  current, so it cannot tell "no sub tab focused" from "a sub tab focused" by
  itself; design decides how a topic is found.
- A second `F1` or `Esc` closes the modal (`dialog.close` scope). The modal is
  `width: 64`, fixed, with no scrolling.
- Views that can be copied mix in `CopyMixin` (`ui/copying.py`) and answer
  `copy_doc()`; `G` and `F` come from it.
- SQL files are `src/mydba_tui/sql/<area>/<name>.sql`, read by
  `services/sql_loader.py` (`load_sql`), and `pyproject.toml` has
  `[tool.setuptools.package-data] mydba_tui = ["sql/**/*.sql"]`. Help files need
  the same entry.
- Letters are bound in many places in `ui/keymap.py`; a focused input consumes
  letters before bindings. The help browser has a search input, so its action keys
  must not be plain letters that conflict with typing (design uses function keys,
  `Ctrl+` keys or keys that only act when the input is not focused, checked by the
  keymap test).
- Views that need help today:

  | Area | Panel | Sub tabs and views |
  |---|---|---|
  | Object Browser | the browser (tree plus tabs) | per object type: table (General, Columns, Indexes, Partitions, Foreign Keys, Triggers, Grants, Dependencies, DDL, Sample Data), view, routine, trigger, event (General, Parameters where they exist, Dependencies, DDL); the dependency graph |
  | Administration | the panel | Process List, Connections, Transactions, InnoDB Locks, Metadata Locks, InnoDB Status, Users, Variables, Status, Replication, Performance (Top Queries, Users, Hosts, Waits, I/O, Tables, Indexes and the others) |
  | Administration details | | session, transaction, lock and metadata-lock details, deadlock, user (with grants), key/value, statement, and the Performance breakdown modal with its sub tabs |
  | Monitoring | the panel | Overview, InnoDB, Throughput, Locks, Replication |
  | SQL Workspace | the workspace | editor, results, the `F2` more-actions menu, the `F6` explain menu |
  | Connections | | Connection Profiles, Groups, profile form, connect and password prompts |
  | Settings | | the Settings screen |

## Principles

1. Help is read-only text. It sends no statement and changes nothing on the
   server; opening it never waits for a worker (no query on the UI thread).
2. One topic is one file. A reader finds the file from the topic id alone
   (`administration/process-list` is `help/administration/process-list.md`).
3. A content change never needs a code change.
4. Help for a feature is part of that feature: a new screen or tab is not done
   until it has its help file (the completeness test enforces this).
5. Keys work in any terminal; `F1` and `Esc` keep their meaning
   (`docs/23-key-reference.md`).
6. DBA notes are factual and checked against the supported servers (MySQL 8.0,
   8.4, 9.7 and later, with Percona and Aurora variants; MySQL 5.7 and MariaDB
   best-effort, MDBA-0024). A note that holds only for some versions or vendors
   says which.
7. The browser works without a connection (help is available on the Home screen
   and the Connection Profiles screen too).
8. **Help never goes stale** (agreed 2026-12-14). Any change to a module, screen,
   tab, window, column, key or setting, and any new one, includes a check of its
   help topic and the update in the same change. The rule is in
   `.kiro/steering/help-content.md` and is part of the docs step of
   `workflow.md`; the completeness test (story 9) enforces the part a test can.
9. **Short and to the point** (agreed 2026-12-14). Bullets and tables over
   prose; one idea per bullet; no introductions.
10. **Easy to scan from day one** (agreed 2026-12-14). Pages use colour, bold,
    code style, tables, callout words and links from the first topic on.
    Story 5a sets the shape.

## User Stories and Acceptance Criteria

### 1. Help that follows the focus (contextual entry)
As a DBA, I want `F1` to explain what I am looking at right now.

- Each screen, sub tab, detail view and modal in the findings table SHALL declare
  one **topic id** (for example `administration/panel`,
  `administration/process-list`, `administration/process-list.detail`), in one
  place per view (design decides how), not scattered conditions.
- With no sub tab focused (focus on the tab bar, the title or a part outside any
  sub tab), `F1` SHALL open the panel topic.
- With focus inside a sub tab, `F1` SHALL open that sub tab's topic.
- With a detail view or modal open, `F1` SHALL open the topic of that detail
  view; in a modal with its own sub tabs, the topic follows the current sub tab.
- When a topic has no file, the nearest parent topic SHALL open, with a line
  saying this part has no help of its own yet. It SHALL NOT show an empty page.
- `F1` SHALL work in every state of a view (loading, empty, error).
- `Esc` (or `F1` again) closes the help module and focus returns to where it was.

### 2. The help browser: a page and a home page
As a DBA, I want to browse all the help like a documentation site.

- Help SHALL open as a full-size screen (not the small modal of today) with two
  parts: a **topic pane** (the home listing) and a **page pane** (the open
  topic). On a narrow terminal the topic pane SHALL hide and a key SHALL toggle
  it, so the page keeps its width.
- The **home page** SHALL list all topics grouped by area (for example Getting
  started, Object Browser, Administration, Monitoring, SQL Workspace,
  Connections, DBA guides), each with its title and one line of summary. The areas and
  topics are shown in the order the files declare (story 3), not alphabetically.
- Choosing a topic in the listing (`Enter`) SHALL open it; the listing's cursor
  follows the page that is open, so the reader always sees where they are in the
  whole.
- A key SHALL return to the home page from any page.
- Opening help with `F1` SHALL open the contextual topic, with the listing
  already positioned on it; one key SHALL show the home page without closing the
  module.
- Each page SHALL have a **table of contents** of its own headings (`##`, `###`)
  reachable by keyboard, so a long page can be jumped within.
- The page pane SHALL scroll (arrows, `PageUp`, `PageDown`, `Home`, `End`) and
  draw Markdown (headings, lists, tables, code) in the active theme's colours,
  readable on the light and dark themes.

### 3. Order, next and previous, history
- **Reading order.** Topics have an order inside their area, and areas have an
  order, declared in the files (not alphabetical, not by file system). The whole
  help is one flat reading order built from them.
- **Next and previous.** Two keys SHALL open the next and the previous topic in the
  reading order. At the end of an area, next moves to the first topic of the
  next area. At the very first and very last topic the key SHALL say so and
  stay.
- A page SHALL end with a "Related topics" list built from its file (story 4), so a
  reader can jump across areas, for example from Process List to InnoDB Locks.
  Related topics SHALL be reachable by keyboard.
- **History.** The module SHALL keep the visited topics as a back and forward
  history (like a browser): one key goes back, one goes forward. Opening a topic
  from the listing, a related list, search or next/previous adds to the history.
- The page SHALL show its place: area, title, and "n of N" in the reading order.
- Closing and opening help again within one run SHALL return to the last topic
  only when opened by the browse key; `F1` always opens the contextual topic.

### 4. Content in files, easy to change
- Help text SHALL be read from Markdown files at
  `src/mydba_tui/help/<area>/<topic>.md`. No help text is written in Python, except
  the browser's own fixed words (titles, hints, the "no help of its own yet" line).
- A file SHALL have a small header of metadata, for the listing, the order, the
  search and the links between topics. Design fixes the format (YAML front matter
  is proposed) and it SHALL carry at least: `summary` (one line for the listing),
  `order` (position in its area), `keywords` (extra search words, synonyms the
  text does not contain), and `related` (topic ids). Area titles and order are
  declared in one small file per help folder (design decides).
- The page title is the file's first `# ` heading.
- A loader (like `services/sql_loader.py`) SHALL read a topic by id, UTF-8, and
  fail with a clear error naming the file when a file is missing, unreadable or
  has broken metadata.
- The files SHALL be shipped as package data (`pyproject.toml` `package-data`), so
  they are present in an installed package and in the executables built for 1.0.
- A changed file SHALL show after restarting `mydba` (no build step).
- A short authoring guide SHALL describe the file shape, the metadata, the
  placeholders, the topic ids and how to add help for a new screen
  (`docs/25-help-content-guide.md`, linked from `docs/18-developer-guide.md` and
  `CONTRIBUTING.md`).

### 5. Two kinds of content, in three sections (amended 2026-12-14: `## What it is` added first)
- Every topic SHALL have `## Using this view` and `## DBA notes`, in that order.
- **Using this view** says what the view shows, what each column or field means,
  how to navigate it (open a detail view, go back), and its keys.
- **DBA notes** says why the view matters, what to look for, how to read the
  values, how to correlate them with other views of `mydba` (for example "a
  waiting row here: see InnoDB Locks"), and what a DBA can do about it. It names
  the MySQL concept or variable involved, so the reader can look it up.
- Sub headings (`###`) and tables are allowed inside a section.
- If a topic has no useful DBA notes (a form, a confirm dialog), the section SHALL
  still be present with one line saying so.
- **General topics and guides** use the same two headings: for a guide "Using
  this view" is read as "How to do it in mydba" (the steps and the views and keys
  involved) and "DBA notes" as the MySQL background. The heading text stays
  fixed so the shape is the same everywhere.

### 5a. Writing style and look
- Text SHALL be short: bullets and tables first, one idea per bullet, no
  introduction that repeats the heading. A section SHOULD fit on one or two
  screens; the authoring guide gives the rules (same as
  `.kiro/steering/help-content.md`).
- Pages SHALL be easy to scan: **bold** for the key term, warning or action;
  `code style` for variables, columns, statements and keys; tables for columns and
  keys; and one fixed set of callout words at the start of a bullet:
  `**Tip:**`, `**Watch for:**`, `**Why it matters:**`, `**Do:**`, `**Note:**`.
- The browser SHALL draw them with the theme: headings, bold, code, table
  headers, links and each callout word in distinct theme colours (design maps
  them, for example `$accent`, `$warning`, `$success`), readable on the light and
  dark themes. The files use Markdown only, no colour codes.
- Links to other topics SHALL be styled as links, and a "Related topics" list
  ends the page (story 3).
- Every example topic written in the mechanism step SHALL use these styles, so
  the look is judged on real pages before the content batches start.
- A test SHALL check the callout words against the fixed set (a typo such as
  `**Tipp:**` fails) and SHALL warn on a section longer than a set number of
  lines (the number is chosen in design).

### 6. Keys come from the keymap
- A file SHALL place the keys of the current view with a `{keys}` placeholder
  (alone on a line), replaced when the page opens by a table of keys built from
  `ui/keymap.py` (the same source as the footer and `docs/23-key-reference.md`).
  Design decides which scopes belong to a topic. Another placeholder SHALL
  produce the complete key list of the app for the general "Keys" topic.
- Keys that are always available (`F1`, `F10`, `Esc`, `Ctrl+N`, the module keys)
  SHALL be shown once in a fixed line on every page, not repeated in every file.
- A key SHALL NOT be typed into a help file by hand when it is also in the keymap
  (a test finds hand-written key names that the keymap does not have).
- When a key changes in `ui/keymap.py`, the help shows the new key with no edit.
- The browser's own keys (next, previous, back, forward, home, search, toggle the
  listing, close) are added to `ui/keymap.py` and `docs/23-key-reference.md` and
  shown in the footer of the help screen.

### 7. Search
As a DBA, I want to find help by what I remember, not by where it is.

- A key SHALL open the search from any help page (a search box on top of the
  topic pane, or a search screen; design decides). It is also on the home page.
- Search SHALL cover title, summary, keywords, headings and body of every topic.
- Results SHALL be ranked: a hit in the title or a heading weighs more than a hit
  in the body; every word of the query must match (prefix match allowed, case
  insensitive, no regular expressions); a quoted phrase matches as a phrase.
- Results SHALL update as the user types, appear as a list with the topic's
  title, its area, and a short snippet of the matching line, and be reachable by
  keyboard (`Up`, `Down`, `Enter` opens the topic; `Esc` clears the search and
  returns to the listing).
- Opening a result SHALL put the page at the matching heading (or the top when
  the match is in the title or summary) and SHALL show the search words in the
  page (highlighted) while that search is active; one key SHALL jump to the next
  match on the page.
- No result SHALL say so, with the words searched.
- The index SHALL be built in memory from the files when help is first opened in
  a run, in under 200 ms for 100 topics (measured, logged in `app.log`), and
  SHALL not need a worker or any file other than the help files. The index is
  never written to disk.
- Search covers the help only: not the objects of the server, not the SQL
  history (those are `search-and-command-palette` and `query-history`).

### 8. Copy and save
- `G` SHALL copy the open page and `F` SHALL save it to a file, as plain text, with
  `{keys}` filled in, like every other information view. The message names the
  topic. When a search result list has focus, the keys do nothing and say so.

### 9. Completeness and shape are tested
- A test SHALL list every topic id declared by a view and fail when a file is
  missing for it.
- A test SHALL read every file under `help/` and fail when: it has no `# ` title;
  it lacks `## Using this view` or `## DBA notes`; its metadata is missing or
  broken; a `related` id does not exist; it has an unknown placeholder; it is
  referenced by neither a view nor an area listing (an orphan); or a section is
  empty.
- The key-name test of story 6 and a search test (a query finds a known topic and
  ranks a title hit above a body hit) run in the same suite.
- The tests SHALL NOT judge the quality of the text, only its shape.

### 10. What is written in this spec
The mechanism (stories 1 to 9) and the content for **all views in the findings
table**, the general topics and a first set of DBA guides, so `F1` is complete
when 0.9.0 ships. The content is written in batches that follow the areas (tasks
decide the order); each batch is one task and can be reviewed on its own. The spec
is done when every declared topic has a file.

- The mechanism comes first (browser, loader, search, tests, the first topics
  as examples); content batches follow.
- The user reviews the DBA notes. The content is written from the code (what
  the view really shows and does), the project docs and public MySQL
  documentation; a statement that depends on a version or vendor says so, and
  anything that cannot be confirmed is left out rather than guessed.
- A name of a variable, status counter, `performance_schema` or `sys` object in a
  note SHALL be exact.
- **General topics** to write: Getting started, Modules and navigation, All keys
  (generated), Clipboard and terminals, Connections and sessions (the three
  connections), Messages and errors, Settings and files (`settings.yaml`,
  `profiles.yaml`, logs). **DBA guides** to write (first set, user may add): find
  a blocking transaction, read replication lag, find the slowest queries, read an
  InnoDB deadlock.

### 10a. Keeping help aligned afterwards
- `.kiro/steering/help-content.md` SHALL carry the rules (alignment, style, look)
  for every later session. It is written with this spec.
- `docs/25-help-content-guide.md` SHALL carry the same rules for human authors,
  with the callout words, an example page, and a checklist "when I change a
  screen, I check its help".
- `docs/16-coding-standards.md` and `CONTRIBUTING.md` SHALL say that a new or
  changed screen includes its help topic.
- The completeness test (story 9) fails a view that declares no topic, which
  makes a new window impossible to finish without help.

### 11. No regressions
- `F1` stays bound on every screen and first in the footer; `Esc` and a second
  `F1` still close it (the existing keymap tests).
- Opening help and searching send no statement and do not run on the UI thread
  in a way the stall watchdog notices (`Query on UI thread` stays absent from
  `app.log`).
- `docs/23-key-reference.md` (the `F1` row and the browser keys),
  `docs/04-navigation.md`, `docs/18-developer-guide.md`, `docs/14-packaging.md`
  (help files as package data), `docs/21-project-status.md`, `README.md`,
  `ROADMAP.md`, `CHANGELOG.md` and the decision log are updated when the spec is
  done.

## Out of Scope
- Searching the server's objects or the SQL history (other specs).
- Translations. English only, like the rest of the app.
- Images or screenshots in help pages.
- A first-run tour or tooltips.
- Help for the command palette (`Ctrl+P`) entries, which are Textual's.
- Editing help from inside the app.
- Bookmarks (history and the listing cover the need for now; a later idea).
- Fetching help from the web.

## Open Design Points (for `design.md`, not questions for the user)

- Building the browser: Textual `MarkdownViewer` (own history and contents, our
  topic listing next to it) or `Markdown` plus our own history; verify keyboard
  access to links and to the table of contents.
- The metadata format, and where area titles and order are declared.
- How a view declares its topic id, how the current sub tab and an open detail
  view are found from the focus, and the fallback chain.
- Which keymap scopes belong to each topic for `{keys}`.
- The keys of the browser, and how they avoid the search input and the keys of the
  views behind it.
- The search scorer, the snippet and highlight, and how to scroll to a heading.
- The plain-text form of a page for `G` and `F`.
- The batch order for the content and the size of each task; this spec is now size
  L (it was M).

## Open Questions

None for the user now. Choices in this draft that can be changed in review:

1. **Scope.** The whole help, with every view, general topics and four DBA guides,
   in this one spec, so 0.9.0 closes with a complete help. If that is too large,
   the fallback is: mechanism plus Administration, the SQL Workspace and the
   general topics first; the Object Browser, Monitoring, Connections, Settings and
   more guides in follow-up specs before 0.9.0 is cut.
2. **Search engine.** A small pure-Python index, no new dependency (see Research).
3. **Authoring.** The author writes the DBA notes and the guides from the code,
   the project docs and public MySQL documentation; the user reviews. Your own
   wording in a file is kept.
