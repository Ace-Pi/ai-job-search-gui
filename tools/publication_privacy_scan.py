#!/usr/bin/env python3
"""Fail closed when a public export contains personal data or private artifacts."""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SENSITIVE_NAMES = {
    "salary_data.json",
    "job_search_tracker.csv",
    "seen_jobs.json",
    "notion_sync.json",
    "linkedin_profile.pdf",
}
PRIVATE_TOP_LEVEL = {"gmail_sync", "reports", "workflow_runs"}
TEMPLATE_DIGESTS = {
    "CLAUDE.md": "88e5b99238df66101c5afb2b6afe411307894d9a3e69608478b2cbca2d7cf274",
    ".claude/skills/job-application-assistant/01-candidate-profile.md": "a948b9361f00aafb12cb76c8b519808576ea6cc3e6e72ebd8026a81745f924f0",
    ".claude/skills/job-application-assistant/02-behavioral-profile.md": "e7731231d76ae2ce18740422744fe78821df34ef1dc2e1bcdb90dcb567070a97",
    ".claude/skills/job-application-assistant/03-writing-style.md": "d76148b7bc803ff2954a0bcd839c0fca2999af1349ece3f020e70d2048a30f9f",
    ".claude/skills/job-application-assistant/04-job-evaluation.md": "3d1f08302536f7d6cfe117e08ea1bdaadce4b7d3177d63be30cc7eb34dcb718d",
    ".claude/skills/job-application-assistant/05-cv-templates.md": "b7bbe8c5f7fa56c6c3464170ccbc5d2cfef8eabcef9e7408d6f8b7a521178fbd",
    ".claude/skills/job-application-assistant/06-cover-letter-templates.md": "48500354d76490ea9cd48a0fd5be54d02496d8df297a2e4086c6e4e6bcacda78",
    ".claude/skills/job-application-assistant/07-interview-prep.md": "6d371db47d52c4c2521a931c9b19c9b7944a2053108dc266aa12bb9c6713741d",
    ".claude/skills/job-application-assistant/08-application-forms.md": "cbf4b833b6d4e9357b0128237d72c601414e375b55d17531f3fa3313a0ae81df",
    ".claude/skills/job-application-assistant/09-web-research.md": "cfa9317f6f1122b6a7efa7d324169c435a9c8ccb040bdef85eb243bad4fc6146",
    ".claude/skills/job-application-assistant/SKILL.md": "6452e8eff3ea5ee6295b007557018b7304ecb2ae1d5b01bb8742cdcbea3140ee",
    ".claude/skills/job-scraper/search-queries.md": "b5d5ec97a0fb18ff9e4c56ba609d72c36784533d5e61f3c486e8d5da9933e53f",
    "cv/main_example.tex": "54645495edc618ef829ed99f752b02cd296f156a590b750440722d8fb031fd80",
    "cover_letters/cover_example.tex": "b6408a865d110a63ebaf032a7a8bd403b5d1183f6835e0e886c5f2a042960628",
}
SECRET_PATTERNS = (
    re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
)
MACHINE_PATH_PATTERNS = (
    re.compile(r"(?<![\w.])/(?:home|Users|root)/[A-Za-z0-9._-]+(?:/[^\s\"'<>]*)?"),
    re.compile(r"(?i)\b[A-Z]:\\Users\\[^\\/\s\"'<>]+(?:\\[^\s\"'<>]*)?"),
)
SKIP_DIRECTORIES = {"node_modules", ".git", ".venv", "venv"}


def _pdf_text(path: Path) -> str:
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        result = subprocess.run([pdftotext, str(path), "-"], capture_output=True, check=False)
        if result.returncode == 0:
            return result.stdout.decode("utf-8", errors="replace")
        raise RuntimeError("PDF text extraction failed")
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError("install pypdf in an isolated test environment or provide pdftotext") from exc
    return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)


def scan(root: Path) -> tuple[int, list[str]]:
    root = root.resolve()
    findings: list[str] = []
    if (root / ".git").exists():
        findings.append(".git: private Git history or metadata is present")

    for relative, expected in TEMPLATE_DIGESTS.items():
        path = root / relative
        if not path.is_file():
            findings.append(f"{relative}: approved generic candidate template is missing")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            findings.append(f"{relative}: differs from the pinned generic upstream template")

    scanned = 0
    for path in root.rglob("*"):
        if any(part in SKIP_DIRECTORIES for part in path.relative_to(root).parts):
            continue
        if path.is_dir():
            if path.parent == root and path.name in PRIVATE_TOP_LEVEL:
                findings.append(f"{path.relative_to(root)}: private runtime or output directory is present")
            continue
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        scanned += 1
        name = path.name
        if name.casefold() in SENSITIVE_NAMES:
            findings.append(f"{relative}: private tracker, vacancy state, or profile data filename")
        if name == ".env" or (name.startswith(".env.") and name not in {".env.example", ".env.template"}):
            findings.append(f"{relative}: local credential file")
        if name.casefold().endswith((".log", ".log.1", ".log.old")):
            findings.append(f"{relative}: log output is not public source")
        if relative.startswith("documents/") and name != ".gitkeep" and relative != "documents/README.md":
            findings.append(f"{relative}: personal document archive content")
        if relative.startswith("cv/main_") and relative != "cv/main_example.tex":
            findings.append(f"{relative}: generated or personalized CV")
        if relative.startswith("cover_letters/cover_") and relative != "cover_letters/cover_example.tex":
            findings.append(f"{relative}: generated or personalized cover letter")

        try:
            raw = path.read_bytes()
        except OSError as exc:
            findings.append(f"{relative}: cannot read for privacy scan ({type(exc).__name__})")
            continue
        if path.name.casefold().endswith((".pdf", ".pdf.fixture")):
            try:
                text = _pdf_text(path)
            except Exception as exc:  # fail closed if a PDF cannot be inspected
                findings.append(f"{relative}: {exc}")
                continue
        elif b"\x00" not in raw:
            text = raw.decode("utf-8", errors="replace")
        else:
            continue
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                findings.append(f"{relative}: credential or private-key pattern detected")
                break
        for pattern in MACHINE_PATH_PATTERNS:
            if pattern.search(text):
                findings.append(f"{relative}: absolute machine-user path detected")
                break
    return scanned, findings


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=Path, default=ROOT, help="public export extraction to scan")
    args = parser.parse_args(argv)
    scanned, findings = scan(args.root)
    if findings:
        print("Public privacy scan failed:")
        for finding in findings:
            print(f"- {finding}")
        return 1
    print(f"Public privacy scan passed: {scanned} files inspected; no sensitive findings.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
