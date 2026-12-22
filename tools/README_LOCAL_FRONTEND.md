# Local AI Job Search frontend

The React/Vite frontend reads the existing tracker, saved vacancy JSON, company
research, and application files through `tools/local_bridge.py`. In Live mode,
it can also reject or restore saved vacancies. The bridge
serves the built UI and API from one loopback origin (`127.0.0.1:8765`).

The frontend is portal-neutral. It displays vacancy records saved in
`job_scraper/seen_jobs.json` by any compatible configured integration; it does
not make provider API calls or require provider credentials. If no records are
available, the interface points users to the original setup and add-portal
instructions. GUI dependencies are installed separately with `npm install`;
portal-specific dependencies and credentials remain optional and follow the
chosen portal's upstream instructions.

## Quick start

Build the UI, start the bridge as a detached local service, and open the browser
in Demo Mode:

```bash
python3 tools/start_local_frontend.py
```

Demo Mode reads only `demo-fixtures/`. It has fictional candidate and application
records, is read-only, and rejects all workflow actions. To stop a service
started by the launcher:

```bash
python3 tools/start_local_frontend.py --stop
```

The bridge runs independently of the browser. Its per-port runtime config, PID,
and log are kept in the gitignored `workflow_runs/frontend/` directory, so
services on different ports do not share PID files. A fresh installation starts
in Demo Mode without Codex authentication. The selector reports the backend's
authoritative mode and environment. Switching modes is a controlled service
restart; it does not copy or merge data. Switching is refused while any
workflow is queued, running, awaiting input, or awaiting approval. Interrupted
work is never resumed automatically.

## Live workspace

Pass an explicit private workspace path to view its existing records. The
workspace is the folder containing your saved tracker, vacancies, candidate
profile, and application documents:

```bash
python3 tools/start_local_frontend.py --mode live --workspace /path/to/private/ai-job-search
```

The workspace path and its environment label are trusted local launcher
configuration. The browser can request only Demo or Live and cannot provide a
filesystem path. To identify a disposable fictional integration workspace,
configure that label explicitly:

```bash
python3 tools/start_local_frontend.py --mode live --workspace /path/to/disposable-fictional-workspace --workspace-environment test
```

The frontend labels this `Test workspace`; it never infers that label from the
path or candidate/employer names. Test workspaces must be separate from the
project/private workspace.

Live mode leaves the application tracker, candidate profile, and documents
read-only. From the Jobs view, a vacancy can be rejected to hide it from the
current list and future ranking; its saved entry remains in `seen_jobs.json` so
scraping still recognizes it. Choose **All saved jobs** to restore a rejected
vacancy. Demo mode stays fully read-only. If the workspace is configured but
setup is incomplete, the frontend displays setup guidance and does not create a
Codex controller.

## Live workflows

The five action buttons are backed by the existing app-server controller in
`tools/appserver_workflow.py` and the existing allowlisted Codex skills. To
enable those actions against a configured private workspace:

```bash
python3 tools/start_local_frontend.py --mode live --workspace /path/to/private/ai-job-search --enable-workflows
```

Completing profile setup does not enable workflow execution. Without workflow
execution, the tracker, candidate profile, and documents remain read-only. The Find Jobs, Rank
Jobs, and application workflow actions stay disabled unless the managed frontend is explicitly started with
`--enable-workflows`. This opt-in is saved per port; to change it for an
already configured service, stop that port and start it again with the flag.

On a new installation, Live workflows also require the existing AI Job Search
setup to be complete. If setup is incomplete, the service can still open that
configured workspace, explains what to do, and does not start the Codex
controller. Completing setup and restarting enables the configured workflow
preference. Demo mode never constructs a controller and rejects run, approval,
and user-input APIs.

The browser does not accept skill names, shell commands, or free-form execution
requests. Workflow APIs accept only the five named actions with validated
inputs. The vacancy endpoint accepts only a saved vacancy key and a `reject` or
`restore` disposition. Both require same-origin loopback requests and
per-process tokens; every data, document, and workflow request is tied to the
current bridge instance. Stale requests are rejected after a mode restart. No
arbitrary filesystem endpoint is exposed.

Prepare Application starts with a read-only fit assessment and waits for an
explicit, versioned business approval before drafting. Its turns use a
phase-specific sandbox without per-command approval pauses; any operation that
needs access beyond that sandbox is denied. It uses saved posting text when
available, then a unique archived description, and falls back to the original
posting URL. URL retrieval hands the cleaned posting to fit evaluation as soon
as the integrity check finishes. If a fit run stops after saving a clean
handoff, Workflow Activity offers a retry that reuses that copy. Outcome
recording also shows a read-only proposal and waits for a separate approval
before the tracker or archive can be changed. Other native
Codex tool approvals are displayed as their exact operation. External
submissions, employer contact, and persistent permissions are never approved by
the controller.

The Codex app-server executable is resolved from `PATH`. If your Codex
installation is elsewhere, set `AI_JOB_SEARCH_CODEX_APP_SERVER` to the
executable path before launching the service. Missing Codex disables workflow
execution with a setup message; Demo and read-only Live remain available.

Codex turn completion is reported as an event only; each workflow must pass its
own required review and verification gates. The controller allows one active
workflow. Its ignored `workflow_runs/appserver_ledger.json` stores bounded
execution metadata, while inputs and results are kept under the ignored
`workflow_runs/appserver_runs/` directory.

### Recover a stopped application workflow

Open **Activity** to review the saved drafts and the reason a workflow stopped.
Depending on the completed checks, it can offer **Retry fit assessment**,
**Repair drafts and continue**, **Retry review and continue**, or
**Continue recording**. Each action preserves the earlier diagnostics and
keeps the existing approval and document-verification gates. A completed
application is saved as a draft; you still review and submit it yourself.
See [the workflow guide](README_APPSERVER_WORKFLOW.md) for limits and details.

## Development

```bash
npm install
npm run dev
```

When using Vite, API requests are proxied to the loopback bridge. Start Demo
Mode in another shell with `python3 tools/local_bridge.py --mode demo`; the
browser still uses one origin. This direct development server has no trusted
runtime configuration, so its mode selector is disabled. The development
frontend is served from `http://127.0.0.1:5173`.

The bridge only serves a frontend build inside this project, binds only to
`127.0.0.1`, and uses the existing CSV/JSON/PDF/LaTeX files as canonical data.
Generated build output and `node_modules/` are local development artifacts.
