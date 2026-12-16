# Contextual Help Design

Status: **Done 2026-12-14**; section 12 lists what changed while building. Requirements:
`.kiro/specs/_archive/0.9.0/contextual-help/requirements.md` (draft 2, approved to continue
2026-12-14). Rules for content: `.kiro/steering/help-content.md`.

## Overview

A help module with three entries (`F1` contextual, home page, search) over one set
of Markdown files. Parts, in the order of the tasks:

1. **Content model** `src/mydba_tui/helpsys/topics.py`: topic files, metadata,
   areas, reading order. Pure, no Textual import.
2. **Placeholders** `helpsys/keys.py`: fills `{keys}` and `{keys:all}` from
   `ui/keymap.py`. Pure.
3. **Search** `helpsys/search.py`: in-memory index and ranking. Pure.
4. **Topic declaration and lookup** `ui/help_topics.py`: how a view names its
   topic, how `F1` finds it from the focus, the fallback chain.
5. **The browser** `ui/screens/help_browser.py` and `ui/widgets/help_page.py`:
   full-size screen with topic tree, search, page, history, callout styling.
   Replaces `ui/widgets/help_modal.py`.
6. **Keys** (`ui/keymap.py`, footer, key reference) and **logging**.
7. **Content**: the example topics, then the batches by area.
8. **Docs**: authoring guide, key reference, the other docs of requirements 11.

Content lives next to `sql/`, as data only (no Python in it):

```
src/mydba_tui/help/
  _home.md                        text above the generated listing on the home page
  getting-started/_area.yaml      title, order, summary of the area
  getting-started/first-steps.md
  administration/_area.yaml
  administration/panel.md
  administration/process-list.md
  administration/process-list-detail.md
  guides/_area.yaml
  guides/find-blocking-transaction.md
```

## Findings that shape the design

Checked in the code on 2026-12-14 (Textual 8.2.8) unless noted.

- **`MarkdownViewer` is not used.** It owns its history and a table of contents
  tree but cannot take our topic ids, placeholders or search, and its history is
  keyed by file path. The module uses the plain `Markdown` widget inside a
  `VerticalScroll` and keeps its own history. `Markdown.update(markdown)` is
  awaitable; `table_of_contents` lists `(level, title, id)` of the headings;
  `goto_anchor(slug)` scrolls to a heading. The ids are found from the table of
  contents, so jumping to a heading by title works without slugs.
- **Markdown links are not focusable.** `Markdown` has no `can_focus`; links are
  mouse-click only (`Markdown.LinkClicked`). So every keyboard path is ours: tree,
  next/previous, history, "Related topics" list, contents list. The links in the
  text still work for the mouse: a `LinkClicked` whose href is a topic id opens
  that topic.
- **Callouts can be found after render.** The spike on 2026-12-14: every list
  item and block quote contains a `MarkdownParagraph` whose `_content.plain`
  starts with the callout word (`Tip: ...`). After `update()`, a pass over the
  paragraphs adds a CSS class (`callout-tip`, `callout-watch`, ...). CSS then
  gives the paragraph a coloured left bar and the word its colour through the
  class. The pass uses the private `_content`; it is isolated in one function
  with a fallback to bold-only if the attribute is missing (tested).
- **Letters are safe next to an input.** A focused `Input` consumes letter keys
  before bindings (checked in `keymap-review`), so the browser can use plain
  letters for its actions while the search box types normally.
- **`Ctrl+F` is free** and was kept for search on purpose (`copy-text`
  design); `slash` is a name the keymap already knows.
- **`CopyMixin`** (`ui/copying.py`) gives `G` and `F` from `copy_doc()`; the
  scope group `dialog:detail` is `("app", "dialog.close", "copy")`.
- **Keymap groups** in `SCREEN_SCOPES` (`administration:processlist`,
  `workspace`, ...) already say which keys work on which view; `{keys}` uses them.
- **PyYAML is a dependency** (settings use it), so front matter needs no new
  library.
- **Existing code to change:** `App.action_show_help` (`app.py`), the import and
  `isinstance` check in `ui/screens/workspace.py` (line about `HelpModal`),
  `tests/ui/test_help_modal.py`, the `F1` row text in the keymap and
  `docs/23-key-reference.md`.

## 1. Content model

### File shape

