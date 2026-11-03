---
name: reed-search
version: 1.0.0
description: >
  Search live UK job listings on Reed.co.uk using Reed's official Jobseeker API,
  or look up a Reed job posting. Trigger phrases: search Reed jobs, Reed job
  search, find jobs in the UK, UK vacancies, search jobs in Birmingham.
context: fork
enabled: true
allowed-tools: Bash(bun run .agents/skills/reed-search/cli/src/cli.ts *)
---

# Reed Search Skill

Search public UK job listings through Reed's official Jobseeker API. Results are
returned as structured JSON and use Reed's API key for HTTP Basic authentication.

## Setup

The API key must be available as `REED_API_TOKEN`. The local `.env` file is
loaded by Bun when the CLI runs from the project root; the key is never passed
as a command-line argument or included in output.

## Commands

### Search job listings

```bash
bun run .agents/skills/reed-search/cli/src/cli.ts search [flags]
```

Key flags:

- `--query <text>` / `-q <text>` — keywords to search.
- `--location <text>` / `-l <text>` — town, city, or area. Reed uses a 10-mile
  radius by default when a location is supplied.
- `--distance <miles>` — optional search radius in miles.
- `--jobage <days>` — filter by posting date when Reed includes a parseable date
  in its response. Reed does not document a posting-age search parameter, and
  results without a date are retained with `date: null` for the scraper to flag.
- `--page <n>` — 1-indexed page, using the requested `--limit` as page size.
- `--limit <n>` — maximum results to return (default 20; maximum 100).
- `--format json|table|plain` — default `json`.

At least one of `--query` or `--location` is required.

### Fetch full job details

```bash
bun run .agents/skills/reed-search/cli/src/cli.ts detail <id|url> [--format json|plain]
```

The detail command uses Reed's `/api/1.0/jobs/{jobId}` endpoint and returns the
full description, the listing URL, salary details, job type, and expiry date
when provided by the API.

## Usage examples

```bash
# Software roles in Birmingham
bun run .agents/skills/reed-search/cli/src/cli.ts search -q "software developer" -l "Birmingham" --limit 20

# AI engineering roles across the UK
bun run .agents/skills/reed-search/cli/src/cli.ts search -q "AI engineer" --limit 20

# Recent roles in the West Midlands
bun run .agents/skills/reed-search/cli/src/cli.ts search -q "automation developer" -l "West Midlands" --jobage 14

# Expand the search radius around Coventry
bun run .agents/skills/reed-search/cli/src/cli.ts search -q "data analyst" -l "Coventry" --distance 30

# Fetch the full details for a result
bun run .agents/skills/reed-search/cli/src/cli.ts detail 12345678 --format plain
```

## Output formats

| Format | Use |
|--------|-----|
| `json` | Machine-readable result objects for the scraper |
| `table` | Quick human-readable scanning |
| `plain` | Reading a posting's full detail |

## Notes

- Reed's search endpoint is `GET /api/1.0/search`; it supports keyword and
  location filters, job-type and salary filters, and offset pagination through
  `resultsToTake` and `resultsToSkip` (maximum 100 results per request).
- Reed requires Basic authentication with the API key as the username and an
  empty password.
- Reed's documented search fields do not guarantee a posting date or job URL.
  Missing dates remain `null`; the scraper can still fetch details by job ID.
