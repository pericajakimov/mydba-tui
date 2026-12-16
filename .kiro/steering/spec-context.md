# Project Context and Spec-Driven Development

New features are built with Kiro Specs. Chat history is disposable; the
repository documents are the memory.

- At the start of a session, read `ROADMAP.md`: the **Now** block (version, active
  spec, next up), the status table of each version, and *Open Questions*. It is the
  only plan and status document (`docs/21-project-status.md` no longer exists).
- The process and conventions are in `docs/20-spec-driven-development.md`.
- Active and planned specs live in `.kiro/specs/<kebab-name>/` as `requirements.md`,
  `design.md`, `tasks.md`. Each is reviewed and approved by the user before the next
  is written. Specs of released versions live in
  `.kiro/specs/_archive/<version>/<kebab-name>/`.
- Keep `tasks.md` checkboxes current. Record decisions in the spec or the decision
  log, and open questions in `ROADMAP.md`, not only in chat.
- When a spec starts, changes, or finishes, update its status cell (⬜ 🔄 ✅ ➖) and
  the **Now** block in `ROADMAP.md`.
- When a version is released: archive its specs to `.kiro/specs/_archive/<version>/`
  with `git mv`, fix the links, and drop the roadmap section of the version before
  it (see *Keeping This File Short* in `ROADMAP.md`).
- Follow `workflow.md` for every task: build, user tests, user confirms, align
  docs, then provide one commit message. Never commit unless asked.
- Run tools through the Makefile: `make lint`, `make typecheck`, `make test`.
  The user runs `make all` (format, lint, typecheck, test, run) to try the app;
  the agent runs `make format lint typecheck test` and never `make run`.
