---
name: gmail-sync
description: Codex entry point for conditionally reading Gmail application-status signals and proposing tracker updates. Use only when the user asks to sync Gmail for AI Job Search.
---

# Gmail sync for Codex

Read `.agents/codex-runtime.md` and `.claude/commands/gmail-sync.md`. Check for an available Gmail connector in this Codex session. If absent or unauthenticated, report that and stop without asking for credentials or using IMAP. Map the canonical read operations to the connected tool's supported operations; if full message content or stable IDs are unavailable, stop before classification. Present the sourced batch and wait for explicit approval before any tracker or outcome write. Read Gmail only; never send, label, archive, or delete mail.
