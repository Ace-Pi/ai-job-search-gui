# Codex runtime adapter

Read this file with the Codex skill entry point, then follow the referenced `.claude/` specification as the canonical workflow. This adapter translates runtime syntax only. Keep the canonical stages, gates, validation, output formats, state transitions, and paths. Never run a workflow merely because its specification was read.

## Invocation and tools

- Interpret Claude's `$ARGUMENTS` as the user's text after the requested workflow name. Codex users may invoke a skill by name or describe the task in ordinary language; a literal Claude slash command is not required.
- Replace `Read`, `Glob`, `Grep`, `Bash`, `Write`, and `Edit` with available Codex file, search, command, and patch tools. Use `rg` for file and text discovery. Claude `allowed-tools` frontmatter and `.claude/settings.json` describe Claude permissions; they do not grant Codex permissions. Respect Codex sandbox and approval controls.
- Replace `WebSearch` with Codex web search and `WebFetch` with Codex web open or the documented local fetch helper when available. Preserve the trust boundary and escalation order in `.claude/skills/job-application-assistant/09-web-research.md`. A search snippet is not evidence for a company claim. Do not infer that Codex web retrieval uses Claude's `Claude-User` user agent; keep the existing `tools/robots_check.py` and `tools/fetch_page.py` gates before a browser-header retry. If a required gate cannot be run, stop that retrieval path.
- Replace Claude's `SCRATCHPAD` with a unique temporary directory outside the repository, such as under `/tmp`, and pass its absolute path explicitly. Keep fetched or pasted untrusted bodies there. Do not treat `SCRATCHPAD` as an environment variable supplied by Codex.
- Replace `AskUserQuestion` with a clear user question at the same decision point. Do not treat silence, an expired wait, or a tool failure as approval.
- A Claude `Read` of a PDF means visual inspection of the rendered pages. Use available Codex PDF rendering or image viewing tools and the existing PDF verification helpers. Text extraction alone does not satisfy visual inspection.

## Delegation and review

- Claude's `Agent tool` and `subagent_type` are not Codex tool names. Where supported, use Codex agent delegation and pass the relevant `.claude/agents/<role>.md` instructions into a fresh agent context. Keep fetching, scoring, and reviewing agents read-only against repository state. The orchestrator alone makes permitted writes. Do not assume Claude's `tools:` frontmatter enforces Codex access; explicitly instruct the delegated agent to avoid edits and verify the returned work.
- `/apply` requires the independent `application-reviewer` stage after drafting. `/rank` requires `posting-scorer` scoring. If required delegation is unavailable, stop before the affected stage and report the limitation. Never substitute the drafter's self-review for the independent review or silently skip scoring. A failed reviewer or scorer response also stops the dependent stage.
- `/apply` URL retrieval uses the `posting-fetcher` role when delegation is available. If it is unavailable, stop URL retrieval rather than silently dropping the read-only boundary. Pasted posting text can use the parent workflow's documented integrity gate.
- Portal searches in `/scrape` may run as parallel Codex tool calls; they do not require agent delegation. A portal failure follows the canonical fallback and reporting rules.

## Approval, records, and external actions

- Preserve every explicit confirmation point in the canonical workflow. In particular, show posting integrity and suitability before asking to draft; obtain confirmation before adding or correcting candidate facts; require approval for Gmail-derived tracker changes and stale-outcome updates; and require the exact `RESET` response before destructive reset work.
- Drafting and tracking never submit an application. `/apply` and `job-application-assistant` record `drafted`; only a user-reported submission or confirmed evidence may advance the tracker under `/outcome` or `/gmail-sync`. Do not send applications, follow-ups, email, or employer messages. If a future workflow gains a submission action, stop and obtain explicit approval for that particular submission before taking it.
- Preserve existing candidate records, documents, search results, tracker data, and user modifications unless the user invokes the specific workflow and approves its documented write. Do not use `/setup` as part of migration or infer new candidate facts.
- Gmail and Notion are conditional integrations. Check available Codex connectors or MCP tools in the current session; do not use Claude-specific tool names or `claude mcp` instructions. If unavailable, report the missing connection and stop that integration without configuring accounts or requesting credentials.
- Do not introduce paid services or APIs without user approval. For `/add-portal`, keep its cost disclosure and registration gates.

## Required local verification

- For stock application documents, use the canonical `lualatex` CV and `xelatex` letter commands with their project assets. A custom active template uses its declared compiler. If the required compiler or project files are unavailable, stop PDF validation and report the draft as unverified. Do not claim success or substitute a standalone editor for this multi-file workflow.
- Keep exact page counts, layout inspection, ATS text extraction, keyword checks, and the final checklist. If a verification component is unavailable, follow the canonical warning or stop rule; never mark an unperformed check as passed.
