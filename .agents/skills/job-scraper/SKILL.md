---
name: job-scraper
description: Codex entry point for AI Job Search's scrape workflow, including new-job searches and portal health checks. Use when the user explicitly requests the workspace scrape workflow.
---

# Job scraper for Codex

Read `.agents/codex-runtime.md`, `.claude/skills/job-scraper/SKILL.md`, `.claude/skills/job-scraper/search-queries.md`, and the applicable portal skill files under `.agents/skills/`. Follow the canonical search, integrity, deduplication, quick-fit, health, state, and presentation stages. Use `tools/scrape_state.py` and `tools/job_key.py` as specified. Portal searches can use parallel Codex tool calls. A failed CLI takes the documented fallback; do not invent results or bypass eligibility and language gates. If the user chooses a result, hand off to the application-assistant fit evaluation before drafting.