```markdown
---
summary: What the Process List shows and how to read it.
order: 10
keywords: [sessions, threads, kill, slow query, sleep]
related: [administration/innodb-locks, administration/transactions, guides/find-blocking-transaction]
parent: administration/panel
keys: administration:processlist
---
# Process List

## Using this view
...
{keys}

## DBA notes
...
```

- **Front matter** is YAML between two `---` lines at the top. Keys: `summary`
  (required, one line), `order` (required, integer within the area), `keywords`
  (optional list), `related` (optional list of topic ids), `parent` (optional
  fallback topic id), `keys` (optional `SCREEN_SCOPES` group for `{keys}`).
  Unknown keys are an error (a typo like `keywrods` is found by the test).
- **Title** is the first `# ` line. **Sections**: `## Using this view` and
  `## DBA notes`, exactly, in that order; both required, neither empty.
- **Topic id** is the path without extension: `administration/process-list`.
  Letters, digits and `-`; no dots.
- **`_area.yaml`**: `title`, `order`, `summary`. `help/_home.md` is optional text
  (a short "how to use help" with callouts) shown above the generated listing.
- **Area `getting-started`** holds the general topics; **`guides`** the DBA guides.

### Module `helpsys/topics.py`

```python
@dataclass(frozen=True)
class Topic:
    id: str            # "administration/process-list"
    area: str          # "administration"
    title: str
    summary: str
    order: int
    keywords: tuple[str, ...]
    related: tuple[str, ...]
    parent: str | None
    keys_scope: str | None
    body: str          # Markdown after the front matter, placeholders not yet filled
    path: Path

@dataclass(frozen=True)
class Area:
    id: str; title: str; order: int; summary: str

class HelpLibrary:
    """All topics, read from the help folder."""
    def __init__(self, root: Path | None = None) -> None   # default: package help dir
    areas: tuple[Area, ...]                 # by order
    def topic(self, topic_id: str) -> Topic | None
    def ordered(self) -> tuple[Topic, ...]  # the reading order
    def neighbours(self, topic_id) -> tuple[Topic | None, Topic | None]  # previous, next
    def position(self, topic_id) -> tuple[int, int]                       # n of N
    def fallback(self, topic_id: str) -> Topic | None  # parent chain, then area panel
```

- Reading order: areas by `order`, topics by `order`, then id. Loaded once per
  run when help first opens (`load` reads about 100 small files; measured and
  logged). The file is read again each time help is opened from `F1` **only
  when its modification time changed**, so an edited file shows after the next
  open and a restart is not even needed (a small gain over the requirement,
  almost free: one `stat` per topic when the index is built).
- Errors (missing file, bad YAML, unknown key, missing section) raise
  `HelpContentError(path, reason)`. At run time the browser shows the error
  inside the page ("Help file x.md: reason") and logs it, so one bad file never
  breaks `F1`. The tests make it a failure.
- A loader reads UTF-8 with `Path.read_text`, like `load_sql`.

## 2. Placeholders `helpsys/keys.py`

- `{keys}` alone on a line is replaced by a Markdown table `| Key | Action |` from
  `keymap.scope_rows(topic.keys_scope)`, leaving out rows of the scopes that are
  always available (`app`, `nav.exit`, `nav.back`, `module.*`) and hidden
  upper-case twins. A key is written as `reference_key` (`Ctrl+S`, `F5`). With no
  `keys` in the metadata, `{keys}` is an error.
- `{keys:all}` is replaced by the whole key list grouped by scope group
  (the `docs/23-key-reference.md` content, from `keymap.KEYMAP`), for the
  general "All keys" topic.
- `{always}` is added by the browser itself at the end of every page, not typed in
  files: one line `F1 help, Esc back, F10 exit, Ctrl+N dismiss messages, B A M W C
  modules` built from the same rows.
- Any other `{...}` outside code spans and fences is an error. Literal braces
  are written in code spans or fences (not expanded there).
- Expansion is a pure function `expand(topic, keymap_module) -> str`, so the
  text for `G` and `F` is the same string the page shows.

## 3. Search `helpsys/search.py`

```python
class HelpIndex:
    def __init__(self, library: HelpLibrary) -> None   # builds the index
    def search(self, query: str, limit: int = 30) -> list[Hit]

@dataclass(frozen=True)
class Hit:
    topic: Topic
    score: float
    heading: str | None   # the heading above the best body match
    snippet: str          # one line, the match inside it
    words: tuple[str, ...]  # the query words, for highlighting
```

