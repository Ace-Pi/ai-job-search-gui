#!/usr/bin/env python3
"""Triage upstream commits this fork has not picked up yet.

Emits a Markdown report that sorts the behind-list into "worth reviewing" vs
"probably skip", so a human decides what to merge/port. It never merges,
pushes, or edits application code - it reads git history and prints, optionally
writing a bounded issue digest with --issue-body. This is the
deliberate report/act boundary: on a fork "applies cleanly" is not "correct" -
a commit for portals the fork dropped can cherry-pick fine and still be wrong,
and that silent-wrong case is worse than a conflict. So the report stops at
ready-to-run cherry-pick lines; a human runs them.

This is the commit-level companion to check_upstream_updates.py. That tool
answers "which of my personalized framework files changed" (version stamps);
this one answers "which upstream commits deserve my attention" (commit history).
Two tools, two questions - each cross-references the other in its output.

Two signals drive the sort:

1. Already applied? A cherry-pick lands with a NEW sha but the same patch, so a
   raw sha comparison misreports it as missing. We compute git patch-ids for the
   fork-only commits and treat any upstream commit whose patch-id
   matches as already applied. A matching subject with a different patch may be a
   conflict-resolved port or an unrelated change: keep it as a distinct verify
   reason in the advisory skip list, never as proof of a cherry-pick.

2. Relevant to this fork? A commit that only touches files this fork deleted
   (e.g. removed demo portals) is almost certainly N/A. We check each commit's
   touched paths against HEAD and the shared base: a genuinely new upstream
   path is worth reviewing, rather than a file the fork chose to remove. A new
   file inside a directory the fork removed (a test added to a dropped portal)
   counts as removed too.

Usage: python tools/upstream_triage.py [--remote upstream] [--branch master]
Exits 0 always (a report, not a gate). Prints a note to stderr and exits 0 if
the upstream ref is unavailable, so a scheduled job degrades gracefully.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import shlex
import subprocess
import sys


# Stay below GitHub's 65,536-character ceiling even if it counts UTF-8 bytes.
ISSUE_BODY_LIMIT = 60_000


def issue_body(summary, review, skip, slug, run_url):
    """Bound presentation only; classification and full-report output are unchanged."""
    footer = (
        "\n\nFull details and suggested commands are in the **upstream-triage-report** "
        "artifact on the [workflow run](" + run_url + ").\n"
        "_Monitoring only. Nothing was merged or applied; review and port by hand._\n"
    )
    lines = [summary, "", "Latest commits in the existing triage order; review candidates take priority."]
    # Reserve space for the footer, section headings and omitted-row counts.
    remaining = ISSUE_BODY_LIMIT - len(("\n".join(lines) + footer).encode("utf-8")) - 1024

    def cell(value, limit):
        value = " ".join(value.split())
        if len(value) > limit:
            value = value[:limit - 1] + "…"
        return value.replace("|", "\\|").replace("`", "'")

    for heading, commits, cap in (("Worth reviewing", review, 50), ("Probably skip", skip, 10)):
        lines.extend(["", f"### {heading} ({len(commits)})", ""])
        shown = 0
        for short, sha, subj, detail in commits[:cap]:
            if isinstance(detail, list):
                detail = ", ".join(detail[:4]) or "new/shared paths"
            row = f"- {commit_cell(short, sha, slug)} {cell(subj, 240)} — {cell(detail, 240)}"
            size = len((row + "\n").encode("utf-8"))
            if size > remaining:
                break
            lines.append(row)
            remaining -= size
            shown += 1
        if not commits:
            lines.append("_None._")
        elif shown < len(commits):
            lines.append(f"_Showing {shown} of {len(commits)}; see the full report for the rest._")
    body = "\n".join(lines) + footer
    if len(body.encode("utf-8")) > ISSUE_BODY_LIMIT:
        raise ValueError("Issue summary metadata exceeds the size limit")
    return body


def _force_utf8_output() -> None:
    """Write UTF-8 whatever the host's default encoding is.

    A piped stdout on Windows defaults to the ANSI code page (cp1252 on most
    Western installs), so printing a commit subject or author outside it
    raised UnicodeEncodeError before the report could be emitted.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8")


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True
    ).stdout


