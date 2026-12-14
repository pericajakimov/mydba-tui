---
summary: "Copy to your own clipboard, also from a server over ssh or SSM."
order: 60
keywords: [copy, clipboard, osc52, tmux, terminal, ssh, ssm, paste, save]
related: [getting-started/settings-and-files]
---
# Clipboard and terminals

## What it is

How copy works, also when `mydba` runs on a server and your clipboard is on your own machine. `G` copies what you see, `F` saves it to a file.

## Using this view

- **Do:** `G` copies what you see. `F` saves the same text to a file.
- **Note:** in the SQL editor `Ctrl+G` copies the SQL and `Ctrl+S` saves it, because the editor types letters.
- **Note:** a grid copies the selected row. Views about SQL copy runnable SQL, with details as `-- ` comments.

### The message after a copy

| Message | Meaning |
|---|---|
| Green: copied | Sent on, or a local tool wrote it |
| Green: sent to the terminal | Sent; no terminal answers, so it cannot be confirmed |
| Warning: only in mydba's clipboard | The terminal does not take it. `Ctrl+V` pastes inside `mydba`, `F` saves a file |

### Terminals

| Terminal | Accepts a copy from the app |
|---|---|
| iTerm2 | Yes, with "Applications in terminal may access clipboard" on |
| kitty, Alacritty, WezTerm, Windows Terminal | Yes |
| macOS Terminal | No. Set `clipboard: local` when `mydba` runs on the Mac |
| GNOME Terminal and other VTE terminals | No (from documentation) |
| `tmux` | Only with `set -g set-clipboard on` or `set -g allow-passthrough on` |

## DBA notes

- **Why it matters:** a tooling server has no clipboard. Only the terminal can set yours, with the OSC 52 escape sequence.
- **Watch for:** text over 74,000 bytes is not sent to the terminal. Use `F`.
- **Tip:** the `clipboard` setting in `settings.yaml` takes `auto` (default), `osc52`, `local` or `off`.
- **Note:** `off` is for policies where a program on a server must not write to your clipboard.