- **Index:** per topic, lower-cased tokens (`\w+`, so `innodb_lock_wait_timeout`
  stays one token and its parts also match) for these fields with weights: title
  10, keywords 6, headings 5, summary 4, body 1. Body lines are kept (without
  front matter, fences markers and table rules) to build snippets.
- **Query:** words split on spaces; `"quoted text"` is a phrase. **Every** word
  (or phrase) must match somewhere in the topic; a word matches a token that
  starts with it (prefix); case-insensitive; no regular expressions. Score is the
  sum over words of the best field weight, plus 1 per extra body occurrence up to
  3, plus 5 when all words are in the title. Ties by reading order.
- **Snippet:** the first body line (or the summary) holding the first word,
  trimmed to 70 characters around the match.
- **Speed:** built on first use in a run from the loaded library; the target is
  under 200 ms for 100 topics (measured, `app.log` INFO `Help index built
  topics=N ms=M`). Search runs on the UI thread because it is in memory and takes
  milliseconds (no worker; no query is sent). It runs after a 120 ms pause in
  typing (`set_timer`) so fast typing does not run it per key.
- The index is rebuilt when the library reloads a changed file.

## 4. Topic declaration and lookup `ui/help_topics.py`

### Declaring a topic

A view declares its topic with a decorator that also registers it:

```python
@help_topic("administration/process-list", fallback="administration/panel")
class ProcessListView(CopyMixin, Vertical): ...


@help_topic("administration/panel")  # a screen: the panel
class AdministrationScreen(...): ...
```

For a view whose topic depends on state (the Object Browser tab for an object
type, a Performance breakdown modal with sub tabs) the class defines
`help_topic_id(self) -> str | None` instead, and registers the **set** of ids it
can return: `@help_topic(topics=("browser/table-columns", "browser/table-indexes", ...))`.

- The decorator stores the ids in a module-level registry, so the tests know
  **every declared topic** after importing the UI modules (`pkgutil.walk_packages`
  over `mydba_tui.ui`). No second list exists to forget.
- No help text and no logic is in the decorator.

### Finding the topic from the focus

`resolve_topic(screen) -> str` in `ui/help_topics.py`:

1. If the screen itself is a detail modal (declares a topic and is a
   `ModalScreen`), use its topic (`help_topic_id()` when defined, which follows
   its current sub tab).
2. Else walk from `screen.focused` up through its parents; the **first widget that
   is a declared view** gives the topic. Focus on the tab bar, the screen title or
   a widget outside any declared view finds no view and falls to step 3. That is
   exactly "no sub tab focused: the panel; focus inside a sub tab: that tab".
3. Else the screen's own declared topic (the panel).
4. Else `getting-started/first-steps`.

When the resolved id has no file, `HelpLibrary.fallback` follows `parent` in the
front matter, then the decorator's `fallback`, then `<area>/panel`, then the home
page; the page shows a **Note:** line "This part has no help of its own yet. Showing
<title>." (fixed words in code).

`focus_path()` of the old modal is removed.

### Opening

`App.action_show_help`:

- if the screen is `HelpBrowser`, dismiss it (`F1` closes);
- else `push_screen(HelpBrowser(open_topic=resolve_topic(screen)))`.

`HelpBrowser` is a `Screen` (full size), not a modal, so the app screen below keeps
its state and focus; on close the previous screen is shown as it was and focus is
restored by Textual. The Workspace's "opening this screen's own dialogs is not
leaving" check (`workspace.py`) is changed from `HelpModal` to `HelpBrowser`.
Help works on every screen including the Home screen and Connection Profiles
(they declare `getting-started/...` and `connections/...` topics).

## 5. The browser

### Layout

```
+ Help: Administration > Process List                      3 of 41 ----------+
| Search help (Ctrl+F)   |  # Process List                                    |
|------------------------|  What it shows ...                                 |
| v Getting started      |  ## Using this view                                |
|     First steps        |   ...                                              |
| v Administration       |  ## DBA notes                                      |
|     Panel              |   ...                                              |
|   > Process List       |  Related topics                                    |
|     Connections        |   > InnoDB Locks   > Transactions                  |
| > Guides               |                                                    |
+ N next  P previous  [ back  ] forward  H home  L list  / search  Esc close --+
```

- **Left pane (`#help-nav`, width 34):** the search `Input` on top; under it either
  the **topic `Tree`** (areas as branches, topics as leaves; the open topic is
  selected and its area expanded) or, while a query is typed, the **results
  `OptionList`** (title, area, snippet). `Esc` in the box clears it and returns to
  the tree.
