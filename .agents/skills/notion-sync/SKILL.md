---
name: notion-sync
description: Codex entry point for conditionally publishing the AI Job Search pipeline view to Notion. Use only when the user asks to sync the pipeline to Notion.
---

# Notion sync for Codex

Read `.agents/codex-runtime.md` and `.claude/commands/notion-sync.md`. Check for an available authenticated Notion connector in this Codex session. If absent, report the missing integration and stop without configuring an account or requesting credentials. Keep the local data preflight, schema, key and status precedence, update-only expired handling, write-once page-body rule, and state file path. Ask where to create a first database at the canonical decision point; do not treat this migration as authorization to publish any data.
