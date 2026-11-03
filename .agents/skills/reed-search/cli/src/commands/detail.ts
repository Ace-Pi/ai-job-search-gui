import {
  ReedApiError,
  apiGet,
  asRecord,
  field,
  normalizeJob,
  normalizeReedId,
  writeError,
} from "../helpers.js"

export interface DetailOptions {
  id: string
  format: "json" | "plain"
}

export async function runDetail(options: DetailOptions): Promise<number> {
  const id = normalizeReedId(options.id)
  if (!id) {
    writeError("Could not read a Reed job ID from the supplied value", "BAD_ID")
    return 1
  }
  try {
    const response = await apiGet(`/jobs/${encodeURIComponent(id)}`)
    const row = asRecord(response)
    if (!row || Object.keys(row).length === 0) {
      writeError("Reed returned an empty job detail", "NOT_FOUND")
      return 1
    }
    const job = normalizeJob({ ...row, jobId: field(row, "jobId", "idJob", "IdJob", "id") ?? id })
    if (!job) {
      writeError("Reed returned job details without a title", "INVALID_RESPONSE")
      return 1
    }
    if (options.format === "json") process.stdout.write(JSON.stringify(job, null, 2) + "\n")
    else {
      const lines = [
        job.title,
        `${job.company ?? "—"} · ${job.location ?? "—"}`,
        job.salary ? `Salary: ${job.salary}` : "",
        job.employmentType ? `Employment: ${job.employmentType}` : "",
        job.deadline ? `Expiry date: ${job.deadline}` : "",
        "",
        job.description ?? "(no description)",
        "",
        `URL: ${job.url}`,
        job.externalUrl ? `External application URL: ${job.externalUrl}` : "",
      ].filter((line) => line !== "")
      process.stdout.write(lines.join("\n") + "\n")
    }
    return 0
  } catch (error) {
    const message = error instanceof Error ? error.message : "Unexpected Reed API error"
    const code = error instanceof ReedApiError ? error.code : "DETAIL_FAILED"
    writeError(message, code)
    return 1
  }
}
