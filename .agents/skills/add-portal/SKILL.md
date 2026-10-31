---
name: add-portal
description: Codex entry point for listing or creating a public job-portal search skill for AI Job Search. Use when the user asks to add a portal or inspect registered portals.
---

# Add portal for Codex

Read `.agents/codex-runtime.md` and `.claude/commands/add-portal.md`. Follow its reconnaissance, public-access, robots, cost disclosure, portal-skill contract, tests, and registration stages. Use Codex permissions for Codex runs. When registering a newly generated portal for Claude too, keep the canonical deliberate per-portal approval before adding its `.claude/settings.json` grant; do not change existing grants during migration. Do not silently add a paid API or claim a live test passed when network access or Bun is unavailable.
