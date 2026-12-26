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

## Foreground and process managers (Linux)

On Linux, the default command still builds the UI and starts a detached background
service. For a terminal or a non-interactive process manager, keep the launcher attached with:

```bash
/usr/bin/python3 /absolute/path/to/ai-job-search/tools/start_local_frontend.py --foreground --no-browser
```

Use the actual absolute project path. On a standard Linux Python installation,
`python3` also works; the launcher requires the standard `ctypes` module, Linux
`/proc`, and PID descriptor support (Python 3.9+ and Linux 5.3+). Node/npm and the
frontend dependencies must already be installed and available on the manager's
`PATH`. The working directory can be anywhere. No terminal or stdin is needed.
`--no-browser` prevents a browser launch. All existing workspace, mode, and
workflow options also work with `--foreground`.

In foreground mode, build and service logs go to stdout/stderr and the launcher
stays running until the bridge exits. Ctrl+C (SIGINT), SIGTERM, and `--stop`
shut down the service and its owned children, including children in separate
process sessions. The bridge gets up to 18 seconds to record interrupted Codex
turns, followed by bounded child cleanup. Allow at least 30 seconds before a
process manager force-kills the launcher. Signal exits use status 130 for
SIGINT and 143 for SIGTERM; startup errors return a nonzero status. Mode
switches keep the same managed service and launcher alive.

`--stop` works for both launch modes and waits for shutdown to finish before
reporting success. The PID file records the supervisor and is removed after
cleanup; the saved JSON configuration and logs remain. Background logs go to
`workflow_runs/frontend/service-PORT.log`. The per-port `.lock` file remains on
disk intentionally; the operating system releases its lock when the supervisor
exits. A stale lock file does not prevent restarting.

Concurrent starts are locked per port. A matching background launch reports
that the service is already running. Foreground mode refuses an existing
service because it cannot take ownership of that process. A busy port or a
service with a different workspace/configuration causes a clear error without
stopping its owner. Use `--port 8766` (also on `--stop`) to choose another port.
Build failures and readiness timeouts clean up owned children and PID files.
SIGKILL or a power failure cannot run cleanup; use SIGTERM for a managed stop.

Run the launcher and existing backend regression tests with a complete Linux
Python installation:

```bash
/usr/bin/python3 -m unittest tests.test_start_local_frontend tests.test_frontend_runtime tests.test_local_bridge tests.test_appserver_workflow
npm test
```

These tests need permission to open loopback sockets. They exercise real
foreground/background startup, signals, duplicate and conflicting launches,
startup failure cleanup, descendant cleanup, and the existing mode/workflow
contracts without contacting employers or running a real Codex turn.

On other platforms, the existing background launcher remains available;
foreground supervision requires Linux.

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

## Workspace layout

The Dashboard puts recent vacancies and application progress first. Sector
charts show the top three by default; choose **View full breakdown** for every
sector or expand **More application insights** for the funnel and yearly counts.

Jobs and Applications show a readable list beside the selected record on wide
screens. Select a company/role to inspect its details. **More filters** keeps the
additional search controls available. Jobs can still be rejected or restored
using the action below the detail panel in Live mode.

Documents groups existing files by application. Select an application folder,
then select one of its files to preview it beside the list. **Expand preview**
opens the larger viewer. Unassigned files and unavailable tracker references
remain explicitly marked; the layout does not infer document submission.

**Spacing** switches between Comfortable and Compact rows. **Width** switches
between a balanced reading width and the full available screen width. These
view preferences are saved in this browser only. On narrower screens the list
and detail stack vertically, and navigation keeps visible text labels on phones.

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
