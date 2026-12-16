# Help Content Guide

How to write and maintain the in-app help (`F1`). The help is a set of Markdown files
in `src/mydba_tui/help/`, one file per topic. No help text is written in Python.

The same rules for the AI assistant are in `.kiro/steering/help-content.md`.

---

# Where Things Are

```
src/mydba_tui/help/
  _home.md                   text above the topic list on the home page
  <area>/_area.yaml          title, order and summary of the area
  <area>/<topic>.md          one topic
```

Areas today: `getting-started`, `browser`, `monitoring`, `administration`, `workspace`,
`connections`, `guides`. The code is in `src/mydba_tui/helpsys/` (files, placeholders,
search) and `src/mydba_tui/ui/screens/help_browser.py` (the browser).

A topic id is the path without `.md`: `administration/process-list`. Letters, digits and
`-` only.

---

# The File

```markdown
---
summary: "One line for the topic list."
order: 10
keywords: [sessions, kill, slow query]
related: [administration/transactions, guides/find-blocking-transaction]
parent: administration/panel
keys: administration:processlist
---
# Process List

## What it is

...

## Using this view

...

{keys}

## DBA notes

...
```

| Front matter | Needed | Meaning |
|---|---|---|
| `summary` | yes | One line, shown in the topic list and in search results |
| `order` | yes | Whole number; the order inside the area |
| `keywords` | no | Extra words for search that the text does not contain (synonyms, error numbers) |
| `related` | no | Topic ids shown under the page as "Related topics" |
| `parent` | no | The topic shown when this one has no file; also the logical "up" |
| `keys` | no | A key map group (`ui/keymap.py` `SCREEN_SCOPES`) or scope; needed for `{keys}` |

- **Quote a value that contains `: `.** YAML reads `summary: Foo: bar` as a mistake. Write
  `summary: "Foo: bar"`.
- The first line after the front matter is `# Title`.
- A topic has exactly three `##` sections, in this order: `## What it is`,
  `## Using this view` and `## DBA notes`. Use `###` inside them. None may be empty.
- **What it is:** what the view is and what it shows, in a few lines, like an entry in a
  manual ("A listing of all indexes on the table. It shows ..."). Name the source when it
  helps (`sys.statement_analysis`). Someone who has never seen the view should know after
  this section what they are looking at.
- **Panels** (the starting page of a module: `administration/panel`, `monitoring/panel`,
  `workspace/panel`, `browser/panel`, `connections/profiles`) get a longer **What it is**
  for a person new to the tool: what the module is for, how it is organised, where to
  start (a short numbered list), and what it does not do.
- **Using this view:** what each column or field means, how to move around, its keys, how
  to go back.
- **DBA notes:** why it matters, what to look for, how to read the values, how it relates
  to other views, what to do. Name the MySQL variable or object exactly. Say when a note
  holds only for some versions or vendors. For a topic with nothing to say (a form), write
  one line that says so.
- In a guide, "What it is" is the problem the guide solves, "Using this view" is "how to do
  it in `mydba`" (steps) and "DBA notes" is the MySQL background.

---

# Placeholders

| Placeholder | Becomes |
|---|---|
| `{keys}` alone on a line | A table of the keys of the `keys` group, from the key map |
| `{keys:all}` alone on a line | Every key of the app, by area (the "All keys" topic) |

Never type a key table by hand; it goes stale. Keys that work everywhere (`F1`, `Esc`,
`F10`, `Ctrl+N`, the module keys) are not in `{keys}`; the page ends with a fixed line for
them. Any other `{word}` outside a code span or fence is an error. Write literal braces in
`` `code` ``.

You may name a key in the text (for example "`K` kills the connection"). A test checks that
every key you name (`F5`, `Ctrl+S`, a capital letter) exists in the key map. A table whose
first column is headed **Letter** lists the letters of a pop-up menu; those are not checked.

---

# Style

Short and to the point. The reader is in the middle of a task.

- Bullets and tables, not paragraphs. One idea per bullet. No introduction that repeats the
  heading.
- Start with what the reader needs: what it is, what to look at, what to do.
- Exact names: variables, status counters, `performance_schema` and `sys` objects, columns.
- Write nothing you cannot confirm from the code or the MySQL documentation.
- A section should fit on a screen or two. A test fails over 120 lines and warns over 60.

## Look

Pages are drawn in the theme's colours, so use the formatting on purpose:

- **Bold** for the thing to notice. `Code style` for variables, columns, statements and keys.
- Tables for columns, keys and comparisons.
- A callout word at the start of a bullet, from this set only:

| Word | Use it for |
|---|---|
| `**Tip:**` | A shortcut or a better way |
| `**Watch for:**` | A sign of trouble, or a risk |
| `**Why it matters:**` | The reason the view or value is important |
| `**Do:**` | An action, a step |
| `**Note:**` | A fact the reader should know |

Another bold word followed by a colon at the start of a bullet fails the test (so a typo
such as `**Tipp:**` is found).

- Short `###` headings; nothing deeper.
- Links to other topics: `[text](administration/process-list)` (a mouse click opens them;
  the keyboard way is `related`).
- No colour codes. The theme sets the colours.

---

# Adding Help for a New Screen

1. Write `help/<area>/<topic>.md` (copy a similar topic).
2. Declare the topic on the view or screen class:

```python
from mydba_tui.ui.help_topics import help_topic


@help_topic("administration/process-list", fallback="administration/panel")
class ProcessListView(LiveTableView): ...
```

   - A screen declares its **panel** topic. A view inside a tab declares the **tab** topic.
     A detail window declares its own topic.
   - A view whose topic depends on its state (the metadata tab of an object) defines
     `help_topic_id()` and declares every id it can return: `@help_topic(topics=(...))`.
   - `F1` takes the first declared view above the focused widget; with focus on a tab bar
     or outside any view it takes the screen's panel topic.
3. Run `make test`. The completeness tests fail when a declared topic has no file, when a
   file is not valid, when a file is used by no screen (outside `getting-started` and
   `guides`), and when a tab has no declared view.

---

# When You Change a Screen

Check its topic in the same change.

- [ ] Columns, fields, keys or behaviour changed: update **Using this view**.
- [ ] A new tab, window or detail view: add and declare a topic (above).
- [ ] A key changed: nothing to do in the text if it comes from `{keys}`; if you named it
      in the text, the test tells you.
- [ ] A new MySQL fact or a version difference: update **DBA notes**.
- [ ] A screen was removed or renamed: remove or rename its file, and fix `related` and
      `parent` in other files (the test finds broken ones).
- [ ] List the help files in the `Docs:` line of the commit message.

---

# How the Browser Finds and Shows a Topic

- `F1` calls `resolve_topic(screen)` (`ui/help_topics.py`) and opens `HelpBrowser`.
- A missing file falls back to the declared `fallback`, then its `parent`, then
  `<area>/panel`, then the home page, with a note saying so.
- A file that cannot be read is shown as a problem page with the file and the reason, and
  logged in `app.log`; the rest of the help keeps working.
- Files are read when help first opens in a run and again when a file changed, so an edit
  shows the next time you open help.
- Search is an in-memory index of title, summary, keywords, headings and body. A title or
  heading hit ranks above a body hit; every word must match; a word matches the start of a
  token; `"a phrase"` matches as written.
