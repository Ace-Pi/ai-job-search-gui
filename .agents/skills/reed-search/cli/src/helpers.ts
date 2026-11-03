export const API_BASE = "https://www.reed.co.uk/api/1.0"
const USER_AGENT = "Mozilla/5.0 (compatible; reed-search-cli/1.0)"
const MAX_RETRIES = 5

export function writeError(error: string, code: string): void {
  process.stderr.write(JSON.stringify({ error, code }) + "\n")
}

export class ReedApiError extends Error {
  constructor(message: string, readonly code: string) {
    super(message)
  }
}

function apiKey(): string {
  const value = process.env.REED_API_TOKEN?.trim()
  if (!value) {
    throw new ReedApiError("Set REED_API_TOKEN in the environment or project .env file", "MISSING_CREDENTIALS")
  }
  return value
}

export async function apiGet(path: string, params?: URLSearchParams): Promise<unknown> {
  const key = apiKey()
  const url = new URL(`${API_BASE}${path}`)
  if (params) url.search = params.toString()
  let delay = 400

  for (let attempt = 0; attempt <= MAX_RETRIES; attempt++) {
    let response: Response
    try {
      response = await fetch(url, {
        headers: {
          Accept: "application/json",
          Authorization: `Basic ${btoa(`${key}:`)}`,
          "User-Agent": USER_AGENT,
        },
        signal: AbortSignal.timeout(20000),
      })
    } catch (error) {
      if (attempt === MAX_RETRIES) {
        if (error instanceof Error && error.name === "TimeoutError") {
          throw new ReedApiError("Reed API request timed out after 20 seconds", "REQUEST_TIMEOUT")
        }
        throw new ReedApiError("Could not reach the Reed API", "NETWORK_ERROR")
      }
      await pause(delay + Math.floor(Math.random() * 400))
      delay = Math.min(delay * 2, 8000)
      continue
    }

    if (response.status === 429 || response.status >= 500) {
      if (attempt === MAX_RETRIES) {
        throw new ReedApiError(`Reed API request failed with HTTP ${response.status}`, "API_ERROR")
      }
      await pause(delay + Math.floor(Math.random() * 400))
      delay = Math.min(delay * 2, 8000)
      continue
    }
    if (response.status === 401 || response.status === 403) {
      throw new ReedApiError("Reed rejected the API key; check REED_API_TOKEN", "AUTH_FAILED")
    }
    if (response.status === 404) {
      throw new ReedApiError("Reed job was not found", "NOT_FOUND")
    }
    if (!response.ok) {
      throw new ReedApiError(`Reed API request failed with HTTP ${response.status}`, "API_ERROR")
    }
    try {
      return await response.json()
    } catch {
      throw new ReedApiError("Reed API returned invalid JSON", "INVALID_RESPONSE")
    }
  }
  throw new ReedApiError("Reed API request failed after retries", "API_ERROR")
}

function pause(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

type RecordValue = Record<string, unknown>

export function asRecord(value: unknown): RecordValue | null {
  return value !== null && typeof value === "object" && !Array.isArray(value) ? value as RecordValue : null
}

export function field(value: RecordValue | null, ...names: string[]): unknown {
  if (!value) return undefined
  const wanted = new Set(names.map((name) => name.toLowerCase()))
  for (const [key, item] of Object.entries(value)) {
    if (wanted.has(key.toLowerCase())) return item
  }
  return undefined
}

export function asText(value: unknown): string | null {
  if (typeof value !== "string" && typeof value !== "number") return null
  const text = stripInvisible(String(value)).trim()
  return text || null
}

export function asNumber(value: unknown): number | null {
  if (typeof value !== "number" && typeof value !== "string") return null
  const number = Number(value)
  return Number.isFinite(number) ? number : null
}

export function parseDate(value: unknown): string | null {
  if (typeof value === "number" && Number.isFinite(value)) {
    const parsed = new Date(value)
    return Number.isNaN(parsed.getTime()) ? null : parsed.toISOString().slice(0, 10)
  }
  if (typeof value !== "string" || !value.trim()) return null
  const source = stripInvisible(value).trim()
  const dotNet = source.match(/^\/?Date\((\d+)(?:[+-]\d+)?\)\/?$/i)
  if (dotNet) return new Date(Number(dotNet[1])).toISOString().slice(0, 10)
  const uk = source.match(/^(\d{1,2})[/. -](\d{1,2})[/. -](\d{4})$/)
  if (uk) {
    const day = Number(uk[1])
    const month = Number(uk[2])
    const year = Number(uk[3])
    const parsed = new Date(Date.UTC(year, month - 1, day))
    if (parsed.getUTCFullYear() !== year || parsed.getUTCMonth() !== month - 1 || parsed.getUTCDate() !== day) return null
    return parsed.toISOString().slice(0, 10)
  }
  const parsed = new Date(source)
  return Number.isNaN(parsed.getTime()) ? null : parsed.toISOString().slice(0, 10)
}

export function dateWithinDays(date: string | null, days: number): boolean {
  if (!date) return true
  const today = new Date()
  const cutoff = Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate()) - days * 86400000
  return Date.parse(`${date}T00:00:00Z`) >= cutoff
}

