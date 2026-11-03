import {
  ReedApiError,
  apiGet,
  dateWithinDays,
  extractResults,
  field,
  normalizeJob,
  asNumber,
  asRecord,
  writeError,
} from "../helpers.js"

export interface SearchOptions {
  query?: string
  location?: string
  distance?: string
  jobage?: string
  page?: string
  limit?: string
  format: "json" | "table" | "plain"
}

export async function runSearch(options: SearchOptions): Promise<number> {
  const page = positiveInteger(options.page, 1, "page")
  const limit = positiveInteger(options.limit, 20, "limit")
  const age = options.jobage === undefined ? null : positiveInteger(options.jobage, 1, "jobage")
  const distance = options.distance === undefined ? null : Number(options.distance)
  if (page === null || limit === null || (age === null && options.jobage !== undefined) ||
      (distance !== null && (!Number.isInteger(distance) || distance < 0))) {
    if (distance !== null && (!Number.isInteger(distance) || distance < 0)) {
      writeError("--distance must be a whole number of zero or more miles", "BAD_ARG")
    }
    return 1
  }
  if (limit > 100) {
    writeError("--limit cannot exceed 100 because Reed caps each search response at 100 results", "BAD_ARG")
    return 1
  }
  if (distance !== null && !options.location) {
    writeError("--distance requires --location", "BAD_ARG")
    return 1
  }

  const start = (page - 1) * limit
  const all: unknown[] = []
  let total: number | null = null
  try {
    let offset = start
    while (all.length < limit) {
      const take = Math.min(100, limit - all.length)
      const params = new URLSearchParams()
      if (options.query) params.set("keywords", options.query)
      if (options.location) params.set("locationName", options.location)
      if (distance !== null && options.location) params.set("distanceFromLocation", String(distance))
      params.set("resultsToTake", String(take))
      params.set("resultsToSkip", String(offset))

      const value = await apiGet("/search", params)
      const batch = extractResults(value)
      const root = asRecord(value)
      const batchTotal = batch.total ?? asNumber(field(root, "totalResults", "total", "totalCount", "count"))
      if (batchTotal !== null) total = batchTotal
      all.push(...batch.jobs)
      offset += batch.jobs.length
      if (batch.jobs.length < take || batch.jobs.length === 0) break
    }

    const jobs = all.map(normalizeJob).filter((job): job is NonNullable<typeof job> => job !== null)
      .filter((job) => age === null || dateWithinDays(job.date, age))
    const results = jobs.slice(0, limit)
    const output = { meta: { count: results.length, total, page, perPage: limit }, results }
    if (options.format === "json") process.stdout.write(JSON.stringify(output, null, 2) + "\n")
    else if (options.format === "table") printTable(results)
    else printPlain(results)
    return 0
  } catch (error) {
    const message = error instanceof Error ? error.message : "Unexpected Reed API error"
    const code = error instanceof ReedApiError ? error.code : "API_ERROR"
    writeError(message, code)
    return 1
  }
}

function positiveInteger(value: string | undefined, fallback: number, name: string): number | null {
  if (value === undefined) return fallback
  const parsed = Number(value)
  if (!Number.isSafeInteger(parsed) || parsed < 1) {
    writeError(`--${name} must be a whole number of at least 1`, "BAD_ARG")
    return null
  }
  return parsed
}

function printTable(results: ReturnType<typeof normalizeJob>[]): void {
  process.stdout.write("id          title                                    company              location\n")
  for (const result of results) {
    if (!result) continue
    process.stdout.write(`${result.id.padEnd(11)} ${result.title.slice(0, 40).padEnd(40)} ${(result.company ?? "-").slice(0, 20).padEnd(20)} ${result.location ?? "-"}\n`)
  }
}

function printPlain(results: ReturnType<typeof normalizeJob>[]): void {
  for (const result of results) {
    if (!result) continue
    process.stdout.write(`id: ${result.id}\ntitle: ${result.title}\ncompany: ${result.company ?? "-"}\nlocation: ${result.location ?? "-"}\ndate: ${result.date ?? "-"}\nsalary: ${result.salary ?? "-"}\nurl: ${result.url}\n\n`)
  }
}
