---
summary: "What the messages and error labels mean, and what to do."
order: 50
keywords: [error, toast, message, notification, connection lost, access denied, timeout, unavailable]
related: [getting-started/connections-and-sessions]
---
# Messages and errors

## What it is

How `mydba` tells you what happened: short messages in the corner, and errors with a label, the server's own message and a hint.

## Using this view

- Messages appear in a corner and disappear by themselves. `Ctrl+N` dismisses them all.
- An error shows a label, the MySQL error number, the server's original message, and a hint when there is one.

| Label | Meaning |
|---|---|
| **Connection lost** | The connection dropped. Press `X` to reconnect. |
| **Access denied** | Your account lacks the privilege for this view. |
| **Unavailable** | A table the view needs is missing or not accessible, or this server version lacks the feature. |
| **Timed out** | The statement ran past its limit. |
| **Connection busy** | Another request was using the connection. |
| **Error** | Anything else; read the server message. |

- **Tip:** a view that cannot load shows why, instead of an empty table.
- **Do:** after a lost connection, check the footer and the status bar for the reconnect key.

## DBA notes

- **Note:** the original server message is never edited, so you can search for it.
- **Tip:** `app.log` has the same errors with source, errno and SQLSTATE. It never contains SQL text or passwords.