function isReedUrl(value: unknown): string | null {
  if (typeof value !== "string") return null
  try {
    const parsed = new URL(value)
    if (parsed.protocol !== "https:" || !(parsed.hostname === "reed.co.uk" || parsed.hostname.endsWith(".reed.co.uk"))) return null
    return parsed.href
  } catch {
    return null
  }
}

function slugify(title: string): string {
  return title.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
    .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "") || "job"
}

export interface ReedJob {
  id: string
  title: string
  company: string | null
  location: string | null
  date: string | null
  url: string
  description: string | null
  salary: string | null
  employmentType: string | null
  deadline: string | null
  externalUrl: string | null
}

export function normalizeJob(value: unknown): ReedJob | null {
  const row = asRecord(value)
  if (!row) return null
  const rawId = field(row, "jobId", "idJob", "IdJob", "id")
  const id = asText(rawId)
  const title = asText(field(row, "jobTitle", "title", "Title"))
  if (!id || !/^\d+$/.test(id) || !title) return null

  const company = asText(field(row, "employerName", "nameEmployer", "company", "employer"))
  const location = asText(field(row, "locationName", "location", "Location"))
  const date = parseDate(field(row, "datePosted", "postedDate", "postingDate", "date"))
  const url = isReedUrl(field(row, "jobUrl", "url", "webUrl"))
    ?? `https://www.reed.co.uk/jobs/${slugify(title)}/${encodeURIComponent(id)}`
  const description = htmlToText(field(row, "jobDescription", "description", "Description"))
  const minimum = asNumber(field(row, "minimumSalary", "salaryMinimum", "nameMinimum"))
  const maximum = asNumber(field(row, "maximumSalary", "salaryMaximum", "nameMaximum"))
  const currency = asText(field(row, "currency"))
  const salaryType = asText(field(row, "salaryType"))
  const salary = minimum === null && maximum === null ? null :
    `${currency ? `${currency} ` : "£"}${minimum === null ? "?" : formatMoney(minimum)}–${maximum === null ? "?" : formatMoney(maximum)}${salaryType ? ` ${salaryType}` : ""}`
  const contract = asText(field(row, "contractType", "jobType"))
  const hours = asText(field(row, "jobTypeHours", "workingHours"))
  const fullTime = field(row, "fullTime") === true ? "Full-time" : null
  const partTime = field(row, "partTime") === true ? "Part-time" : null
  const employmentType = [contract, hours ?? fullTime ?? partTime].filter(Boolean).join(", ") || null
  const deadline = parseDate(field(row, "expirationDate", "expiryDate", "deadline"))
  const externalUrl = isHttpUrl(field(row, "externalUrl", "applicationUrl"))

  return stripInvisible({
    id, title, company, location, date, url, description, salary, employmentType,
    deadline, externalUrl,
  })
}

function formatMoney(value: number): string {
  return Number.isInteger(value) ? value.toLocaleString("en-GB") : value.toLocaleString("en-GB", { maximumFractionDigits: 2 })
}

function isHttpUrl(value: unknown): string | null {
  if (typeof value !== "string") return null
  try {
    const parsed = new URL(value)
    return parsed.protocol === "http:" || parsed.protocol === "https:" ? parsed.href : null
  } catch {
    return null
  }
}

const invisible = /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F-\u009F­؜᠎​-‏‪-‮⁠-⁯︀-️﻿\u{E0000}-\u{E007F}\u{E0100}-\u{E01EF}]/gu

