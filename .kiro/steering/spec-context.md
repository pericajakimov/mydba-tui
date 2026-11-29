# Project Context and Spec-Driven Development

New features are built with Kiro Specs. Chat history is disposable; the
repository documents are the memory.

- At the start of a session, read `docs/22-project-status.md` for current state,
  the active spec, the backlog, and open questions.
- The process and conventions are in `docs/21-spec-driven-development.md`.
- Specs live in `.kiro/specs/<kebab-name>/` as `requirements.md`, `design.md`,
  `tasks.md`. Each is reviewed and approved by the user before the next is
  written.
- Keep `tasks.md` checkboxes current. Record decisions and open questions in the
  spec or in `docs/22-project-status.md`, not only in chat.
- When a spec starts, changes, or finishes, update the *Active Spec* and
  *Completed Specs* sections of `docs/22-project-status.md`.
- Follow `workflow.md` for every task: build, user tests, user confirms, align
  docs, then provide one commit message. Never commit unless asked.
- Run tools via the project venv, e.g. `.venv/bin/python -m pytest`,
  `.venv/bin/python -m mypy src`, `.venv/bin/ruff check`.
