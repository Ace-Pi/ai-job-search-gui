# Local app-server approval foundation

`appserver_workflow.py` is the local workflow controller for the future Prepare
Application UI. It starts the installed Codex app-server as a child process and
invokes the existing `job-application-assistant` and `apply` skills. Codex
Desktop does not need to be visible. The local service must remain running;
closing a browser event stream does not stop a Codex turn.

Start it with:

```bash
python3 tools/appserver_workflow.py serve
```

The service binds only to `127.0.0.1:8765`. A later frontend served from another
local origin can be allowed explicitly with `--allowed-origin`, for example
`--allowed-origin http://127.0.0.1:3000`. Requests from non-local origins and
non-loopback Host headers are rejected. The frontend must send an
`Idempotency-Key` when it creates a run.

The controller resolves `codex` from `PATH`. If the executable is installed
elsewhere, set `AI_JOB_SEARCH_CODEX_APP_SERVER` to its path before starting the
frontend or controller. If it cannot be resolved, workflow setup reports how
to install Codex or configure that variable; the read-only interface remains
available.

## Run flow

1. `POST /runs` accepts one pasted posting or an `http(s)` posting URL. Pasted
   text passes through `tools/posting_guard.py` before Codex reads it. Flagged
   text waits for `continue_with_posting` or `skip`.
2. URL retrieval runs as a separate read-only step. As soon as the posting passes
   the integrity gate, the cleaned text and findings are handed to the fit step.
   Retrieval and fit share the existing 300-second budget. If that budget expires
   after a clean handoff, the failed run keeps the checked posting so Retry can
   evaluate it without fetching the page again.
3. Codex evaluates the checked posting in a read-only app-server turn. A
   structured fit assessment is saved under the private
   `workflow_runs/appserver_runs/` area. The run waits in `awaiting_fit_approval`.
   `GET /runs/{id}/assessment` returns the full assessment.
4. `POST /runs/{id}/business-approval` with `approve_drafting` starts a new turn
   in the same Codex thread. `skip` cancels the workflow. An eligibility or
   required-language failure disables drafting.
5. Drafting, independent review, PDF compilation, page-count, layout, visual,
   ATS, keyword, grounding, budget, and retry checks must all report success.
   Draft-turn writable roots exclude the tracker and application archive.
   If the independent-review stage alone exhausts its budget, the activity
   panel can offer one review-only continuation on the preserved drafts. It
   uses a new `workflow_runs/<id>/review-retry-1` budget directory and a
   600-second review limit; the original diagnostics remain intact. It does not
   bypass the independent reviewer or any later document check.
6. Only after those checks pass does a separate same-thread turn get writable
   access for `job_search_tracker.csv` and the expected posting archive path. The
   workflow is `completed` only after that turn reports a drafted record and an
   archive written or retained. There is no submission or employer-contact
   endpoint.

The recording sandbox takes directory roots: the project directory (where the
tracker lives) and the posting archive directory. Passing either output file as
a root causes Bubblewrap's "Not a directory" failure before tools can run.
The recording prompt restricts writes to canonical Step 6b's tracker and posting
archive; the directory sandbox itself does not enforce that file-level scope.

Native Codex approvals are separate from the business fit decision. Prepare
Application runs each read, draft, and recording turn without per-operation
prompts inside that phase's workspace sandbox. Its fit and drafting decisions
remain explicit, while a command that needs privileges beyond the current
sandbox is denied. Find Jobs and Rank Jobs also run without per-operation
prompts inside their action-specific workspace sandbox. Their writable root for saved vacancy state is the
`job_scraper` directory: app-server writable roots must be directories, and
using the `seen_jobs.json` file itself causes protected mount setup to fail.
An operation that needs to widen the sandbox is denied and the run fails with a
diagnostic. Other workflows can expose pending native requests
through the run response and event stream; post `approve` or `deny` to
`/runs/{id}/approvals/{approvalId}`. Approvals are limited to one operation;
session-wide and persistent policy changes are never issued. Unsupported or
stale requests fail closed. Clear submission/contact requests and writes beyond
the active phase's sandbox roots are denied. If a run ends while a native or
user-input request is pending, the request is discarded and recorded in the
event history rather than left as an actionable card.

Codex user-input callbacks are surfaced separately at
`/runs/{id}/user-input/{requestId}`. This preserves the workflow's other user
questions without treating them as either native tool approval or fit approval.

## API