def rev_list(range_spec: str) -> list[str]:
    out = git("rev-list", "--no-merges", "--topo-order", range_spec).strip()
    return out.splitlines() if out else []


def patch_id(sha: str) -> str | None:
    """Stable patch-id for a commit, or None if it has no diff."""
    show = subprocess.run(
        ["git", "show", sha], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True
    ).stdout
    r = subprocess.run(
        ["git", "patch-id", "--stable"], input=show, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    line = r.stdout.strip()
    return line.split()[0] if line else None


def subject(sha: str) -> str:
    return git("show", "-s", "--format=%s", sha).strip()


def files_touched(sha: str) -> list[str]:
    out = git("show", "--name-only", "--format=", sha).strip()
    return [f for f in out.splitlines() if f]


def path_exists(path: str, ref: str = "HEAD") -> bool:
    # Read committed trees, rather than uncommitted files in the working tree.
    r = subprocess.run(
        ["git", "cat-file", "-e", f"{ref}:{path}"], capture_output=True
    )
    return r.returncode == 0


def in_removed_dir(path: str, base: str) -> bool:
    """Whether a path absent from HEAD and base sits in a directory the fork removed.

    The nearest ancestor directory decides: one HEAD still has means the path is
    new in a directory the fork kept; one only the base has means the fork
    deleted the tree the path would land in. Directories in neither are new
    upstream too, so the walk goes on up to the root.
    """
    parts = path.split("/")[:-1]
    for depth in range(len(parts), 0, -1):
        parent = "/".join(parts[:depth])
        if path_exists(parent):
            return False
        if path_exists(parent, base):
            return True
    return False


def remote_slug(remote: str) -> str | None:
    """owner/repo for a GitHub remote, or None if it can't be parsed."""
    try:
        url = git("remote", "get-url", remote).strip()
    except subprocess.CalledProcessError:
        return None
    for sep in ("github.com/", "github.com:"):
        if sep in url:
            path = url.split(sep, 1)[1]
            return path[:-4] if path.endswith(".git") else path
    return None


def load_wontport(path: str) -> list[str]:
    """SHA prefixes the fork has decided never to port; missing file -> []."""
    try:
        with open(path, encoding="utf-8") as f:
            raw = f.read()
    except FileNotFoundError:
        return []
    entries = []
    for line in raw.splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            entries.append(line)
    return entries


def commit_cell(short: str, sha: str, slug: str | None) -> str:
    if slug:
        return f"[`{short}`](https://github.com/{slug}/commit/{sha})"
    return f"`{short}`"


def main() -> int:
    _force_utf8_output()
    ap = argparse.ArgumentParser()
    ap.add_argument("--remote", default="upstream")
    ap.add_argument("--branch", default="master")
    ap.add_argument("--wontport", default=".github/upstream-wontport.txt")
    ap.add_argument("--issue-body", type=Path, help="also write a bounded issue digest here")
    ap.add_argument("--run-url", default="", help="workflow run containing the full-report artifact")
    args = ap.parse_args()
    if args.issue_body and not args.run_url:
        ap.error("--issue-body requires --run-url")

    def write_issue(summary, review=(), skip=()):
        if args.issue_body:
            args.issue_body.write_text(
                issue_body(summary, review, skip, slug, args.run_url), encoding="utf-8"
            )
    ref = f"{args.remote}/{args.branch}"
    slug = remote_slug(args.remote)
    wontport = load_wontport(args.wontport)

    try:
        git("rev-parse", "--verify", ref)
    except subprocess.CalledProcessError:
        print(
            f"note: {ref} not available (add the remote and fetch it first); "
            "nothing to triage.",
            file=sys.stderr,
        )
        print(f"_Upstream ref `{ref}` was not available when this ran._")
        write_issue(f"_Upstream ref `{ref}` was not available when this ran._")
        return 0

    behind = rev_list(f"HEAD..{ref}")
    if not behind:
        print(f"Up to date with `{ref}`. Nothing to review. :white_check_mark:")
        write_issue(f"Up to date with `{ref}`. Nothing to review. :white_check_mark:")
        _print_crossref(args.remote, args.branch)
        return 0

    fork_only = rev_list(f"{ref}..HEAD")
    fork_patch_ids = {p for p in (patch_id(s) for s in fork_only) if p}
    fork_subjects = {}
    for fork_sha in fork_only:
        fork_subjects.setdefault(subject(fork_sha), fork_sha)
    try:
        common_base = git("merge-base", "HEAD", ref).strip()
    except subprocess.CalledProcessError:
        # Without shared history, absence cannot establish a deliberate deletion.
        common_base = None

    review: list[tuple[str, str, str, list[str]]] = []
    skip: list[tuple[str, str, str, str]] = []

    for sha in behind:
        subj = subject(sha)
        short = sha[:9]
        if patch_id(sha) in fork_patch_ids:
            skip.append((short, sha, subj, "already applied (cherry-picked)"))
            continue
        if subj in fork_subjects:
            match = fork_subjects[subj][:9]
            skip.append((short, sha, subj,
                         f"subject matches fork commit {match}, patch differs: verify"))
            continue
        if any(sha.startswith(e) for e in wontport):
            skip.append((short, sha, subj, "on the fork's won't-port list"))
            continue
        touched = files_touched(sha)
        relevant = [
            f for f in touched
            if path_exists(f)
            or common_base is None
            or not (path_exists(f, common_base) or in_removed_dir(f, common_base))
        ]
        # A commit whose only surviving footprint is the changelog is one whose
        # real change lives in files this fork removed - the code doesn't apply,
        # only a doc line would. Low signal; demote it.
        substantive = [f for f in relevant if f != "CHANGELOG.md"]
        if touched and not relevant:
            skip.append((short, sha, subj, "touches only files not in this fork"))
        elif relevant and not substantive:
            skip.append((short, sha, subj, "changelog-only footprint in this fork"))
        else:
            review.append((short, sha, subj, substantive))

    lines: list[str] = []
    lines.append(f"Upstream `{ref}` has **{len(behind)}** commit(s) this fork lacks: "
                 f"**{len(review)}** worth reviewing, **{len(skip)}** probably skippable.")
    lines.append("")
    lines.append("_This is a triage report. Nothing was merged - review and port by hand._")
    lines.append("")

    lines.append("### Worth reviewing")
    if review:
        lines.append("")
        lines.append("| Commit | Subject | Relevant files it touches |")
        lines.append("|---|---|---|")
        for short, sha, subj, present in review:
            shown = ", ".join(f"`{p}`" for p in present[:4]) or "_(new/shared paths)_"
            if len(present) > 4:
                shown += f" +{len(present) - 4} more"
            lines.append(f"| {commit_cell(short, sha, slug)} | {subj} | {shown} |")
        # Ready-to-run cherry-pick lines - still information, not action. The
        # report stops here on purpose; a human runs (and verifies) these.
        lines.append("")
        lines.append("<details><summary>Ready-to-run cherry-picks (review each before running)</summary>")
        lines.append("")
        lines.append("```bash")
        # Report rows stay newest first; commands must apply ancestors first.
        for short, sha, subj, _ in reversed(review):
            lines.append(f"git cherry-pick {sha}  # {subj}")
        lines.append("```")
        lines.append("")
        lines.append("</details>")
    else:
        lines.append("")
        lines.append("_None._")
    lines.append("")

    lines.append("### Probably skip")
    if skip:
        lines.append("")
        lines.append("| Commit | Subject | Why |")
        lines.append("|---|---|---|")
        for short, sha, subj, why in skip:
            lines.append(f"| {commit_cell(short, sha, slug)} | {subj} | {why} |")
    else:
        lines.append("")
        lines.append("_None._")

    print("\n".join(lines))
    write_issue(lines[0], review, skip)
    _print_crossref(args.remote, args.branch)
    return 0


def _print_crossref(remote: str, branch: str) -> None:
    print()
    print(
        "_For personalized-file version stamps (which methodology files changed), "
        f"run `python tools/check_upstream_updates.py --remote {shlex.quote(remote)} --branch {shlex.quote(branch)}`._"
    )


if __name__ == "__main__":
    sys.exit(main())
