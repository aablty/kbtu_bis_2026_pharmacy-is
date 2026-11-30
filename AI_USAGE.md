# AI Usage — PillPoint

We used **Claude Code** (Anthropic's Claude models, via its CLI) as a coding assistant throughout the project, for both backend (`server/`) and frontend (`client/`) work. We did not use any other AI tool for code generation.

## What we used it for

| Task | What AI gave us | What we checked / changed |
|---|---|---|
| New endpoints & services (search, CSV export, rate limiting, WhatsApp/WAHA integration, order cancel/refund, admin user management) | Full implementations (routers, services, repositories, Pydantic schemas, Alembic migrations) following the existing layered architecture | Read every diff before accepting it; ran `ruff check`/`ruff format` and the full `pytest` suite after each feature; fixed a timezone bug in a generated CSV-export test (`date.today()` vs UTC) and a login bug where a deactivated account returned a 500 instead of 403, both caught by failing tests, not by the AI itself |
| Frontend features (global search, CSV export buttons, notification preferences, admin Users panel) | React/TypeScript components and hooks following the project's Feature-Sliced Design structure and existing shadcn components | Ran `bun run lint`, `bun run typecheck`, `bun run test` and `bun run build`; manually clicked through every new feature in a real browser session (not just unit tests) before accepting it |
| Code review | An independent pass over each diff flagging bugs, security issues (RBAC, SQL injection, secrets) and missing tests | One finding (a reported "Python 3 syntax error") was personally re-verified by running the exact line in the project's Python version — it was not actually a bug and was not "fixed" for no reason |
| Documentation (this file, README, `docs/`, individual/group reports) | First drafts of aim/objectives, competitor analysis, SWOT, and report text based on the actual codebase and commit history | Rewrote/verified every factual claim (feature names, file paths, test counts) against the real code before keeping it |

## What we did not let AI do unchecked

- No AI-generated code was merged without us reading the diff and running the project's own lint/type-check/test commands against it.
- No AI tool had access to production credentials, the production database, or push access to `main` without a human in the loop.
- Every "it works" claim in our reports is backed by a test we ran or a feature we clicked through ourselves (see the Evidence tables in the individual reports).
