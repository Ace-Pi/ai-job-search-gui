# Codex GUI community adaptation

This repository is a community-maintained graphical interface and Codex compatibility layer for the original AI Job Search project. It starts from the clean upstream source snapshot recorded in [UPSTREAM_BASE.txt](UPSTREAM_BASE.txt). The source commit is 64 commits after the nearest upstream tag, v1.7.3.

The original project remains the source of truth for job-search workflows, candidate setup, templates, and portal instructions. The Codex skills in .agents are thin entry points to the canonical workflow specifications in .claude; they translate runtime syntax and do not copy the framework's workflow logic.

## Maintenance boundaries

| Area | Maintained by |
|---|---|
| Original job-search framework, workflow rules, setup methodology, generic CV and letter templates | The original AI Job Search project and its contributors |
| Portal search skills, portal APIs, portal-specific dependencies, and credential requirements | The original portal maintainers or the user who configures a portal |
| This graphical interface, Codex entry points, local approval controller, background workflow execution, document bridge, and fictional Demo Mode | Maintainers of this community adaptation |
| The user's profile, search preferences, credentials, tracker, applications, and private documents | The user |

This adaptation does not promise support for job-board scrapers, portal integrations, portal APIs, or the upstream job-search framework. It adds no Reed integration or other country-specific portal. The portal skills already present in the pinned upstream snapshot are retained as upstream files; this adaptation does not take ownership of maintaining them.

## Configure job portals

Configure your own portals and search preferences in your private workspace using the original project's setup and portal instructions:

- [Original setup guide](SETUP.md)
- [Original add-portal workflow](.claude/commands/add-portal.md)
- [Add-portal instructions in the original project repository](https://github.com/ai-job-search-dev/ai-job-search/blob/master/.claude/commands/add-portal.md)

The frontend reads the vacancies saved by the original workflow in job_scraper/seen_jobs.json and displays their saved fields, including the portal label when present. It does not call or assume a particular job board. If no vacancies are saved, it asks you to configure or enable a portal and run /scrape.

The GUI itself needs its own Node.js dependencies. Portal CLI dependencies and API credentials are separate: only configure or install the dependencies a portal you choose requires, following that portal's original instructions. No provider API key is bundled with this adaptation. Keep any credentials in your private local environment as directed by the upstream add-portal workflow; never put them in this public source tree.

## Try the interface

Install the GUI dependencies once, then start the local frontend:

~~~sh
npm install
python3 tools/start_local_frontend.py
~~~

A new installation opens in Demo Mode. Demo Mode uses fictional records, is read-only, and requires neither a candidate profile nor portal credentials. It does not read the configured Live workspace.

For Live mode, first complete the original setup in a private local workspace, then point the frontend at that workspace:

~~~sh
python3 tools/start_local_frontend.py --mode live --workspace /absolute/path/to/private/workspace
~~~

The frontend reads that workspace's local records and documents. Codex workflow actions remain disabled unless you explicitly enable them with the local launcher and have the Codex app-server available. Keep the workspace containing your personal profile and application data private; do not commit it to a public repository.

See [the local frontend guide](tools/README_LOCAL_FRONTEND.md) and [the Codex workflow guide](tools/README_APPSERVER_WORKFLOW.md) for details.

## Check for upstream changes safely

The pinned source commit is listed in UPSTREAM_BASE.txt. In a clone of this adaptation, add the original source as a read-only comparison remote once, then fetch and inspect the diff:

~~~sh
git remote add original-ai-job-search https://github.com/MadsLorentzen/ai-job-search.git
git fetch original-ai-job-search master
git log --oneline 83c788d779b74522bb346145ef675b984bf2d3f7..FETCH_HEAD
git diff --stat 83c788d779b74522bb346145ef675b984bf2d3f7 FETCH_HEAD
git diff 83c788d779b74522bb346145ef675b984bf2d3f7 FETCH_HEAD
~~~

If that remote name already exists, verify its URL with git remote get-url before fetching. Fetching stores Git objects and updates FETCH_HEAD; the log and diff commands only report changes. They do not merge upstream commits, edit frontend files, or access the user's separate private workspace. The archive intentionally contains no Git history from the working copy used to prepare it.

Treat any update as a new clean-source preparation: review the upstream changes, start from a fresh upstream checkout, and reapply or port this adaptation's files deliberately. Keep users' private workspaces separate from that process. The original [SETUP.md section on upstream updates](SETUP.md#8-pulling-upstream-updates-into-your-fork) remains intact for users maintaining a personal fork of the original framework.

## Attribution

The original MIT licence and its copyright notice are retained in [LICENSE](LICENSE). This community adaptation is independent of the original maintainers; upstream project links and instructions are provided for attribution and configuration guidance.