- **Right pane (`#help-page`):** a title bar (`Static`: area, title, "n of N"), a
  `VerticalScroll` with the `Markdown` widget, a **"On this page"** strip (the page's
  `##`/`###` headings as an `OptionList` that opens with `C`), and a **Related
  topics** `OptionList` at the end of the page.
- **Home page:** the right pane shows `_home.md` followed by a generated listing
  of all areas, each with its topics as `**Title** summary` lines (built as
  Markdown with topic links for the mouse). It is shown when help opens without a
  topic, with `H`, and when the contextual topic cannot be found at all.
- **Narrow terminal** (under 100 columns): `#help-nav` is hidden; `L` shows it as
  the full screen and `Enter` on a topic hides it again. At 100 columns or more
  `L` moves focus between the list and the page.
- **Focus:** on open, the page (so the arrows scroll). `Tab` cycles
  search, tree or results, page.

### Keys (to be added to `ui/keymap.py` as scope group `help`)

| Key | Action |
|---|---|
| `Ctrl+F`, `/` | Focus the search box (`/` only when the box is not focused) |
| `N` | Next topic in the reading order |
| `P` | Previous topic |
| `[` | Back in history |
| `]` | Forward in history |
| `H` | Home page |
| `L` | Topic list (focus it; on a narrow terminal show it) |
| `C` | "On this page": jump to a heading of the open page |
| `R` | Related topics: focus the list at the end of the page |
| `M` | Next search match on the page (while a search is active) |
| `G`, `F` | Copy and save the page (`copy` scope) |
| `F1`, `Esc` | Close help |
| `Enter` | Open the topic or result under the cursor |

Notes: no `Ctrl+Shift`, `Alt` or `Shift+F` keys. Letters work in both cases (the
keymap builds the twin). In the search box letters type. The module keys (`B A M W
C`) do not apply in help: the `help` group does not include the `module.*` scopes,
so `M` here can mean "match" and `C` "contents". The keymap test (no two rows with
the same key in one group) and the footer cover the group `help`.

The footer is the shared `KeyFooter` with the `help` group; `F1` first. Keys
`G` and `F` are inactive while the results list has focus (they say so).

### The page widget `ui/widgets/help_page.py`

- `HelpPage(Vertical)` owns the `Markdown`. `async show(topic, words=())`:
  expands the placeholders (§2), appends `{always}`, calls `await md.update(text)`,
  then runs `style_callouts()`, then (when `words` is not empty) `highlight(words)`
  and scrolls to the first heading or match.
- **`style_callouts()`** walks `MarkdownParagraph` widgets; when the plain text
  starts with one of `Tip:`, `Watch for:`, `Why it matters:`, `Do:`, `Note:` it
  adds the class `callout-tip`, `callout-watch`, `callout-why`, `callout-do`,
  `callout-note`. If `_content` is not there, it does nothing (bold remains).
- **CSS** (theme variables only, no colour codes): headings `$accent` for `h1`,
  `$primary` for `h2`, `$secondary` for `h3`; `strong` default bold; code spans
  `$text-accent` on `$boost`; tables with a `$primary` header row; links
  `$accent` underlined; callouts a 1-cell left border and a tint of
  `$success` (Tip, Do), `$warning` (Watch for), `$primary` (Why it matters),
  `$secondary` (Note). Checked on the light and a dark theme with a
  screenshot test (SVG export, structure only) and by the user.
- **Search highlight.** While a search is active, `highlight(words)` runs over
  `MarkdownParagraph` and heading blocks and wraps matches with a style through
  `Content.stylize` on `_content` (same private use as callouts, same fallback:
  no highlight, the page still scrolls to the heading). `M` scrolls to the next
  block that has a match (`scroll_visible`). To start the match count, a
  `Static` line "match 2 of 7" in the title bar is updated.
- **Links.** `on_markdown_link_clicked`: an `href` that is a known topic id opens
  it (adds history); an `http(s)` link is shown as text only (`open_links=False`,
  no browser is opened from a TUI on a server).
- **Scroll to a heading:** by title, using `table_of_contents`, then
  `scroll_visible(top=True)` on the heading widget.

### History

