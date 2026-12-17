# Key Reference

Every key `mydba` uses, what it does, and where it comes from. **Ours** means
the app binds the key; **Textual** means the user interface library handles it
and the app only documents it.

This document is checked by a test (`tests/ui/test_key_reference.py`) against the
key table in `src/mydba_tui/ui/keymap.py` and against the keys of the installed
Textual version. A key that is bound but missing here, or listed here but not
bound, fails the test. New keys are added in `ui/keymap.py` first, then here.

---

# How to Read This

- **Letters work in both cases.** `K` and `k` do the same thing, so Caps Lock
  never changes what a key does. The tables write letters in upper case.
- **Function keys.** On a Mac laptop the function keys need `fn` unless the
  system setting "Use F1, F2, etc. keys as standard function keys" is on. Some
  Linux terminals keep `F1` (help) or `F10` (menu bar) for themselves; turn that
  off in the terminal's settings if `mydba` does not receive them.
- **Why no `Ctrl+Shift+` keys, `Alt+` keys or `Ctrl+Tab`.** Many terminals never
  send them to the program, so `mydba` does not rely on them. The few
  `Ctrl+Shift+` and `Alt+` keys in the Textual tables below come from Textual
  and may not reach `mydba` in every terminal.
- **Standard keys keep their usual meaning.** `Ctrl+Z`, `Ctrl+C`, `Tab`, arrows,
  `Home`, `End` and the like are never taken for something else. `Ctrl+A` is
  "select all" in the SQL editor.
- **Copy and paste.** `Ctrl+C` copies the selected text and `Ctrl+V` pastes what
  was copied inside `mydba`. Text copied from another program is pasted with the
  terminal's own paste (`Cmd+V` on a Mac, `Ctrl+Shift+V` in most Linux
  terminals), which always works.
- **The footer** at the bottom of every screen shows the keys that work now, on
  up to two lines. `F1` is always first. On a very narrow terminal the least
  important keys are left out of the footer; they still work and are listed here.
- **Modules.** The module keys (`B A M W C`) jump between the main parts of the
  app from any module. Your work in a module you leave (the editor text, the
  results, a running statement) stays as it was.

---

# Keys on Every Screen

<!-- scope: app -->

| Key | What it does | Source |
|---|---|---|
| `F1` | Help for the current screen and the part that has focus: opens the help browser at the topic for what you are looking at. `F1` or `Esc` closes it. Keys of the browser are in "Help Browser" below. | Ours |
| `Ctrl+N` | Dismiss all messages on screen. Shown in the footer only while there are messages. Works on every screen, also inside the SQL editor. | Ours |

<!-- scope: nav.back nav.exit -->

| Key | What it does | Source |
|---|---|---|
| `Esc` | Back to the previous screen. In the Workspace it first closes the autocomplete popup. In a dialog it closes the dialog without acting. | Ours |
| `F10` | Exit the application. | Ours |

<!-- textual: global -->

| Key | What it does | Source |
|---|---|---|
| `Tab` | Move focus to the next part of the screen. In the SQL editor `Tab` indents (or accepts an autocomplete suggestion) and `F4` moves focus. | Textual |
| `Shift+Tab` | Move focus to the previous part of the screen. | Textual |
| `Ctrl+C`, `Cmd+C` | Copy the selected text. This never cancels anything; `F9` cancels a running statement. | Textual |
| `Ctrl+Q` | Quit the application (hidden; `F10` is the normal key). | Textual |
| `Ctrl+P` | Command palette. Today it offers the colour themes (the active one is marked) and Textual's own commands. Shown last in the footer. | Textual |

---

# Moving Between Modules

The same letter goes to the same module from every module. The key of the
module you are in does nothing. They work on the Object Browser, Administration
and Monitoring. The SQL Workspace types letters into the editor, so it has the
same targets in its `F2` menu (`Go to`).

<!-- scope: module.browser module.administration module.monitoring module.workspace module.connections module.settings -->

| Key | What it does | Source |
|---|---|---|
| `B` | Go to the Object Browser. | Ours |
| `A` | Go to Administration. | Ours |
| `M` | Go to Monitoring. | Ours |
| `W` | Go to the SQL Workspace. | Ours |
| `C` | Go to Connections (the connection profiles). | Ours |
| `S` | Reserved for the Settings module. Not used yet. | Ours |

