#!/usr/bin/env bun
import { runSearch } from "./commands/search.js"
import { runDetail } from "./commands/detail.js"
import { writeError } from "./helpers.js"

type FlagValue = string | boolean

interface Flags {
  _: string[]
  [key: string]: FlagValue | string[]
}

const aliases: Record<string, string> = { q: "query", l: "location", n: "limit" }
const knownFlags: Record<string, Set<string>> = {
  search: new Set(["query", "location", "distance", "jobage", "page", "limit", "format", "help", "h"]),
  detail: new Set(["format", "help", "h"]),
}

function parseFlags(args: string[]): Flags {
  const flags: Flags = { _: [] }
  for (let i = 0; i < args.length; i++) {
    const token = args[i]
    if (!token.startsWith("-")) {
      flags._.push(token)
      continue
    }
    const key = token.replace(/^-+/, "")
    const name = aliases[key] ?? key
    const next = args[i + 1]
    if (next === undefined || next.startsWith("-")) flags[name] = true
    else {
      flags[name] = next
      i++
    }
  }
  return flags
}

const HELP = `reed-cli — search UK jobs using Reed's official Jobseeker API

USAGE
  bun run src/cli.ts search [flags]
  bun run src/cli.ts detail <id|url> [--format json|plain]

SEARCH FLAGS
  --query, -q <text>      Keywords
  --location, -l <text>   Town, city, or area
  --distance <miles>      Radius around the location (Reed defaults to 10)
  --jobage <days>         Client-side filter when the API returns a posting date
  --page <n>              1-indexed page (default 1)
  --limit, -n <n>         Maximum results (default 20; Reed maximum is 100)
  --format <fmt>          json (default) | table | plain

At least one of --query or --location is required. The REED_API_TOKEN
environment variable must be set; the key is sent as the Basic-auth username.
`

async function main(): Promise<number> {
  const flags = parseFlags(process.argv.slice(2))
  const command = flags._[0]
  if (!command || flags.help || flags.h) {
    process.stdout.write(HELP)
    return command ? 0 : 1
  }

  const known = knownFlags[command]
  if (!known) {
    writeError(`unknown command '${command}'`, "BAD_COMMAND")
    return 1
  }
  for (const key of Object.keys(flags)) {
    if (key !== "_" && !known.has(key)) {
      writeError(`unknown flag --${key} for '${command}'`, "UNKNOWN_FLAG")
      return 1
    }
  }
  if (command === "search" && flags._.length !== 1) {
    writeError("search accepts options only; pass keywords with --query", "BAD_ARG")
    return 1
  }

  if (flags.format !== undefined && (typeof flags.format !== "string" || !flags.format.trim())) {
    writeError("--format requires a non-empty value", "BAD_ARG")
    return 1
  }
  const format = typeof flags.format === "string" ? flags.format : "json"
  if (command === "search") {
    if (!["json", "table", "plain"].includes(format)) {
      writeError("--format must be one of json|table|plain", "BAD_ARG")
      return 1
    }
    const stringFlag = (name: string): string | undefined => {
      const value = flags[name]
      if (value === undefined) return undefined
      if (typeof value !== "string" || !value.trim()) {
        writeError(`--${name} requires a non-empty value`, "BAD_ARG")
        return ""
      }
      return value.trim()
    }
    const query = stringFlag("query")
    const location = stringFlag("location")
    const distance = stringFlag("distance")
    const jobage = stringFlag("jobage")
    const page = stringFlag("page")
    const limit = stringFlag("limit")
    if ([query, location, distance, jobage, page, limit].includes("")) return 1
    if (!query && !location) {
      writeError("provide at least one of --query or --location", "MISSING_REQUIRED")
      return 1
    }
    return runSearch({ query, location, distance, jobage, page, limit, format: format as "json" | "table" | "plain" })
  }

  if (format !== "json" && format !== "plain") {
    writeError("--format must be one of json|plain", "BAD_ARG")
    return 1
  }
  if (flags._.length !== 2 || !flags._[1]) {
    writeError("detail requires a numeric Reed job ID or Reed job URL", "MISSING_REQUIRED")
    return 1
  }
  return runDetail({ id: flags._[1], format })
}

try {
  process.exitCode = await main()
} catch (error) {
  writeError(error instanceof Error ? error.message : "Unexpected Reed API error", "API_ERROR")
  process.exitCode = 1
}