`list[HistoryEntry(topic_id, heading|None, words)]` with an index; `[` and `]`
move it; a new open truncates the forward part (like a browser); size limit 50.
In memory, per `HelpBrowser` instance; `F1` always starts a new instance at the
contextual topic (requirement 3). `H` opens the home page and adds it to history
as the pseudo topic `""`.

### Copy and save

`HelpBrowser` mixes in `CopyMixin`. `copy_doc()` returns
`CopyDoc(text=<the expanded Markdown of the open page, without front matter>,
kind="info", label="Help: <title>")`. The text is Markdown source: readable as
plain text, tables stay as pipe tables. With the results list focused,
`copy_missing()` says "Open a topic first." Home page: the listing as text.

### Logging (`logging/actions.py`, INFO unless noted)

`Help open topic=<id> via=<f1|home|search|next|...> fallback=<id|none>`;
`Help index built topics=N ms=M`; `Help search q_len=N hits=H ms=M` (DEBUG; the
query text is not logged, only its length); `Help content error file=<path>
reason=<text>` (WARNING). No topic text is logged.

## 6. Where the words and styles are the app's, and where they are the content's

- **In code (fixed words):** the title bar and hint texts, the "no help of its own
  yet" note, "No topic matches <words>", the key table column headers, the callout
  word list, `{always}` line.
- **In files:** every other word the reader sees.

## 7. Tests (`tests/helpsys/`, `tests/ui/test_help_browser.py`)

- **Model:** parse a good file; every error (no title, missing section, empty
  section, unknown front matter key, bad `order`, a `related` id that does not
  exist, a file in no area); order, neighbours, position, fallback chain.
- **Placeholders:** `{keys}` for a group is the keymap rows without the always
  scopes; an unknown placeholder fails; braces in a code span stay.
- **Search:** title hit above body hit; all words required; prefix; phrase;
  keywords match; no hit; snippet; index time for 100 generated topics under
  200 ms (generous limit, not a flaky benchmark: 1 s in the test).
- **Completeness (real content):** every id in the registry has a file; every file
  is referenced by the registry, an area page or `related`/`parent` chain
  (orphans fail); every `related` and `parent` exists; callout words are from the
  fixed set (`**Tipp:**` fails); hand-typed key names in a file (a `Ctrl+X`,
  `F5` pattern in prose outside code spans of the `{keys}` table) exist in the
  keymap; sections are not longer than 60 lines (warning level in the report, a
  failure above 120).
- **UI (`run_test`, no async plugin):** `F1` on each screen opens `HelpBrowser`
  at the declared topic; focus on the tab bar gives the panel; focus in a sub tab
  gives the tab; a detail modal gives its topic; a missing file falls back and
  shows the note; `N`, `P`, `[`, `]`, `H`; typing in the search box does not
  trigger a key action (type `nbp`); `Ctrl+F` and `/`; results open a topic;
  `F1` and `Esc` close and restore focus; `G` and `F` build the right `CopyDoc`;
  callout classes are on a test page; a bad file shows the error in the page.
- The old `tests/ui/test_help_modal.py` is replaced.

## 8. Content plan (batches, each one task)

1. **Mechanism examples** (written with the browser, in the final style): three
   topics: `administration/process-list`, `administration/panel`,
   `guides/find-blocking-transaction`. The user judges the look and the length
   before any batch starts.
2. **General** (`getting-started`): first steps, modules and navigation, all keys
   (`{keys:all}`), clipboard and terminals, connections and sessions, messages
   and errors, settings and files.
3. **Administration** panel and all sub tabs; detail views.
4. **SQL Workspace**; **Monitoring**; **Object Browser** (per object type);
   **Connections and Settings**.
5. **Guides**: the four DBA guides, written after the views so they can link to them.
6. A last pass: `related` links, keywords, a read of every page for length and tone
   against `.kiro/steering/help-content.md`.

Each batch ends with the completeness test green and a list of the topics for the
user to read.

## 9. Docs to change when done

`docs/23-key-reference.md` (the `F1` row and a `Help` section from the `help` group),
`docs/04-navigation.md`, `docs/18-developer-guide.md` and `CONTRIBUTING.md` (link to
the guide), `docs/16-coding-standards.md` (a new screen declares a help topic),
`docs/14-packaging.md` (package data), new `docs/25-help-content-guide.md`,
`docs/02-architecture.md` (the `helpsys` package), `docs/21-project-status.md`,
`README.md`, `ROADMAP.md`, `CHANGELOG.md`, decision log (one entry: help module,
Markdown files, own browser, pure Python search), `pyproject.toml` package-data
(`help/**/*.md`, `help/**/*.yaml`).

