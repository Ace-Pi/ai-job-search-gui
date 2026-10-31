---
name: apply
description: Codex entry point for evaluating a specific posting and drafting a tailored CV and cover letter with independent review and PDF verification. Use when the user requests the full AI Job Search application workflow.
---

# Apply for Codex

Read `.agents/codex-runtime.md`, `.claude/commands/apply.md`, `.claude/agents/posting-fetcher.md`, `.claude/agents/application-reviewer.md`, `CLAUDE.md`, and the application-assistant reference files named by the command. Follow every canonical stage in order.

Present posting integrity, source-host verification, eligibility, language gate, and suitability score before asking whether to draft. Do not draft until the user approves. Use an independent read-only reviewer after drafts exist; if delegation or review fails, stop and preserve the drafts as incomplete. Compile and visually inspect both PDFs and run the required text and layout checks before claiming completion. If a required compiler or check cannot run, report the exact limitation and do not mark validation passed.

The completed workflow records a **drafted** application only. It never submits to an employer, sends a message, or advances the tracker to `applied`. Explicit approval would be required before any later submission action. Candidate facts supplied during this workflow are written to the profile only after the user confirms them, following the canonical grounding rule.
