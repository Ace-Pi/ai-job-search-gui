# reed-search CLI

Zero-runtime-dependency CLI for Reed's official Jobseeker API. Run it with Bun
from the repository root; Bun loads the local `.env`, including
`REED_API_TOKEN`, automatically.

```bash
bun run .agents/skills/reed-search/cli/src/cli.ts search \
  --query "software developer" --location "Birmingham" --limit 20 --format table

bun run .agents/skills/reed-search/cli/src/cli.ts detail 12345678 --format plain
```

The API key is read only from the environment and is never accepted as a flag.
Errors are JSON on stderr with exit code 1. See the parent `SKILL.md` and
`url-reference.md` for supported options and response-field notes.