export function stripInvisible<T>(value: T): T {
  if (typeof value === "string") return value.replace(invisible, "") as T
  if (Array.isArray(value)) return value.map(stripInvisible) as T
  if (value !== null && typeof value === "object" && Object.getPrototypeOf(value) === Object.prototype) {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, stripInvisible(item)])) as T
  }
  return value
}

const voidTags = new Set(["area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"])

function hiddenAttributes(attrs: string): boolean {
  for (const match of attrs.matchAll(/([^\s"'=/>]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+)))?/g)) {
    const name = match[1].toLowerCase()
    const content = match[2] ?? match[3] ?? match[4] ?? ""
    if (name === "hidden") return true
    if (name === "style" && /(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden|mso-hide\s*:\s*all)\b/i.test(content)) return true
  }
  return false
}

function visibleHtml(html: string): string {
  const source = html.replace(/<!--[\s\S]*?(?:-->|$)/g, "")
    .replace(/<(script|style|template)\b[^>]*>[\s\S]*?(?:<\/\1\s*>|$)/gi, "")
  const open = /<([a-zA-Z][a-zA-Z0-9-]*)(\s[^>]*)?>/g
  const kept: string[] = []
  let from = 0
  let match: RegExpExecArray | null
  while ((match = open.exec(source)) !== null) {
    if (!match[2] || !hiddenAttributes(match[2])) continue
    const tag = match[1].toLowerCase()
    let end = open.lastIndex
    if (!voidTags.has(tag) && !match[0].endsWith("/>")) {
      const sameTag = new RegExp(`<(/?)${tag}\\b[^>]*>`, "gi")
      sameTag.lastIndex = end
      end = source.length
      let depth = 1
      let nested: RegExpExecArray | null
      while ((nested = sameTag.exec(source)) !== null) {
        if (nested[1]) depth--
        else if (!nested[0].endsWith("/>")) depth++
        if (depth === 0) {
          end = sameTag.lastIndex
          break
        }
      }
    }
    kept.push(source.slice(from, match.index))
    from = end
    open.lastIndex = end
  }
  kept.push(source.slice(from))
  return kept.join("")
}

function decodeEntities(text: string): string {
  const named: Record<string, string> = {
    amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " ", pound: "£",
    euro: "€", copy: "©", reg: "®", ndash: "–", mdash: "—", rsquo: "’",
    lsquo: "‘", rdquo: "”", ldquo: "“", hellip: "…", bull: "•",
  }
  return text.replace(/&(#x[\da-f]+|#\d+|[a-z]+);/gi, (match, entity: string) => {
    if (entity[0] !== "#") return named[entity.toLowerCase()] ?? match
    const hex = entity[1]?.toLowerCase() === "x"
    const code = Number.parseInt(entity.slice(hex ? 2 : 1), hex ? 16 : 10)
    return Number.isInteger(code) && code >= 0 && code <= 0x10ffff ? String.fromCodePoint(code) : ""
  })
}

function htmlToText(value: unknown): string | null {
  const html = asText(value)
  if (!html) return null
  const lines = visibleHtml(html)
    .replace(/\s+/g, " ")
    .replace(/<\s*br\s*\/?>/gi, "\n")
    .replace(/<\/(p|li|ul|ol|div|h\d|tr|section)>/gi, "\n")
    .replace(/<li\b[^>]*>/gi, "• ")
    .replace(/<[^>]+>/g, " ")
    .split("\n")
    .map((line) => decodeEntities(line).replace(/\s+/g, " ").trim())
    .filter(Boolean)
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim()
  return stripInvisible(lines) || null
}

export function extractResults(value: unknown): { jobs: unknown[]; total: number | null } {
  if (Array.isArray(value)) return { jobs: value, total: null }
  const root = asRecord(value)
  const results = field(root, "results", "jobs", "items")
  if (Array.isArray(results)) {
    const totalValue = asNumber(field(root, "totalResults", "total", "totalCount", "count"))
    return { jobs: results, total: totalValue }
  }
  return { jobs: [], total: null }
}

export function normalizeReedId(input: string): string | null {
  const value = input.trim()
  if (/^\d+$/.test(value)) return value
  let parsed: URL
  try {
    parsed = new URL(/^https?:\/\//i.test(value) ? value : `https://${value}`)
  } catch {
    return null
  }
  if (!(parsed.hostname === "reed.co.uk" || parsed.hostname.endsWith(".reed.co.uk"))) return null
  const match = parsed.pathname.match(/\/(\d+)\/?$/)
  return match?.[1] ?? null
}
