---
framework_version: 1.0.0
---

# Agent Guidelines: AI Job Search

This workspace is structured to manage job search activities, scraper tools, CVs, cover letters, and interview preparation.

## Thin-Pointer Design (Single Source of Truth)

To prevent duplication and configuration drift across different AI agent frameworks (Claude Code, Google Antigravity, Codex, Cursor, Gemini CLI, etc.), this workspace uses a unified thin-pointer design. All agent runtimes should load the canonical specifications and candidate profiles from the files and directories below:

1. **Personal Candidate Profile:**
   - The candidate profile, contact details, education, and target preferences are defined in [CLAUDE.md](CLAUDE.md) and the individual profile methodology files under [.claude/skills/job-application-assistant/](.claude/skills/job-application-assistant/) (specifically `01-*.md` etc.).
2. **Canonical Workflow Specifications:**
   - The step-by-step instructions and triggers for tasks (setup, scrape, rank, apply, upskill, interview) are defined in the [.claude/](.claude/) directory (specifically under `.claude/skills/` and `.claude/commands/`).
   - Do not duplicate these rules or specifications. Treat `.claude/` files as the single source of truth.
3. **Portal Search Skills:**
   - Job-portal search CLIs live under [.agents/skills/](.agents/skills/) in the portable Agent Skills format (with a `SKILL.md` per portal). Codex and Antigravity discover these automatically; the `/scrape` workflow in [.claude/skills/job-scraper/](.claude/skills/job-scraper/) orchestrates them.

## Codex usage

- Codex workflow entry points are the lightweight `SKILL.md` files under `.agents/skills/` (for example `apply`, `job-scraper`, `rank`, and `setup`). Invoke one by name or request its task in ordinary language. Read its referenced `.claude/` specification and [.agents/codex-runtime.md](.agents/codex-runtime.md); those remain the workflow rules and Codex tool translation respectively.
- Run `setup` only when explicitly requested. Read existing candidate facts from `CLAUDE.md` and the canonical profile files; do not infer or overwrite them during routine work.
- Preserve the documented decision gates. In particular, show job fit before drafting, use independent review for applications, validate PDFs, keep drafts distinct from submissions, and never send an application or employer message without explicit approval. If delegation or a required verification tool is unavailable, stop the affected stage and report it.
- Claude command, skill, and agent files remain active for Claude Code. Claude tool names and `.claude/settings.json` permissions do not grant Codex tool access. Use Codex tools and sandbox approvals. Gmail and Notion workflows run only when their Codex connections are available.
- Do not use gstack skills unless the user explicitly requests a specific gstack skill.