`Esc` from a module goes to the Object Browser in one step, whichever module you
reached it from. The exception is the Workspace opened with `T` ("To
Workspace") from a Process List, Transactions or similar row: `Esc` returns to
that tab.

---

# SQL Workspace

The editor is on top, the results below. Every function key works whichever part
has focus. `F3`, `F5` and `F6` act on the selected text, or on the whole editor
when nothing is selected.

<!-- scope: workspace -->

| Key | What it does | Source |
|---|---|---|
| `F2` | More actions menu (see below). | Ours |
| `F3` | Format the SQL. | Ours |
| `F4` | Switch focus between the editor and the results. In a full-screen view it restores the split and focuses the other part. | Ours |
| `F5` | Run the SQL. | Ours |
| `F6` | Explain menu: tree, JSON or analyze (see below). | Ours |
| `F7` | Editor full screen (the results are hidden). Press again to restore. | Ours |
| `F8` | Results full screen (the editor is hidden). Press again to restore. | Ours |
| `F9` | Cancel the running statement. | Ours |
| `F10` | Exit the application. | Ours |
| `Ctrl+S` | Save the editor contents to a SQL file. Always the SQL, whichever part has focus. | Ours |
| `Ctrl+G` | Copy the SQL (the selection, or all of it). Only in the editor, where `G` types a letter; on the results use `G`. | Ours |
| `Ctrl+O` | Open a SQL file into the editor. | Ours |
| `Esc` | Back to the Object Browser (first closes the autocomplete popup). | Ours |

**Full-screen views.** `F7` and `F8` hide the other part; nothing is lost (the
text, its undo history and the results stay). From one full-screen view, the
other key goes straight to the other view. While the editor is full screen,
`F5` still runs the editor text and the results are ready when you press `F8`; a
message tells you when a statement has finished. `F4` returns to the split.

**The `F2` menu.** Press a letter, or `Up` / `Down` and `Enter`; `Esc` closes.

| Letter | Action |
|---|---|
| `E` | Export the last result |
| `D` | Direct export (stream the query output to a file) |
| `Y` | Copy: "Copy results" when the results panel had focus, "Copy SQL" when the editor had (the selection, or all the text) |
| `F` | Save the same text to a file |
| `L` | Clear the results |
| `R` | Cycle the row display limit (the menu shows the current one) |
| `G` | Save the session log |
| `X` | Reconnect (a fresh session; asks no question, but is refused while a statement runs) |
| `B` `A` `M` `C` | Go to the Object Browser, Administration, Monitoring, Connections |

**The `F6` menu.** `T` EXPLAIN (tree), `J` EXPLAIN FORMAT=JSON, `A` EXPLAIN
ANALYZE; `Enter` takes the highlighted one (the tree), `Esc` closes.

The results area is a scrollable panel: when it has focus, the scroll keys
below work in it.

---

# The SQL Editor

The editor behaves like a normal text editor. These are the keys it adds to
Textual's.

<!-- scope: editor -->

| Key | What it does | Source |
|---|---|---|
| `Ctrl+A` | Select all the text in the editor. | Ours |

`Home` and `End` go to the start and end of the line. `Tab` inserts indentation;
while the autocomplete popup is open, `Tab` and `Enter` accept the highlighted
suggestion, `Up` and `Down` move in the list and `Esc` closes it. Cut with no
selection cuts the whole line; copy with no selection does nothing. Undo and redo
cover typing, paste, cut, delete, Format, loading a file and a query sent from
another screen; Format and a file load each undo in one step.

Textual's `F6` and `F7` (select line, select all) are switched off in the
editor, so the function keys belong to the screens.

<!-- textual: editor -->

| Key | What it does | Source |
|---|---|---|
| `Up` | Cursor up | Textual |
| `Down` | Cursor down | Textual |
| `Left` | Cursor left | Textual |
| `Right` | Cursor right | Textual |
| `Ctrl+Left` | Cursor one word left | Textual |
| `Ctrl+Right` | Cursor one word right | Textual |
| `Home` | Cursor to the start of the line | Textual |
| `End`, `Ctrl+E` | Cursor to the end of the line | Textual |
| `PgUp` | Cursor one page up | Textual |
| `PgDn` | Cursor one page down | Textual |
| `Shift+Up` | Select up | Textual |
| `Shift+Down` | Select down | Textual |
| `Shift+Left` | Select left | Textual |
| `Shift+Right` | Select right | Textual |
| `Shift+Home` | Select to the start of the line | Textual |
| `Shift+End` | Select to the end of the line | Textual |
| `Ctrl+Shift+Left` | Select one word left | Textual |
| `Ctrl+Shift+Right` | Select one word right | Textual |
| `Backspace` | Delete the character left | Textual |
| `Delete`, `Ctrl+D` | Delete the character right | Textual |
| `Ctrl+W`, `Ctrl+Backspace`, `Alt+Backspace` | Delete the word left | Textual |
| `Alt+Delete` | Delete the word right | Textual |
| `Ctrl+U`, `Cmd+Backspace` | Delete to the start of the line | Textual |
| `Ctrl+K` | Delete to the end of the line | Textual |
| `Ctrl+Shift+K` | Delete the whole line | Textual |
| `Ctrl+X`, `Cmd+X` | Cut the selection (or the line when nothing is selected) | Textual |
| `Ctrl+C`, `Cmd+C` | Copy the selection | Textual |
| `Ctrl+V` | Paste (what was copied inside `mydba`; use the terminal's paste for other text) | Textual |
| `Ctrl+Z`, `Cmd+Z` | Undo | Textual |
| `Ctrl+Y`, `Cmd+Y` | Redo | Textual |

---

# Object Browser

The tree is on the left, the details on the right.

<!-- scope: browser -->

| Key | What it does | Source |
|---|---|---|
| `R` | Reload the schema list and the dependency graph. | Ours |
| `X` | Reconnect to the current profile (asks first while your SQL session is alive). | Ours |
| `F4` | Switch focus between the tree and the details. | Ours |

`A`, `M`, `W` and `C` are the module keys above (`B` is this screen).
`Enter` opens the selected object, `Space` expands or collapses a node, and the
detail tabs (General, Columns, ...) are switched with `Left` / `Right` while the
tab bar has focus.

<!-- textual: tree -->

| Key | What it does | Source |
|---|---|---|
| `Up` | Cursor up | Textual |
| `Down` | Cursor down | Textual |
| `Enter` | Select the node | Textual |
| `Space` | Expand or collapse the node | Textual |
| `Shift+Space` | Expand or collapse all | Textual |
| `Shift+Left` | Cursor to the parent | Textual |
| `Shift+Right` | Cursor to the next ancestor | Textual |
| `Shift+Up` | Cursor to the previous sibling | Textual |
| `Shift+Down` | Cursor to the next sibling | Textual |

---

# Administration

The tabs are Process List, Connections, Transactions, InnoDB Locks, Metadata
Locks, InnoDB Status, Users, Variables, Status, Replication and Performance (with
its own sub-tabs). Switch tabs with `Left` / `Right` while the tab bar has focus
(`Tab` moves between the tab bar and the content). The module keys `B`, `M`,
`W` and `C` work here (`A` is this screen).

<!-- scope: administration -->

| Key | What it does | Source |
|---|---|---|
| `X` | Reconnect to the current profile. | Ours |

**Grids** (Process List, Connections, Transactions, Locks, Users, Variables,
Status, Performance):

<!-- scope: admin.table -->

| Key | What it does | Source |
|---|---|---|
| `R` | Reload the data of the tab. | Ours |
| `/` | Filter the rows. `Enter` keeps the filter, `Esc` clears it. | Ours |

Live tabs also have:

<!-- scope: admin.live -->

| Key | What it does | Source |
|---|---|---|
| `L` | Turn live refresh on or off. | Ours |
| `I` | Cycle the refresh interval. | Ours |

**Process List:**

<!-- scope: admin.processlist -->

| Key | What it does | Source |
|---|---|---|
| `H` | Hide or show sleeping sessions. | Ours |
| `K` | Kill the selected connection (asks first). | Ours |
| `Q` | Kill the running query of the selected session and keep the connection (asks first). | Ours |
| `T` | Send the selected session's query to the SQL Workspace. | Ours |

**Transactions:**

<!-- scope: admin.transactions -->

| Key | What it does | Source |
|---|---|---|
| `K` | Kill the connection that holds the selected transaction (asks first). | Ours |
| `T` | Send the selected transaction's query to the SQL Workspace. | Ours |

**InnoDB Locks and Metadata Locks:**

<!-- scope: admin.locks -->

| Key | What it does | Source |
|---|---|---|
| `K` | Kill the blocking connection of the selected wait (asks first). | Ours |

**Replication and InnoDB Status** (panes, not grids; Replication has sub tabs, General and one per channel, and the keys work from any of them):

<!-- scope: admin.pane -->

| Key | What it does | Source |
|---|---|---|
| `R` | Reload the data of the tab. | Ours |
| `L` | Turn live refresh on or off. | Ours |
| `I` | Cycle the refresh interval. | Ours |

<!-- scope: admin.innodb -->

| Key | What it does | Source |
|---|---|---|
| `D`, `Enter` | Show the latest detected deadlock in full. | Ours |
| `T` | Send the deadlock's statements to the SQL Workspace. | Ours |

**Performance, Top Queries:**

<!-- scope: admin.topqueries -->

| Key | What it does | Source |
|---|---|---|
| `T` | Send the selected statement to the SQL Workspace. | Ours |

Grids use Textual's table keys:

<!-- textual: grid -->

| Key | What it does | Source |
|---|---|---|
| `Up` | Cursor up | Textual |
| `Down` | Cursor down | Textual |
| `Left` | Cursor left | Textual |
| `Right` | Cursor right | Textual |
| `PgUp` | Page up | Textual |
| `PgDn` | Page down | Textual |
| `Home` | First column (home) | Textual |
| `End` | Last column (end) | Textual |
| `Ctrl+Home` | Top of the table | Textual |
| `Ctrl+End` | Bottom of the table | Textual |
| `Enter` | Open the detail view of the selected row | Textual |

The tab bars use:

<!-- textual: tabs -->

| Key | What it does | Source |
|---|---|---|
| `Left` | Previous tab | Textual |
| `Right` | Next tab | Textual |

---

# Monitoring

The tabs are Overview, InnoDB, Throughput and Locks. The module
keys `B`, `A`, `W` and `C` work here (`M` is this screen).

<!-- scope: monitoring -->

| Key | What it does | Source |
|---|---|---|
| `R` | Reload the data of the tab. | Ours |
| `L` | Turn live refresh on or off. | Ours |
| `I` | Cycle the refresh interval. | Ours |
| `X` | Reconnect to the current profile. | Ours |

---

# Connections and Groups

The profile list opens with `C` (before connecting, from the home screen; later
from any module). `Enter` connects to the selected profile; `Up` / `Down` move.

<!-- scope: home -->

| Key | What it does | Source |
|---|---|---|
| `C` | Open the connection profiles (home screen). | Ours |

<!-- scope: profiles -->

| Key | What it does | Source |
|---|---|---|
| `A` | Add a profile. | Ours |
| `E` | Edit the selected profile. | Ours |
| `D` | Delete the selected profile (asks first). | Ours |
| `C` | Copy the selected profile. | Ours |
| `G` | Manage the groups (opens the Groups screen). | Ours |

<!-- scope: groups -->

| Key | What it does | Source |
|---|---|---|
| `A` | Add a group. | Ours |
| `E` | Edit the selected group. | Ours |
| `D` | Delete the selected group (asks first). | Ours |
| `Shift+Up` | Move the selected group up. | Ours |
| `Shift+Down` | Move the selected group down. | Ours |

---

# Copying

`G` copies what you see, with no mouse. It works on the Object Browser tabs,
every Administration tab, the detail views that open with `Enter`, and, in the
SQL Workspace, the results. `F` saves the same text to a file.

<!-- scope: copy -->

| Key | What it does | Source |
|---|---|---|
| `G` | Copy to the clipboard: the selected row of a grid, or the whole tab or detail view. | Ours |
| `F` | Save the same text to a file (a file dialog opens with a proposed name). | Ours |

- **What is copied.** A view about SQL (Process List, Transactions, locks, grants,
  a DDL) gives the statements, closed with `;`, with the other details above them
  as `-- ` comments, so the text can be pasted into the SQL Workspace and run.
  A view that only informs (Replication, InnoDB Status, Variables, Status, info
  tabs) gives plain text, with no comments. Tables are copied as they are shown,
  in the `result_format` of `settings.yaml`. A grid copies its selected row; to
  get a whole grid, use Export.
- **While data is still loading** (a statement history, grants), `G` waits for it,
  then copies. A second `G` cancels the wait.
- **In the SQL Workspace** the editor types letters, so there `Ctrl+G` copies the SQL
  (the selection, or all of it) and `Ctrl+S` saves it to a file (`Ctrl+S` works from
  every part). With the results panel focused, `G` copies the results and `F` saves
  them to a file; `Ctrl+G` does nothing there, and `G` and `F` type letters while the
  editor has focus. The `F2` menu has the same actions ("Copy results" or "Copy SQL"
  and the save, by where the focus was). `Ctrl+A`, `Ctrl+C` in the editor works as in
  any editor.
- **The message.** Green: copied. Warning: the text is only in `mydba`'s own
  clipboard (`Ctrl+V` pastes it inside `mydba`) because the terminal is known not
  to take a copy from the app, `tmux` cannot pass it on, or the text is too large;
  the message names `F` as the way out. "Sent to the terminal" means the app sent
  it and cannot tell whether the terminal took it: no terminal answers.
- **Where it goes: the `clipboard` setting** in `settings.yaml`:

| Value | What it does | Use it when |
|---|---|---|
| `auto` (default) | Keeps the text in `mydba`'s own clipboard, sends it to the terminal with OSC 52 (the terminal sets the clipboard of the machine it runs on, also when `mydba` runs on a server over ssh or AWS SSM), and writes it with a local tool when one works (`pbcopy` on macOS; `wl-copy`, `xclip` or `xsel` on a Linux desktop with a display). | Almost always. |
| `osc52` | Own clipboard and OSC 52 only. Says that your terminal accepts OSC 52, so the message is green without any check. | You work over ssh or SSM, your terminal accepts OSC 52, and `auto` shows the warning by mistake. |
| `local` | Own clipboard and the local tool only; no escape sequence is sent. | `mydba` runs on your machine in a terminal that ignores OSC 52 (macOS Terminal, GNOME Terminal). |
| `off` | Own clipboard only; nothing leaves `mydba`. | A program on a server must not write to your clipboard. |

- **A server has no clipboard of its own.** A tooling server reached over ssh or
  SSM has no display, so `xclip`, `xsel` and `wl-copy` cannot work there and are
  not tried. Only OSC 52, carried back through your terminal, reaches your
  machine. Over `ssh -X` (a forwarded display) the local tools work as on a
  desktop.
- **How the app judges the terminal.** From the environment: `TERM_PROGRAM`,
  `VTE_VERSION`, `WT_SESSION`, `KITTY_WINDOW_ID`, `LC_TERMINAL` and the like.
  Over ssh or SSM most of these never reach the server, so the answer is often
  "unknown". It also reads the `tmux` options when it runs in `tmux`.
- **OSC 52 by terminal.** From public sources, not yet tested here (the terminal
  test round, `docs/terminal-test-plan.md`, fills in what was tested):

| Terminal | Accepts a copy from the app |
|---|---|
| iTerm2 (macOS) | Yes, when "Applications in terminal may access clipboard" is on |
| macOS Terminal | No (use `clipboard: local` when `mydba` runs on the Mac; against a server use `F` or `Ctrl+V` in the Workspace) |
| kitty, Alacritty, WezTerm | Yes |
| Windows Terminal | Yes |
| GNOME Terminal and other VTE terminals | No (from documentation; check your version) |
| Konsole, xfce4-terminal, VS Code terminal | Not known |
| `tmux` | Only with `set -g set-clipboard on`, or `set -g allow-passthrough on` (then the app also sends a wrapped sequence). The `tmux` default does not pass a program's copy on |
| `screen` | Not wrapped by `mydba`; not tested |

- **Last resort.** Whatever the terminal does, the text is in `mydba`'s clipboard:
  open the SQL Workspace, press `Ctrl+V` in the editor, and save with `Ctrl+S`; or
  press `F` to write the file directly.
- **Size.** Text over 74,000 bytes is not sent as OSC 52 (some terminals ignore
  or cut a longer one). It stays in `mydba`'s clipboard and local tools get it;
  use `F` for the rest.

---

# Help Browser

`F1` opens the help browser on every screen, at the topic for the part of the screen
that has focus (the panel when no sub tab has focus, the sub tab when it has focus,
a detail window when one is open). The left pane lists all topics by area, with a
search box on top; the right pane shows the topic. In the search box letters type
as usual; the keys below work when the box is not focused (`Ctrl+F` and `/` focus
it). `Esc` in the box clears the search. The module keys (`B A M W C`) do not work in help.

<!-- scope: help -->
| Key | What it does | Source |
|---|---|---|
| `Ctrl+F` | Search all help topics. Results update as you type; `Up` and `Down` choose, `Enter` opens, `Esc` clears. | Ours |
| `/` | Search all help topics (same as `Ctrl+F`). | Ours |
| `N` | Next topic in the reading order. | Ours |
| `P` | Previous topic in the reading order. | Ours |
| `[` | Back to the topic you read before. | Ours |
| `]` | Forward again, after going back. | Ours |
| `H` | The home page: all topics by area. | Ours |
| `L` | Go to the list of topics (on a narrow terminal, show it). | Ours |
| `C` | Jump to a heading of the open page. | Ours |
| `R` | Go to the related topics at the end of the page. | Ours |
| `M` | Jump to the next place where the search words are on the page. | Ours |

`G` copies the open page and `F` saves it to a file (see Copying).

---

# Dialogs, Forms and Menus

While a dialog, a form or a menu is open, only it receives keys. `Esc` closes it
without acting. In a confirmation dialog `Tab` moves between the buttons and
`Enter` presses the focused one; the safe answer (No) is focused first, so you
must `Tab` to Yes to confirm a destructive action.

<!-- scope: dialog.cancel dialog.cancel.hidden dialog.close stub.back -->

| Key | What it does | Source |
|---|---|---|
| `Esc` | Close the dialog, form, menu or detail view without acting. | Ours |

In a form, `Tab` / `Shift+Tab` move between fields, and `Enter` in a field
submits the form. Text fields use these keys:

<!-- textual: input -->

| Key | What it does | Source |
|---|---|---|
| `Left` | Move the cursor left | Textual |
| `Right` | Move the cursor right (or accept a completion suggestion) | Textual |
| `Ctrl+Left` | Move one word left | Textual |
| `Ctrl+Right` | Move one word right | Textual |
| `Home`, `Ctrl+A` | Go to the start | Textual |
| `End`, `Ctrl+E` | Go to the end | Textual |
| `Shift+Left` | Select left | Textual |
| `Shift+Right` | Select right | Textual |
| `Shift+Home` | Select to the start | Textual |
| `Shift+End` | Select to the end | Textual |
| `Ctrl+Shift+Left` | Select one word left | Textual |
| `Ctrl+Shift+Right` | Select one word right | Textual |
| `Ctrl+Shift+A` | Select all | Textual |
| `Backspace` | Delete the character left | Textual |
| `Delete`, `Ctrl+D` | Delete the character right | Textual |
| `Ctrl+W` | Delete the word left | Textual |
| `Alt+Backspace`, `Ctrl+Backspace` | Delete the word left (to the start of the word) | Textual |
| `Ctrl+U`, `Cmd+Backspace` | Delete everything to the left | Textual |
| `Ctrl+K` | Delete everything to the right | Textual |
| `Ctrl+X` | Cut the selection | Textual |
| `Ctrl+C`, `Cmd+C` | Copy the selection | Textual |
| `Ctrl+V` | Paste | Textual |
| `Enter` | Submit | Textual |

Lists, menus and drop-downs use these keys:

<!-- textual: list -->

| Key | What it does | Source |
|---|---|---|
| `Up` | Cursor up | Textual |
| `Down` | Cursor down | Textual |
| `PgUp` | Page up | Textual |
| `PgDn` | Page down | Textual |
| `Home` | First item | Textual |
| `End` | Last item | Textual |
| `Enter` | Select the item | Textual |

<!-- textual: select -->

| Key | What it does | Source |
|---|---|---|
| `Enter`, `Space`, `Up`, `Down` | Open the drop-down list | Textual |

Scrolling panels (the Workspace results, detail text) use:

<!-- textual: scroll -->

| Key | What it does | Source |
|---|---|---|
| `Up` | Scroll up | Textual |
| `Down` | Scroll down | Textual |
| `Left` | Scroll left | Textual |
| `Right` | Scroll right | Textual |
| `Home` | Scroll to the start | Textual |
| `End` | Scroll to the end | Textual |
| `PgUp` | Page up | Textual |
| `PgDn` | Page down | Textual |
| `Ctrl+PgUp` | Page left | Textual |
| `Ctrl+PgDn` | Page right | Textual |
