---
name: rank
description: Codex entry point for ranking stored AI Job Search postings. Use for a requested ranked shortlist or rescore of existing scraped jobs.
---

# Rank for Codex

Read `.agents/codex-runtime.md`, `.claude/commands/rank.md`, `.claude/agents/posting-scorer.md`, and the evaluation and web research files they reference. Follow the canonical candidate selection, guarded fetch, scoring, state update, and shortlist format. Dispatch the independent read-only scorer with the canonical rubric and JSON contract. If delegation, the posting integrity gate, or required scoring evidence is unavailable, stop before writing rank state and report which stage failed. Do not score from titles or snippets alone.