## 10. Risks and how the first task checks them

| Risk | Check in task 1 (spike inside the real browser) | If it fails |
|---|---|---|
| Private `_content` is needed for callout colours and highlight | Works in Textual 8.2.8 (spike done); pinned by tests that fail on a Textual upgrade | Bold-only callouts and heading-only jumps; no breakage |
| `Markdown.update()` of a long page is slow | Time a 300-line page; log `Help page shown ms` | Split very long topics (the length test already pushes that) |
| Letter keys act while the list or results have focus | UI test types `nbp` in the box and with the list focused | Move the action to `Ctrl+` form for that key only |
| Narrow terminal layout | Test at 80 and 120 columns | Single pane with `L` toggle (already the plan) |
| A view can be focused in a part the lookup does not know | The UI test visits every declared view and checks `resolve_topic` | Add the declaration; the completeness test prevents a silent gap |

## 11. Decisions to record (decision log, MDBA-0035 proposed)

- Help content is Markdown files in the package, one per topic, with YAML front
  matter; no help text in Python.
- Own browser on `Markdown`, not `MarkdownViewer`; keyboard paths do not depend
  on links.
- Search is a pure-Python in-memory index; no new dependency.
- A view declares its topic with a decorator; the tests use the registry.
- Help never goes stale: the rule is in `.kiro/steering/help-content.md`, the guide
  and the completeness test.

## 12. Changes made while building (202## 12. Changes made while building (202## 12. Changes made while building (2a single scope
  (`keys: administration` for the Administration panel, which has no group). Menu letters
  (`F2`, `F6`) are listed in tables headed `Letter`; the key-name test skips those.
- **Front matter.** A bare number in a word list (`1213`) counts as a word. A value that
  contains `: ` must be quoted; the error says so.
- **One drill-down topic.** The Performance drill-down window has one topic
  (`administration/performance-breakdown`) with a table of breakdowns per parent grid, not
  one topic per sub tab (the breakdowns are thin and repeat). The requirement "the topic
  follows the current sub tab" is therefore met only for the Object Browser tabs.
- **Object Browser topics.** Dependencies and DDL are one topic each for every object type;
  view, routine, trigger and event have one topic that covers their General tab (and
  Columns or Parameters). The tabs of the five metadata widgets map tab id to topic with
  `_MetadataTabsHelp.help_topic_id()`.
- **Menus.** `ActionMenu` takes a `help_topic_name`; the Workspace passes
  `workspace/more-actions-menu` or `workspace/explain-menu`. The results area is a small
  `ResultsPanel` class so it can declare `workspace/results`.
- **First screen.** The app opens on Connection Profiles, so `F1` there opens
  `connections/profiles`; the Home screen declares `getting-started/first-steps`, as does
  the default for any screen or dialog with no declaration.
- **Always line.** The fixed last line of every page lists `F1`, `Esc`, `F10`, `Ctrl+N` and
  the module keys, even though the module keys do not work inside help (it describes the
  app, not the help screen).
- **No settings topic.** The Settings screen is a placeholder (module key `S` is reserved),
  so it has no topic yet.
- **Registry.** The registry stores `module.Class` names; the completeness tests look only
  at classes whose module starts with `mydba_tui`, so test classes do not count.
- **Tests added:** `tests/helpsys/` (topics, keys, search, content), `tests/ui/test_help_topics.py`,
  `test_help_page.py`, `test_help_browser.py`, `test_help_contextual.py`,
  `test_help_coverage.py`.
- **A big modal, not a full screen** (user request after the first look). `HelpBrowser` is
  a `ModalScreen`: a window of 92% of the terminal over the dimmed app, which stays
  visible behind it. The narrow layout follows the window width (92% of the terminal),
  not the terminal width. Focus returns to where it was, as with any modal.
- **A third section, `## What it is`** (user request after the first look). Every topic
  now has three sections: `What it is` (a short description of the view and what it shows),
  `Using this view`, `DBA notes`. The panels (`administration/panel`, `monitoring/panel`,
  `workspace/panel`, `browser/panel`, `connections/profiles`, and `first-steps`) have a
  longer `What it is` for a person new to the tool: purpose, organisation, where to start.
  `SECTIONS` in `helpsys/topics.py` has the three names; the test and the loader enforce
  them. Requirement 5 ("two sections") is amended accordingly.
