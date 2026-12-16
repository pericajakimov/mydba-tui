# Help Content

The in-app help lives in `src/mydba_tui/help/<area>/<topic>.md` (spec
`.kiro/specs/_archive/0.9.0/contextual-help/`, authoring guide `docs/25-help-content-guide.md`). These rules apply to every change and every help file.

## Keep help aligned with the app

- Help must never go stale. For every change to an existing module, screen, tab,
  window, column, key, setting or behaviour, and for every new module, screen,
  tab or window, check whether its help topic is still true.
- If it is not, or there is none, update or add the topic in the same change and
  list it in the commit message `Docs:` line. If the user did not ask for it,
  propose the edit before making it.
- A new screen, tab or detail view is not done until it declares its topic id and
  has a help file.
- Do this check before proposing a commit message, as a part of the "align all
  documentation" step of `workflow.md`.
- The tests (`tests/helpsys/test_content.py`, `tests/ui/test_help_coverage.py`) fail for a
  declared topic without a file, an invalid or unused file, and a tab with no topic. They
  do not judge whether the text is still true: that check is yours.

## Structure of a topic

Three `##` sections, in this order, none empty:

1. `## What it is`: a few lines saying what the view is and what it shows ("A listing of
   all indexes on the table. It shows ..."). For a **panel** (the first page of a module)
   write more, for a person new to the tool: what the module is for, how it is organised,
   where to start (a short numbered list), what it does not do.
2. `## Using this view`: columns and fields, navigation, keys (`{keys}`), how to go back.
3. `## DBA notes`: why it matters, what to look for, how to correlate, what to do.

## Writing style

- Short and to the point. No long prose, no introductions, no repeating the
  heading in the first sentence.
- Prefer short sentences, bullets and tables (a column table for "what each column
  means") over paragraphs. One idea per bullet.
- Start with what the reader needs: what it is, what to look at, what to do.
- Use exact names (variables, status counters, `performance_schema` and `sys`
  objects, columns). Say when something depends on a version or vendor.
- Say nothing that cannot be confirmed from the code or the MySQL documentation.

## Look: easy to scan from day one

Pages are drawn as Markdown with colours, so use the formatting on purpose:

- **Bold** for the thing to notice: the key term, the warning, the action.
- `Code style` for variables, columns, statements and keys.
- Tables for columns, keys and comparisons; bullet lists for steps and tips.
- Callout lines at the start of a bullet so the eye finds them: `**Tip:**`,
  `**Watch for:**`, `**Why it matters:**`, `**Do:**`, `**Note:**`. Use the same
  words everywhere.
- Short `###` sub headings to split a long section; no heading deeper than `###`.
- Links to other topics as Markdown links and in the `related` metadata.
- No walls of text: a page section should fit on a screen or two.
- The look must work on the light and dark themes; use Markdown styles, not
  hard-coded colours in the files.
