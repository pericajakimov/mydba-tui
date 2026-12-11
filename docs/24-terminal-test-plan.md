# Terminal Test Plan

> Draft 2026-12-09, written with the spec `copy-text`. The user runs this plan in
> the **final test round before 1.0** (`release-1-0-readiness`), on as many of
> the set-ups as the available machines allow. Fill the result tables in this
> document and copy the clipboard column into `docs/23-key-reference.md` (mark
> each terminal *tested* or *from documentation*).

**Reminder:** `mydba` must be tried under the terminals below, for **every
function**, not only the clipboard. Keys, colours, graphs, redraw, resizing and
copy and paste differ between terminals, and no automated test sees them.

---

# Set-ups to Try

Each row is one machine and terminal; each is tried locally (if the app runs
there) and against the Ubuntu tooling server over ssh and over AWS SSM.

| # | Machine | Terminal | Local | ssh | SSM | with `tmux` |
|---|---|---|---|---|---|---|
| 1 | macOS | iTerm2 (setting "Applications in terminal may access clipboard" on and off) | | | | |
| 2 | macOS | Terminal (Apple) | | | | |
| 3 | macOS | kitty or WezTerm | | | | |
| 4 | Windows | Windows Terminal | n/a | | | |
| 5 | Windows | PowerShell or `cmd` console host (old console) | n/a | | | |
| 6 | Linux desktop | GNOME Terminal (Ubuntu default, a VTE terminal) | | | | |
| 7 | Linux desktop | Konsole or xfce4-terminal | | | | |
| 8 | any | VS Code integrated terminal | | | | |
| 9 | any | Linux console without a desktop (tty) | | n/a | n/a | |

Write one of: **ok**, **partly** (say what), **fails** (say what), **not tried**.

---

# What to Check in Every Set-up

## A. Start and drawing
- The app starts; the home screen shows; colours and the theme are right
  (true colour or 256 colours).
- Box drawing, the icons and the graph characters (Monitoring) draw correctly,
  not as question marks or boxes.
- Resizing the window redraws without damage; a very narrow window (80 columns)
  still shows the footer on two lines.

## B. Keys (see `docs/23-key-reference.md`)
- Every function key `F1` to `F10` arrives (on a Mac laptop with and without `fn`).
- `Ctrl+N`, `Ctrl+S`, `Ctrl+O`, `Ctrl+A`, `Ctrl+Z`, `Ctrl+Y`, `Ctrl+C`, `Ctrl+V`,
  `Ctrl+P`, `Esc`, `Tab`, `Shift+Tab`, arrow keys, `Home`, `End`, `PgUp`, `PgDn`.
- `Shift+Up` / `Shift+Down` (Groups screen), `Shift+Space` in the tree.
- Letter keys in both cases (Caps Lock on and off).
- `Esc` alone does not hang for a moment before acting.
- The module keys `B A M W C` from every module.

## C. The modules
- Connections: add a profile, connect (direct, `.my.cnf`, SSL, SSH tunnel).
- Object Browser: expand, open each object type, DDL, dependencies, sample data.
- SQL Workspace: type, autocomplete, format, run, explain, cancel, results,
  export, full-screen views, session log.
- Administration: every tab; kill a test connection; the detail modals.
- Monitoring: all five tabs draw at full size at once and update.

## D. Copy and paste (spec `copy-text`)
For each view type: Process List row, Transactions modal, Lock wait modal,
Users modal (grants), Top Queries row, DDL tab, Replication tab, InnoDB Status,
Variables modal, a Performance breakdown modal, the Workspace results and the
Workspace editor:
1. Press `G` (in the SQL editor: `Ctrl+G`; the `F2` menu "Copy" also works).
2. Check the message: its colour and wording match the state (accepted, unknown,
   refused).
3. Paste with the system paste into a plain text editor on your own machine:
   the text arrives, SQL views have their details as `--` comments, tables
   are aligned, nothing is cut.
4. Paste into the SQL Workspace with `Ctrl+V`: the same text arrives.
5. Run a pasted SQL view in the Workspace: it runs without edits.
6. Try the `clipboard` setting values `auto`, `osc52`, `local`, `off` once per
   terminal and note which one gives the right message.
7. Copy a large text (a long DDL, 100 KB) and note whether it arrives whole.
8. Non-ASCII text (accents, Cyrillic, emoji in a value) arrives unchanged.
9. Press the save-to-file key (`F`; `Ctrl+S` for the SQL in the editor): the file is written where the message says, with
   the same text as the copy.
10. Behind `tmux`: with and without `set -g set-clipboard on`, and with
   `allow-passthrough on`.

## E. Network and sessions
- Over SSM and ssh: a dropped session (close the laptop lid, wait, reopen)
  leaves the app usable or gives the reconnect hint.
- A long idle period does not freeze the terminal.

---

# Results

Fill in after the test round (date, app version, who).

| Set-up # | Date | Version | Keys | Drawing | Modules | Copy | Notes |
|---|---|---|---|---|---|---|---|
| | | | | | | | |