- `POST /runs` body: `{"posting":"..."}`; optional `Idempotency-Key` header.
- `GET /runs` lists runs; `GET /runs/{id}` returns state and concise event log.
- `GET /runs/{id}/assessment` returns the full assessment or pending integrity
  findings.
- `GET /runs/{id}/verification` returns the bounded draft-check and record-turn
  manifests.
- `GET /runs/{id}/events?after=0` streams progress as server-sent events.
- `POST /runs/{id}/business-approval` body: `{"decision":"approve_drafting"}`
  or `{"decision":"skip"}`. Integrity confirmation uses
  `continue_with_posting` when that state is shown.
- `POST /runs/{id}/approvals/{approvalId}` body: `{"decision":"approve"}` or
  `{"decision":"deny"}`.
- `POST /runs/{id}/user-input/{requestId}` body contains answers keyed by the
  app-server question IDs.
- `POST /runs/{id}/cancel` body: `{}`. Active turns are interrupted through
  `turn/interrupt` using the stored thread and current turn IDs.
- `POST /runs/{id}/repair-drafts` body: `{}`. After failed draft validation,
  explicitly request one repair session in the same approved thread. The
  original validation report and stage logs are preserved; the repair uses
  `workflow_runs/{id}/repair-1` with the canonical stage limits. It cannot run
  alongside another workflow, bypass an exhausted limit, repeat, or resume
  after recording started. Every required check must pass before recording.
- `POST /runs/{id}/review-retry` body: `{}`. Available once when independent
  review exhausted its recorded budget before document checks or recording.
  It reuses the saved source drafts, approved fit assessment, and cleaned
  posting, then runs a fresh independent review with a 600-second limit and the
  remaining mandatory document checks. It preserves the original report and
  budget files and cannot repeat or run alongside another workflow.
- `POST /runs/{id}/continue-recording` body: `{}`. The activity panel exposes
  **Continue recording** when verified drafts reached an unfinished recording
  step. It invokes the same canonical Step 6b in the same thread, with its
  existing tracker matching and archive-retention rules. It does not reassess
  eligibility or regenerate documents. The saved verification is rechecked
  before starting; concurrent continuation requests are rejected.
- `POST /runs/{id}/retry-fit` body: `{}`. Available only for a failed or
  interrupted fit assessment before drafting approval. It reuses a clean saved
  posting handoff when available; otherwise it starts again from the saved
  vacancy. The activity panel exposes **Retry fit assessment** for eligible
  runs.

When independent review stops at its time limit, the activity panel offers one
**Retry review and continue** action on the saved drafts. Other eligible draft
validation failures can show **Repair drafts and continue**. The panel shows
the saved documents and a summary of the blocker. A false check
means it did not pass or was not performed; it does not necessarily identify
another failure. If the repair cannot finish, the panel explains that the
repair or review-retry attempt was used and directs the user to the saved drafts
for further help.
When recording stops, **Why it stopped** shows the recording result; the earlier
document validation summary is displayed separately. An unverified eligibility
note in that earlier summary is not a new eligibility failure.

## Persistence and recovery

The JSON ledger at `workflow_runs/appserver_ledger.json` contains run and turn
IDs, states, timestamps, bounded event metadata, idempotency fingerprints,
approval metadata, and artifact/result paths. Posting text, fit reports, and
verification manifests live in per-run files below
`workflow_runs/appserver_runs/`; neither area is an application record. The
existing tracker CSV, search JSON, and application document files remain the
application records.

On restart, a run interrupted during a Codex turn or native/user-input request
becomes `interrupted`. Pending app-server approval IDs are discarded and never
replayed. Fit decisions already waiting in `awaiting_fit_approval` remain
pending. Queued runs remain queued and may begin after restart when no earlier
run still owns the single active slot.

## Integration status

Automated fixture tests exercise the approval, recovery, and API paths without
live Codex turns or writes to candidate records. A controlled app-server run in
a disposable fictional workspace exercised the frontend action, read-only fit
assessment, explicit drafting approval, native tool approval, independent
reviewer delegation, CV and cover-letter PDF compilation, required document
checks, and drafted tracker/archive recording. That historical run predates the
current no-prompt policy for commands inside the apply phase sandbox. Its
fictional tracker row is `drafted`; no application was submitted and no employer
was contacted. The workspace contained only fictional data and documents. Fit
approval remains an explicit user decision. Before using a real workspace,
confirm the local service is pointed at the intended private runtime workspace
and keep workflow actions disabled until that configuration is verified.

If reviewer delegation or any required verifier is missing, the draft turn must
report a failed or needs-attention result and the controller will not start the
record turn.
