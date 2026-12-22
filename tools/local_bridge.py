#!/usr/bin/env python3
"""Loopback-only data bridge for the AI Job Search frontend.

The bridge exposes curated records, document previews and scoped workflow actions.
Live mode can reject or restore saved vacancies. Demo mode is pinned to
demo-fixtures and remains read-only; Live requires an explicit private workspace.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import hmac
import ipaddress
import json
import mimetypes
import os
import re
import secrets
import signal
import sys
import tempfile
import threading
import time
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlsplit
from zoneinfo import ZoneInfo

try:
    from tools.frontend_runtime import (
        load_runtime_config,
        save_runtime_config,
        setup_completion,
        validate_runtime_path,
    )
except ModuleNotFoundError:  # Supports the documented direct script invocation.
    from frontend_runtime import (
        load_runtime_config,
        save_runtime_config,
        setup_completion,
        validate_runtime_path,
    )

try:
    from tools.appserver_workflow import artifact_relative_path
except ModuleNotFoundError:  # Supports the documented direct script invocation.
    from appserver_workflow import artifact_relative_path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEMO_ROOT = PROJECT_ROOT / "demo-fixtures"
DEMO_TRACKER_FILE = "applications.csv"
DEMO_VACANCIES_FILE = "vacancies.json"
DEMO_PDF_FIXTURE_SUFFIX = ".fixture"
MAX_DOCUMENT_BYTES = 12 * 1024 * 1024
DOCUMENT_EXTENSIONS = {".pdf", ".tex", ".md", ".txt", ".docx"}
DATA_FILES = ("job_search_tracker.csv", "job_scraper/seen_jobs.json")
DOCUMENT_DIRS = ("cv", "cover_letters", "documents/applications")
RESEARCH_DIRS = ("company_research",)
STATUS_BUCKETS = {
    "drafted": "Drafted",
    "applied": "Active",
    "interview": "Interview",
    "offer": "Offer",
    "hired": "Hired",
    "rejected": "Rejected/Closed",
    "no_response": "Rejected/Closed",
    "offer_declined": "Rejected/Closed",
    "withdrawn": "Rejected/Closed",
}
FINAL_STATUSES = {"hired", "rejected", "no_response", "offer_declined", "withdrawn"}
STAGE_LABELS = {
    "Phone screen": re.compile(r"phone\s+screen", re.I),
    "Technical interview": re.compile(r"technical\s+interview", re.I),
    "Case interview": re.compile(r"case\s+interview", re.I),
    "Final round": re.compile(r"final\s+round", re.I),
    "Offer received": re.compile(r"offer\s+received", re.I),
}


def _handle_service_sigterm(signum, frame):
    raise KeyboardInterrupt


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (str, int, float)):
        return str(value).strip()
    return ""


def _norm(value: Any) -> str:
    return "".join(ch for ch in _text(value).casefold() if ch.isalnum())


def _safe_json(path: Path) -> tuple[Any, str | None]:
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return None, f"Could not read {path.name}: {type(exc).__name__}"


def _read_tracker(path: Path, warnings: list[str]) -> list[dict[str, str]]:
    if not path.is_file():
        warnings.append("Application tracker is not available.")
        return []
    try:
        with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
            reader = csv.DictReader(handle)
            rows = []
            for raw in reader:
                if not isinstance(raw, dict):
                    continue
                row = {str(key): _text(value) for key, value in raw.items() if key is not None}
                if any(row.values()):
                    rows.append(row)
            return rows
    except OSError:
        warnings.append("Application tracker could not be read.")
        return []


def _read_vacancies(path: Path, warnings: list[str]) -> list[dict[str, Any]]:
    if not path.is_file():
        warnings.append("Saved vacancy data is not available.")
        return []
    value, error = _safe_json(path)
    if error:
        warnings.append("Saved vacancy data is malformed or unavailable.")
        return []
    if isinstance(value, dict) and isinstance(value.get("seen"), dict):
        entries = value["seen"]
    elif isinstance(value, dict):
        entries = value
    else:
        warnings.append("Saved vacancy data has an unsupported shape.")
        return []
    result = []
    for key, entry in entries.items():
        if isinstance(entry, dict):
            result.append({"key": str(key), **entry})
    return result


def _safe_path(root: Path, relative: str, allowed_roots: tuple[str, ...]) -> Path | None:
    """Resolve a known relative path and reject traversal and every symlink."""
    if not isinstance(relative, str) or not relative or "\x00" in relative or "\\" in relative:
        return None
    raw_parts = relative.split("/")
    parsed = PurePosixPath(relative)
    if parsed.is_absolute() or any(part in {"", ".", ".."} for part in raw_parts):
        return None
    if not any(parsed.parts[0] == base.split("/")[0] for base in allowed_roots):
        return None
    candidate = root.joinpath(*parsed.parts)
    try:
        current = root
        for part in parsed.parts:
            current = current / part
            if current.is_symlink():
                return None
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(root.resolve(strict=True))
        if not resolved.is_file():
            return None
        if not any(_relative_under(resolved, root, base) for base in allowed_roots):
            return None
        return resolved
    except (OSError, ValueError, RuntimeError):
        return None


def _reference_state(root: Path, relative: str, *, demo: bool = False) -> str:
    if not relative or "\x00" in relative or "\\" in relative:
        return "unavailable"
    path = root / relative
    try:
        fixture_path = Path(str(path) + DEMO_PDF_FIXTURE_SUFFIX) if demo and relative.casefold().endswith(".pdf") else None
        if path.exists() or path.is_symlink() or (fixture_path is not None and (fixture_path.exists() or fixture_path.is_symlink())):
            return "unavailable"
    except OSError:
        return "unavailable"
    return "missing"


def _relative_under(path: Path, root: Path, allowed: str) -> bool:
    try:
        relative = path.relative_to(root.resolve(strict=True)).as_posix()
    except (ValueError, OSError):
        return False
    return relative == allowed or relative.startswith(allowed.rstrip("/") + "/")


def _iter_allowed_files(
    root: Path,
    directories: tuple[str, ...],
    extensions: set[str],
    *,
    include_demo_pdf_fixtures: bool = False,
) -> list[str]:
    found: list[str] = []
    for directory in directories:
        base = root / directory
        if not base.is_dir() or base.is_symlink():
            continue
        try:
            for path in base.rglob("*"):
                if path.is_symlink() or not path.is_file():
                    continue
                is_demo_pdf_fixture = include_demo_pdf_fixtures and path.name.casefold().endswith(".pdf.fixture")
                if path.suffix.lower() not in extensions and not is_demo_pdf_fixture:
                    continue
                try:
                    path.resolve(strict=True).relative_to(root.resolve(strict=True))
                except (OSError, ValueError):
                    continue
                relative = path.relative_to(root).as_posix()
                found.append(relative[:-len(DEMO_PDF_FIXTURE_SUFFIX)] if is_demo_pdf_fixture else relative)
        except OSError:
            continue
    return sorted(set(found), key=str.casefold)


def _archive_folder(company: str, role: str) -> str:
    # Mirrors documents/README.md: lowercase, spaces to underscores, then drop
    # every character except letters, digits, and underscores.
    combined = f"{company}_{role}".casefold().replace(" ", "_")
    cleaned = "".join(ch for ch in combined if ch.isalnum() or ch == "_")
    return re.sub(r"_+", "_", cleaned).strip("_")


def _classify(path: str) -> str:
    name = Path(path).name.casefold().replace("-", "_")
    stem = Path(path).stem.casefold().replace("-", "_")
    if "outcome" in stem:
        return "outcome_history"
    if "followup" in stem or "follow_up" in stem:
        return "follow_up_draft"
    if "interview" in stem:
        return "interview_preparation"
    if "review" in stem or "reviewer" in stem:
        return "independent_review"
    if "job_posting" in stem or "job_description" in stem:
        return "job_description"
    if "cover_letter" in stem or stem.startswith("cover_"):
        return "cover_letter_pdf" if Path(name).suffix == ".pdf" else "cover_letter_source"
    if stem.startswith("cv_") or stem.startswith("main_") or "resume" in stem:
        return "cv_pdf" if Path(name).suffix == ".pdf" else "cv_source"
    return "other"


def _doc_title(path: str, kind: str) -> str:
    title = Path(path).name
    labels = {
        "cv_pdf": "Tailored CV PDF",
        "cv_source": "CV LaTeX source",
        "cover_letter_pdf": "Cover-letter PDF",
        "cover_letter_source": "Cover-letter LaTeX source",
        "job_description": "Saved job description",
        "independent_review": "Independent review",
        "interview_preparation": "Interview preparation",
        "outcome_history": "Outcome history",
        "follow_up_draft": "Follow-up draft",
    }
    return labels.get(kind, title)


def _document_id(path: str) -> str:
    return "doc-" + hashlib.sha256(path.encode("utf-8")).hexdigest()[:16]


def _read_outcome(path: Path) -> dict[str, Any] | None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    stages: list[str] = []
    for line in text.splitlines():
        if not re.search(r"^\s*[-*]\s*\[[xX]\]", line):
            continue
        for label, pattern in STAGE_LABELS.items():
            if pattern.search(line):
                stages.append(label)
                break
    status_match = re.search(r"^\s*\*\*Status:\*\*\s*(.+?)\s*$", text, re.I | re.M)
    resolution_match = re.search(r"^\s*\*\*Date resolved:\*\*\s*(.+?)\s*$", text, re.I | re.M)
    notes_match = re.search(r"(?ms)^##\s+Notes\s*\n(.*?)(?=^##\s|\Z)", text)
    return {
        "status": status_match.group(1).strip() if status_match else "",
        "date_resolved": resolution_match.group(1).strip() if resolution_match else "",
        "interview_stages": stages,
        "notes": notes_match.group(1).strip() if notes_match else "",
    }


def _valid_url(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    parsed = urlsplit(value.strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.hostname) and not parsed.username and not parsed.password


def _research_for(company: str, root: Path, warnings: list[str]) -> dict[str, Any] | None:
    matches = []
    for relative in _iter_allowed_files(root, RESEARCH_DIRS, {".json"}):
        if _norm(Path(relative).stem) == _norm(company):
            path = _safe_path(root, relative, RESEARCH_DIRS)
            if path:
                matches.append(path)
    if len(matches) != 1:
        return None
    value, error = _safe_json(matches[0])
    if error or not isinstance(value, dict):
        warnings.append("Some company research could not be read.")
        return None
    sources = value.get("sources") if isinstance(value.get("sources"), dict) else {}
    cleaned_sources = {}
    for name, source in sources.items():
        if not isinstance(source, dict):
            continue
        url = source.get("url")
        cleaned_sources[str(name)] = {
            "url": url if _valid_url(url) else "",
            "notes": _text(source.get("notes")),
        }
    return {
        "company": _text(value.get("company")),
        "fetched_date": _text(value.get("fetched_date")),
        "sources": cleaned_sources,
    }


def _posting_for_job(job: dict[str, Any], store: "DataStore") -> str:
    """Use saved posting content first, with the original URL as fallback."""
    description = job.get("description")
    if isinstance(description, str) and description.strip():
        return description.strip()
    description_ids = job.get("description_document_ids", [])
    if isinstance(description_ids, list) and len(description_ids) == 1:
        document = store.document_bytes(description_ids[0])
        if document and document[0].get("extension") in {".md", ".txt"}:
            text = document[1].decode("utf-8", errors="replace").strip()
            if text:
                return text
    return job.get("url", "")


def _vacancy_view(raw: dict[str, Any], root: Path, warnings: list[str]) -> dict[str, Any]:
    key = _text(raw.get("key"))
    raw_id = _text(raw.get("id"))
    url = _text(raw.get("url"))
    url_ids = re.findall(r"\d{6,}", url)
    vacancy_id = raw_id or (url_ids[-1] if url_ids else key)
    location = _text(raw.get("location"))
    arrangement = _text(raw.get("work_arrangement"))
    if not arrangement:
        lowered = location.casefold()
        if "hybrid" in lowered:
            arrangement = "Hybrid"
        elif "remote" in lowered or "work from home" in lowered:
            arrangement = "Remote"
        elif "on-site" in lowered or "onsite" in lowered:
            arrangement = "On-site"
        else:
            arrangement = "Not stated"
    score = raw.get("rank_score")
    try:
        score = float(score) if score is not None and _text(score) else None
        if score is not None and not (0 <= score <= 100):
            score = None
        if score is not None and score.is_integer():
            score = int(score)
    except (TypeError, ValueError, AttributeError):
        score = None
    if not isinstance(raw.get("strengths"), list):
        strengths = []
    else:
        strengths = [_text(item) for item in raw["strengths"] if _text(item)]
    if not isinstance(raw.get("gaps"), list):
        gaps = []
    else:
        gaps = [_text(item) for item in raw["gaps"] if _text(item)]
    if arrangement == "Not stated":
        ranked_notes = " ".join(item for item in strengths if item).casefold()
        if re.search(r"\bhybrid\s+working\b", ranked_notes):
            arrangement = "Hybrid"
        elif re.search(r"\bremote\s+working\b", ranked_notes):
            arrangement = "Remote"
    description = ""
    for name in ("description", "job_description", "posting_text"):
        if isinstance(raw.get(name), str):
            description = raw[name]
            break
    eligibility = raw.get("eligibility_concerns")
    if not isinstance(eligibility, list):
        eligibility = []
    return {
        "vacancy_id": vacancy_id,
        "vacancy_key": key,
        "title": _text(raw.get("title")),
        "company": _text(raw.get("company")),
        "location": location,
        "work_arrangement": arrangement,
        "salary": _text(raw.get("salary")),
        "posted_date": _text(raw.get("posted_date")),
        "deadline": _text(raw.get("deadline")),
        "deadline_source": "saved vacancy" if _text(raw.get("deadline")) else "",
        "portal": _text(raw.get("portal")),
        "source": _text(raw.get("source")),
        "url": url if _valid_url(url) else "",
        "vacancy_status": _text(raw.get("status")) or "unknown",
        "quick_fit": _text(raw.get("fit")),
        "rank_score": score,
        "rank_verdict": _text(raw.get("rank_verdict")),
        "rank_date": _text(raw.get("rank_date")),
        "strengths": strengths,
        "gaps": gaps,
        "eligibility_concerns": [_text(item) for item in eligibility if _text(item)],
        "eligibility_verdict": _text(raw.get("eligibility_verdict") or raw.get("eligibility")),
        "language_gate": _text(raw.get("language_gate")),
        "location_verdict": _text(raw.get("location_verdict")),
        "description": description,
        "research": _research_for(_text(raw.get("company")), root, warnings),
        "first_seen": _text(raw.get("first_seen")),
    }


def _match_vacancy(row: dict[str, str], vacancies: list[dict[str, Any]]) -> dict[str, Any] | None:
    return _resolve_vacancy(row, vacancies)[0]


def _resolve_vacancy(row: dict[str, str], vacancies: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, str]:
    source = row.get("source", "").strip().rstrip("/").casefold()
    if source:
        matches = [v for v in vacancies if v.get("url", "").strip().rstrip("/").casefold() == source]
        if len(matches) == 1:
            return matches[0], "matched"
        if len(matches) > 1:
            return None, "ambiguous"
    row_job_ids = set(re.findall(r"\d{6,}", row.get("source", "")))
    if row_job_ids:
        matches = [v for v in vacancies if _text(v.get("vacancy_id")) in row_job_ids]
        if len(matches) == 1:
            return matches[0], "matched"
        if len(matches) > 1:
            return None, "ambiguous"
    company, role = _norm(row.get("company")), _norm(row.get("role"))
    if company and role:
        matches = [v for v in vacancies if _norm(v.get("company")) == company and _norm(v.get("title")) == role]
        if len(matches) == 1:
            return matches[0], "matched"
        if len(matches) > 1:
            return None, "ambiguous"
    return None, "unmatched"


class DataStore:
    def __init__(self, root: Path, mode: str, *, instance_id: str = "", workspace_environment: str | None = None):
        self.root = root.resolve()
        self.mode = mode
        self.instance_id = instance_id or secrets.token_urlsafe(18)
        self.workspace_environment = workspace_environment or ("demo" if mode == "demo" else "private")
        self.workspace_key = hashlib.sha256(str(self.root).encode("utf-8")).hexdigest()
        self._snapshot: dict[str, Any] | None = None
        self._documents: dict[str, dict[str, Any]] = {}
        self._document_lock = threading.Lock()
        self._vacancy_write_lock = threading.Lock()

    def set_vacancy_disposition(self, vacancy_key: str, disposition: str) -> dict[str, str]:
        """Soft-reject or restore one known vacancy without removing its history."""
        if self.mode != "live":
            raise PermissionError("Saved vacancies can only be changed in Live mode.")
        if not isinstance(vacancy_key, str) or not vacancy_key or len(vacancy_key) > 300 or any(ord(char) < 32 for char in vacancy_key):
            raise ValueError("vacancy_key is invalid")
        if not isinstance(disposition, str) or disposition not in {"reject", "restore"}:
            raise ValueError("disposition must be reject or restore")

        state_dir = self.root / "job_scraper"
        state_path = state_dir / "seen_jobs.json"
        if state_dir.is_symlink() or state_path.is_symlink():
            raise PermissionError("Saved vacancy data cannot be changed through a symbolic link.")
        try:
            state_dir.resolve(strict=True).relative_to(self.root.resolve(strict=True))
        except (OSError, ValueError) as exc:
            raise LookupError("Saved vacancy data is unavailable.") from exc

        with self._vacancy_write_lock:
            if not state_path.is_file() or state_path.is_symlink():
                raise LookupError("Saved vacancy data is unavailable.")
            try:
                document = json.loads(state_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                raise ValueError("Saved vacancy data is malformed or unavailable.") from exc
            seen = document.get("seen") if isinstance(document, dict) and "seen" in document else document
            if not isinstance(seen, dict):
                raise ValueError("Saved vacancy data has an unsupported shape.")
            entry = seen.get(vacancy_key)
            if not isinstance(entry, dict):
                raise LookupError("This vacancy is no longer saved. Refresh the page and try again.")

            changed = False
            if disposition == "reject":
                if _text(entry.get("status")).casefold() != "rejected":
                    entry["_ui_rejection_previous_status"] = _text(entry.get("status")) or "new"
                    entry["status"] = "rejected"
                    entry["_ui_rejected_at"] = datetime.now(ZoneInfo("UTC")).isoformat(timespec="seconds").replace("+00:00", "Z")
                    changed = True
            elif _text(entry.get("status")).casefold() == "rejected":
                previous = entry.pop("_ui_rejection_previous_status", "new")
                entry["status"] = previous if isinstance(previous, str) and previous else "new"
                entry.pop("_ui_rejected_at", None)
                changed = True

            if changed:
                descriptor, temporary = tempfile.mkstemp(dir=str(state_dir), prefix=".seen_jobs.", suffix=".tmp")
                try:
                    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                        json.dump(document, handle, ensure_ascii=False, indent=2)
                        handle.write("\n")
                        handle.flush()
                        os.fsync(handle.fileno())
                    os.replace(temporary, state_path)
                except BaseException:
                    Path(temporary).unlink(missing_ok=True)
                    raise

                with self._document_lock:
                    self._snapshot = None
                    self._documents = {}
            return {"vacancy_key": vacancy_key, "disposition": "rejected" if _text(entry.get("status")).casefold() == "rejected" else "current"}

    def snapshot(self, *, refresh: bool = False) -> dict[str, Any]:
        with self._document_lock:
            if self._snapshot is not None and not refresh:
                return self._snapshot
            self._documents = {}
            warnings: list[str] = []
            tracker_relative = DEMO_TRACKER_FILE if self.mode == "demo" else "job_search_tracker.csv"
            vacancies_relative = DEMO_VACANCIES_FILE if self.mode == "demo" else "job_scraper/seen_jobs.json"
            tracker_path = _safe_path(self.root, tracker_relative, (tracker_relative,))
            seen_path = _safe_path(self.root, vacancies_relative, (vacancies_relative,))
            if tracker_path is None:
                warnings.append("Application tracker is not available.")
                tracker_rows = []
            else:
                tracker_rows = _read_tracker(tracker_path, warnings)
            if seen_path is None:
                stored_state = self.root / vacancies_relative
                try:
                    stored_state_exists = stored_state.exists() or stored_state.is_symlink()
                except OSError:
                    stored_state_exists = True
                if stored_state_exists:
                    warnings.append("Saved vacancy data is unavailable. Check the local workspace file and its permissions.")
                else:
                    warnings.append(
                        "No saved vacancies yet. Configure and enable a portal using the original setup and add-portal instructions, then run /scrape. The frontend works with any compatible portal."
                    )
                raw_vacancies = []
            else:
                raw_vacancies = _read_vacancies(seen_path, warnings)
                if not raw_vacancies:
                    warnings.append(
                        "No vacancies have been saved yet. Run /scrape after configuring your portals, or add a portal using the original add-portal instructions."
                    )
            vacancies = [_vacancy_view(raw, self.root, warnings) for raw in raw_vacancies]

            folder_to_apps: dict[str, list[str]] = {}
            application_rows: list[dict[str, Any]] = []
            for index, row in enumerate(tracker_rows, 1):
                application_id = f"application:{index}"
                folder = _archive_folder(row.get("company", ""), row.get("role", ""))
                folder_to_apps.setdefault(folder, []).append(application_id)
                application_rows.append({
                    "application_id": application_id,
                    "tracker_row": index,
                    "archive_folder": folder,
                    "company": row.get("company", ""),
                    "role": row.get("role", ""),
                    "sector": row.get("sector", ""),
                    "role_type": row.get("role_type", ""),
                    "channel": row.get("channel", ""),
                    "application_status": row.get("status", ""),
                    "fit_rating": row.get("fit_rating", ""),
                    "date": row.get("date", ""),
                    "deadline": row.get("deadline", ""),
                    "contact_person": row.get("contact_person", ""),
                    "notes": row.get("notes", ""),
                    "source": row.get("source", "") if _valid_url(row.get("source", "")) else "",
                    "cv_file": row.get("cv_file", ""),
                    "cover_letter_file": row.get("cover_letter_file", ""),
                    "vacancy_id": None,
                    "vacancy_match": "unmatched",
                    "outcome": None,
                    "documents": [],
                    "missing_documents": [],
                    "_folder": folder,
                    "_row": row,
                })

            # Explicit vacancy URL/ID matches precede unique company+role matches.
            for application in application_rows:
                raw_row = application["_row"]
                matched, match_status = _resolve_vacancy(raw_row, vacancies)
                if matched:
                    application["vacancy_id"] = matched["vacancy_id"]
                    application["vacancy_match"] = "matched"
                else:
                    application["vacancy_match"] = match_status

            docs = self._collect_documents(application_rows, folder_to_apps)
            for application in application_rows:
                row = application.pop("_row")
                application.pop("_folder")
                application["documents"] = [doc for doc in docs if application["application_id"] in doc["application_ids"]]
                for field, label in (("cv_file", "CV"), ("cover_letter_file", "Cover letter")):
                    reference = row.get(field, "")
                    if reference and not any(doc["path"] == reference for doc in application["documents"]):
                        application["missing_documents"].append({
                            "label": label,
                            "reference": reference,
                            "state": _reference_state(self.root, reference, demo=self.mode == "demo"),
                        })
                outcome_doc = next((d for d in application["documents"] if d["kind"] == "outcome_history"), None)
                if outcome_doc:
                    path = self._safe_document_path(outcome_doc["path"])
                    application["outcome"] = _read_outcome(path) if path else None
                if application["vacancy_id"]:
                    for vacancy in vacancies:
                        if vacancy["vacancy_id"] == application["vacancy_id"]:
                            vacancy.setdefault("application_ids", []).append(application["application_id"])
                            break

            for vacancy in vacancies:
                if vacancy["deadline"]:
                    continue
                linked = [app for app in application_rows if app["vacancy_id"] == vacancy["vacancy_id"] and app["deadline"]]
                deadlines = {app["deadline"] for app in linked}
                if len(deadlines) == 1:
                    vacancy["deadline"] = next(iter(deadlines))
                    vacancy["deadline_source"] = "application tracker"

            # Descriptions saved in a unique application archive are attached to
            # the associated vacancy, but never guessed across duplicate titles.
            for vacancy in vacancies:
                app_ids = vacancy.get("application_ids", [])
                if len(app_ids) == 1:
                    app = next((a for a in application_rows if a["application_id"] == app_ids[0]), None)
                    if app:
                        vacancy["description_document_ids"] = [
                            d["id"] for d in docs
                            if d["kind"] == "job_description" and app["application_id"] in d["application_ids"]
                        ]
                vacancy.setdefault("application_ids", [])
                vacancy.setdefault("description_document_ids", [])

            for app in application_rows:
                app.pop("_row", None)
                app.pop("_folder", None)
            self._snapshot = {
                "mode": self.mode,
                "workspace_environment": self.workspace_environment,
                "workspace_key": self.workspace_key,
                "bridge_instance_id": self.instance_id,
                "connected": True,
                "generated_at": datetime.now(ZoneInfo("Europe/London")).isoformat(timespec="seconds"),
                "jobs": vacancies,
                "applications": application_rows,
                "documents": docs,
                "warnings": warnings,
            }
            return self._snapshot

    def _safe_document_path(self, relative: str) -> Path | None:
        path = _safe_path(self.root, relative, DOCUMENT_DIRS)
        if path is None and self.mode == "demo" and isinstance(relative, str) and relative.casefold().endswith(".pdf"):
            path = _safe_path(self.root, relative + DEMO_PDF_FIXTURE_SUFFIX, DOCUMENT_DIRS)
        return path

    def _collect_documents(self, applications: list[dict[str, Any]], folder_to_apps: dict[str, list[str]]) -> list[dict[str, Any]]:
        references: dict[str, set[str]] = {}
        explicit: dict[str, set[str]] = {}
        for app in applications:
            app_id = app["application_id"]
            for field in ("cv_file", "cover_letter_file"):
                reference = app["_row"].get(field, "")
                if not reference:
                    continue
                path = self._safe_document_path(reference)
                if path and path.suffix.lower() in DOCUMENT_EXTENSIONS and path.stat().st_size <= MAX_DOCUMENT_BYTES:
                    references.setdefault(reference, set()).add(app_id)
                    explicit.setdefault(reference, set()).add(app_id)

        # Unfinished drafts have no tracker row yet. Their saved verification
        # manifests identify documents without guessing an application match.
        reports = sorted((self.root / "workflow_runs/appserver_runs").glob("*/draft_verification.json"))[-200:]
        for report in reports:
            report_relative = report.relative_to(self.root).as_posix()
            safe_report = _safe_path(self.root, report_relative, ("workflow_runs/appserver_runs",))
            if not safe_report or safe_report.stat().st_size > 1_000_000:
                continue
            try:
                manifest = json.loads(safe_report.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            artifacts = manifest.get("artifacts", []) if isinstance(manifest, dict) else []
            if not isinstance(artifacts, list):
                continue
            for artifact in artifacts[:30]:
                relative = artifact_relative_path(self.root, artifact)
                if relative is None:
                    continue
                path = _safe_path(self.root, relative, ("cv", "cover_letters"))
                if path and path.suffix.lower() in DOCUMENT_EXTENSIONS and path.stat().st_size <= MAX_DOCUMENT_BYTES:
                    references.setdefault(relative, set())

        allowed_files = _iter_allowed_files(
            self.root,
            DOCUMENT_DIRS,
            DOCUMENT_EXTENSIONS,
            include_demo_pdf_fixtures=self.mode == "demo",
        )
        for relative in allowed_files:
            safe = self._safe_document_path(relative)
            if not safe or safe.stat().st_size > MAX_DOCUMENT_BYTES:
                continue
            parts = PurePosixPath(relative).parts
            if len(parts) < 3 or parts[0] != "documents" or parts[1] != "applications":
                continue
            # Keep legacy and otherwise unassigned archive files visible in the
            # document browser without attaching them to a guessed application.
            references.setdefault(relative, set())
            folder = parts[2]
            app_ids = folder_to_apps.get(folder, [])
            if len(app_ids) == 1:
                references[relative].update(app_ids)

        result = []
        for relative, app_ids in sorted(references.items()):
            path = self._safe_document_path(relative)
            if not path:
                continue
            kind = _classify(relative)
            document_id = _document_id(relative)
            record = {
                "id": document_id,
                "title": _doc_title(relative, kind),
                "kind": kind,
                "path": relative,
                "extension": ".pdf" if self.mode == "demo" and relative.casefold().endswith(".pdf") and path.name.casefold().endswith(".pdf.fixture") else path.suffix.lower(),
                "size": path.stat().st_size,
                "application_ids": sorted(app_ids),
                "explicit_tracker_reference": relative in explicit,
            }
            if document_id in self._documents:
                existing_ids = set(self._documents[document_id]["application_ids"]) | app_ids
                self._documents[document_id]["application_ids"] = sorted(existing_ids)
                self._documents[document_id]["explicit_tracker_reference"] = record["explicit_tracker_reference"] or self._documents[document_id]["explicit_tracker_reference"]
                existing_record = next(item for item in result if item["id"] == document_id)
                existing_record["application_ids"] = sorted(existing_ids)
                existing_record["explicit_tracker_reference"] = self._documents[document_id]["explicit_tracker_reference"]
            else:
                self._documents[document_id] = {**record, "_absolute_path": path}
                result.append(record)
            # A referenced LaTeX file's same-basename compiled PDF is a known
            # companion when it exists, never a guessed cross-document match.
            if path.suffix.lower() == ".tex":
                sibling = path.with_suffix(".pdf")
                sibling_relative = sibling.relative_to(self.root).as_posix()
                sibling_safe = self._safe_document_path(sibling_relative)
                if sibling_safe and sibling_safe.stat().st_size <= MAX_DOCUMENT_BYTES:
                    sibling_id = _document_id(sibling_relative)
                    sibling_kind = _classify(sibling_relative)
                    sibling_record = {
                        "id": sibling_id,
                        "title": _doc_title(sibling_relative, sibling_kind),
                        "kind": sibling_kind,
                        "path": sibling_relative,
                        "extension": ".pdf",
                        "size": sibling_safe.stat().st_size,
                        "application_ids": sorted(app_ids),
                        "explicit_tracker_reference": False,
                    }
                    if sibling_id in self._documents:
                        existing_ids = set(self._documents[sibling_id]["application_ids"]) | app_ids
                        self._documents[sibling_id]["application_ids"] = sorted(existing_ids)
                        existing_record = next(item for item in result if item["id"] == sibling_id)
                        existing_record["application_ids"] = sorted(existing_ids)
                    else:
                        self._documents[sibling_id] = {**sibling_record, "_absolute_path": sibling_safe}
                        result.append(sibling_record)
        return result

    def document_bytes(self, document_id: str) -> tuple[dict[str, Any], bytes] | None:
        self.snapshot()
        record = self._documents.get(document_id)
        if not record:
            return None
        path = self._safe_document_path(record["path"])
        if not path:
            return None
        try:
            size = path.stat().st_size
            if size > MAX_DOCUMENT_BYTES:
                return None
            return record, path.read_bytes()
        except OSError:
            return None


def resolve_root(mode: str, live_root: str | None) -> Path:
    if mode == "demo":
        if DEMO_ROOT.is_symlink():
            raise ValueError("The demo data root cannot be a symbolic link.")
        root = DEMO_ROOT.resolve()
        try:
            root.relative_to(PROJECT_ROOT.resolve())
        except ValueError as exc:
            raise ValueError("The demo data root must remain inside the project directory.") from exc
        return root
    if mode != "live" or not live_root:
        raise ValueError("Live mode requires --live-root.")
    root = Path(live_root).expanduser().resolve(strict=True)
    demo = DEMO_ROOT.resolve()
    if root == demo or demo in root.parents:
        raise ValueError("The configured live workspace cannot be inside the demo data directory.")
    if not root.is_dir():
        raise ValueError("The configured live workspace is not a directory.")
    return root


def _loopback_host(value: str) -> bool:
    host = (value or "").split(":", 1)[0].strip("[]").casefold()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def make_handler(store: DataStore, web_root: Path, *, controller=None, action_token: str | None = None):
    web_root = web_root.resolve()
    try:
        web_root.relative_to(PROJECT_ROOT.resolve())
    except ValueError as exc:
        raise ValueError("The frontend build root must remain inside the project directory.") from exc

    class Handler(BaseHTTPRequestHandler):
        server_version = "AIJobSearchLocal/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            # Requests contain only route IDs and never document contents.
            sys.stderr.write("local-bridge: " + (format % args) + "\n")

        def _headers(self, content_type: str, length: int, *, pdf_document: bool = False) -> None:
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            policy = "frame-ancestors 'self'" if pdf_document else "default-src 'self'; object-src 'self'; frame-ancestors 'self'; base-uri 'self'; form-action 'self'"
            self.send_header("Content-Security-Policy", policy)
            self.send_header("Cache-Control", "no-store")

        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self._headers(content_type, len(body))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, value: Any) -> None:
            body = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self._send(status, body, "application/json; charset=utf-8")

        def _origin_allowed(self, *, required=False) -> bool:
            origin = self.headers.get("Origin")
            if not origin:
                return not required
            return origin in getattr(self.server, "allowed_origins", set())

        def _instance_authorized(self) -> bool:
            expected = getattr(self.server, "instance_id", store.instance_id)
            provided = self.headers.get("X-Bridge-Instance", "")
            if not provided:
                query = parse_qs(urlsplit(self.path).query)
                provided = (query.get("instance", [""]) or [""])[0]
            if not expected or not provided or not hmac.compare_digest(provided, expected):
                self._json(409, {"error": "The local workspace changed. Refresh the page before continuing."})
                return False
            return True

        def _action_authorized(self) -> bool:
            if store.mode != "live" or controller is None:
                self._json(403, {"error": "Workflows are disabled in demo mode or when the app-server controller is unavailable."})
                return False
            if not self._instance_authorized():
                return False
            if not _loopback_host(self.headers.get("Host", "")) or not self._origin_allowed(required=True):
                self._json(403, {"error": "A same-origin loopback request is required."})
                return False
            provided = self.headers.get("X-Action-Token", "")
            if not provided or not hmac.compare_digest(provided, action_token or ""):
                self._json(403, {"error": "The workflow action token is missing or stale. Refresh the page and retry."})
                return False
            return True

        def _mode_authorized(self) -> bool:
            if not self._instance_authorized():
                return False
            if not _loopback_host(self.headers.get("Host", "")) or not self._origin_allowed(required=True):
                self._json(403, {"error": "A same-origin loopback request is required."})
                return False
            provided = self.headers.get("X-Mode-Token", "")
            if not provided or not hmac.compare_digest(provided, getattr(self.server, "mode_token", "")):
                self._json(403, {"error": "The local mode-switch token is missing or stale. Refresh the page and retry."})
                return False
            return True

        def _vacancy_write_authorized(self) -> bool:
            if store.mode != "live":
                self._json(403, {"error": "Saved vacancies can only be changed in Live mode."})
                return False
            if not self._instance_authorized():
                return False
            if not _loopback_host(self.headers.get("Host", "")) or not self._origin_allowed(required=True):
                self._json(403, {"error": "A same-origin loopback request is required."})
                return False
            provided = self.headers.get("X-Data-Token", "")
            expected = getattr(self.server, "data_write_token", "")
            if not provided or not expected or not hmac.compare_digest(provided, expected):
                self._json(403, {"error": "The saved-vacancy action token is missing or stale. Refresh the page and retry."})
                return False
            return True

        def _switch_mode(self):
            if not self._mode_authorized():
                return
            if getattr(self.server, "runtime_config_path", None) is None or getattr(self.server, "runtime_config", None) is None:
                self._json(409, {"error": "mode_switch_unavailable", "message": "Start the managed local frontend to switch modes. This service has no trusted local workspace configuration."})
                return
            try:
                payload = self._body(4096)
                if set(payload) != {"mode"} or payload.get("mode") not in {"demo", "live"}:
                    raise ValueError("Choose Demo or Live.")
                target = payload["mode"]
                if target == store.mode:
                    self._json(200, {"mode": store.mode, "changed": False})
                    return
                config = dict(self.server.runtime_config)
                if config.get("mode") != store.mode:
                    raise LookupError("The service configuration changed. Refresh the page before switching modes.")
                if target == "live":
                    if not config.get("live_root"):
                        return self._workflow_json(409, {
                            "error": "setup_required",
                            "message": "Live mode needs a locally configured private workspace. Follow the local setup instructions, then restart the frontend.",
                            "setup_state": "workspace_missing",
                        })
                if controller is not None:
                    terminal = {"completed", "partial", "failed", "interrupted", "cancelled", "needs_attention"}
                    active = [run for run in controller.list_runs() if run.get("status") not in terminal]
                    if active:
                        return self._workflow_json(409, {
                            "error": "workflow_active",
                            "message": "Finish or cancel queued, running, or approval-waiting workflows before switching modes.",
                            "active_runs": [{"id": run.get("id"), "status": run.get("status")} for run in active],
                        })
                config["mode"] = target
                save_runtime_config(self.server.runtime_config_path, config)
                self.server.runtime_config = config
                self.server.restart_requested = True
                self._workflow_json(202, {"mode": target, "restarting": True})
                threading.Timer(0.25, self.server.shutdown).start()
            except KeyError:
                self._workflow_json(404, {"error": "Workflow not found."})
            except LookupError as exc:
                self._workflow_json(409, {"error": str(exc)})
            except ValueError as exc:
                self._workflow_json(400, {"error": str(exc)})
            except OSError:
                self._workflow_json(500, {"error": "Could not save the local mode selection."})

        def _body(self, maximum=1_100_000) -> dict[str, Any]:
            length_text = self.headers.get("Content-Length")
            try:
                length = int(length_text or "-1")
            except ValueError as exc:
                raise ValueError("Content-Length is invalid") from exc
            if length < 0 or length > maximum:
                raise ValueError("request body is missing or too large")
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("request body must be valid JSON") from exc
            if not isinstance(payload, dict):
                raise ValueError("request body must be a JSON object")
            return payload

        def _workflow_json(self, status: int, value: Any) -> None:
            body = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self._headers("application/json; charset=utf-8", len(body))
            self.end_headers()
            self.wfile.write(body)

        def _workflow_get(self, parts, query):
            if controller is None or store.mode != "live":
                return self._workflow_json(403, {"error": "Workflows are disabled in demo mode."})
            if parts == ["api", "workflows", "runs"]:
                return self._workflow_json(200, {"runs": controller.list_runs()})
            match = re.fullmatch(r"api/workflows/runs/([0-9a-fA-F-]{36})(?:/(assessment|verification|events))?", "/".join(parts))
            if not match:
                return self._workflow_json(404, {"error": "Unknown workflow route."})
            run_id, suffix = match.groups()
            try:
                if suffix == "events":
                    return self._workflow_events(run_id, query)
                if suffix == "assessment":
                    run = controller.get_run(run_id)
                    assessment = controller.get_assessment(run_id)
                    return self._workflow_json(200, {"assessment": assessment, "assessment_version": run.get("assessment_version"), "proposal_version": run.get("outcome_proposal_version"), "vacancy_id": run.get("vacancy_id"), "application_id": run.get("application_id")})
                if suffix == "verification":
                    return self._workflow_json(200, {"verification": controller.get_verification(run_id)})
                return self._workflow_json(200, {"run": controller.get_run(run_id)})
            except KeyError:
                return self._workflow_json(404, {"error": "Workflow not found."})
            except LookupError as exc:
                return self._workflow_json(409, {"error": str(exc)})

        def _workflow_events(self, run_id, query):
            try:
                controller.get_run(run_id)
            except KeyError:
                return self._workflow_json(404, {"error": "Workflow not found."})
            match = re.search(r"(?:^|&)after=(\d+)(?:&|$)", query)
            after = int(match.group(1)) if match else 0
            if self.headers.get("Last-Event-ID", "").isdigit():
                after = max(after, int(self.headers["Last-Event-ID"]))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            try:
                while True:
                    events = controller.wait_for_events(run_id, after, timeout=15)
                    if events:
                        for event in events:
                            after = max(after, event["seq"])
                            payload = json.dumps(event, ensure_ascii=False)
                            self.wfile.write(f"id: {event['seq']}\nevent: workflow\ndata: {payload}\n\n".encode("utf-8"))
                        self.wfile.flush()
                    else:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                    if controller.get_run(run_id).get("status") in {"completed", "partial", "failed", "interrupted", "cancelled", "needs_attention"}:
                        return
            except (BrokenPipeError, ConnectionResetError, OSError):
                return

        def _application_input(self, application_id: Any, action: str) -> tuple[dict[str, Any] | None, tuple[int, dict[str, str]] | None]:
            if not isinstance(application_id, str):
                return None, (400, {"error": "application_id is required"})
            data = store.snapshot(refresh=True)
            app = next((item for item in data["applications"] if item["application_id"] == application_id), None)
            if app is None:
                return None, (409, {"error": "Selected application changed. Refresh the data and select it again."})
            if action == "interview_preparation" and app.get("application_status", "").casefold() not in {"applied", "interview", "offer"}:
                return None, (409, {"error": "Interview Preparation is available for applications with an active submitted process."})
            return {
                "application_id": app["application_id"], "company": app["company"], "role": app["role"],
                "current_status": app["application_status"], "tracker_row": app["tracker_row"],
                "archive_folder": app["archive_folder"], "vacancy_id": app.get("vacancy_id"),
            }, None

        def _workflow_post(self, parts):
            if not self._action_authorized():
                return
            try:
                payload = self._body()
                route = "/".join(parts)
                request_key = self.headers.get("Idempotency-Key")
                if route == "api/workflows/runs":
                    if set(payload) != {"action", "inputs"} or not isinstance(payload.get("action"), str) or not isinstance(payload.get("inputs"), dict):
                        raise ValueError("Only a named action and its structured inputs are accepted.")
                    action = payload["action"]
                    inputs = payload["inputs"]
                    if action == "prepare_application":
                        if set(inputs) != {"vacancy_id"} or not isinstance(inputs.get("vacancy_id"), str):
                            raise ValueError("Prepare Application requires one vacancy_id.")
                        data = store.snapshot(refresh=True)
                        job = next((item for item in data["jobs"] if item["vacancy_id"] == inputs["vacancy_id"]), None)
                        if job is None:
                            return self._workflow_json(409, {"error": "Selected vacancy changed. Refresh data and select it again."})
                        if job.get("vacancy_status", "").casefold() == "rejected":
                            return self._workflow_json(409, {"error": "Restore this vacancy from All saved jobs before preparing an application."})
                        posting = _posting_for_job(job, store)
                        if not posting:
                            return self._workflow_json(409, {"error": "This vacancy has no saved posting text, unique description document, or original posting URL."})
                        run, duplicate = controller.create_run(posting, request_key, vacancy_id=job["vacancy_id"])
                    elif action in {"find_jobs", "rank_jobs"}:
                        expected = {"focus", "location"} if action == "find_jobs" else {"focus", "limit"}
                        if set(inputs) != expected:
                            raise ValueError("Inputs do not match this workflow action.")
                        run, duplicate = controller.create_action_run(action, inputs, request_key)
                    elif action in {"interview_preparation", "record_outcome"}:
                        if "application_id" not in inputs or set(inputs) != ({"application_id", "stage"} if action == "interview_preparation" else {"application_id", "details"}):
                            raise ValueError("Inputs do not match this application workflow action.")
                        app, error = self._application_input(inputs.get("application_id"), action)
                        if error:
                            return self._workflow_json(error[0], error[1])
                        arguments = {"application": app, "details": {"stage": inputs.get("stage", "")}} if action == "interview_preparation" else {"application": app, "details": inputs["details"]}
                        run, duplicate = controller.create_action_run(action, arguments, request_key)
                    else:
                        raise ValueError("Action is not available through this interface.")
                    return self._workflow_json(200 if duplicate else 202, {"run": run, "duplicate": duplicate})

                match = re.fullmatch(r"api/workflows/runs/([0-9a-fA-F-]{36})/(business-approval|outcome-approval|repair-drafts|review-retry|continue-recording|retry-fit|cancel|approvals/([0-9a-fA-F-]{36})|user-input/([0-9a-fA-F-]{36}))", route)
                if not match:
                    return self._workflow_json(404, {"error": "Unknown workflow route."})
                run_id, action, approval_id, input_id = match.groups()
                if action == "retry-fit":
                    if payload:
                        raise ValueError("Fit retry takes an empty object.")
                    source_run = controller.get_run(run_id)
                    fallback_posting = None
                    if not source_run.get("posting_handoff_reusable"):
                        vacancy_id = source_run.get("vacancy_id")
                        if not isinstance(vacancy_id, str):
                            return self._workflow_json(409, {"error": "The saved vacancy is no longer available for retry."})
                        data = store.snapshot(refresh=True)
                        job = next((item for item in data["jobs"] if item["vacancy_id"] == vacancy_id), None)
                        if job is None:
                            return self._workflow_json(409, {"error": "Selected vacancy changed. Refresh data and select it again."})
                        if job.get("vacancy_status", "").casefold() == "rejected":
                            return self._workflow_json(409, {"error": "Restore this vacancy from All saved jobs before retrying its fit assessment."})
                        fallback_posting = _posting_for_job(job, store)
                    run, duplicate = controller.retry_fit(run_id, request_key, fallback_posting=fallback_posting)
                    return self._workflow_json(200 if duplicate else 202, {"run": run, "duplicate": duplicate})
                elif action == "continue-recording":
                    if payload:
                        raise ValueError("Continue recording takes an empty object.")
                    run = controller.continue_recording(run_id)
                elif action == "repair-drafts":
                    if payload:
                        raise ValueError("Draft repair takes an empty object.")
                    run = controller.repair_drafts(run_id)
                elif action == "review-retry":
                    if payload:
                        raise ValueError("Review retry takes an empty object.")
                    run = controller.retry_review(run_id)
                elif action == "business-approval":
                    if set(payload) - {"decision", "vacancy_id", "assessment_version"} or not isinstance(payload.get("decision"), str):
                        raise ValueError("Fit approval requires a decision and its vacancy/assessment versions.")
                    run = controller.business_decision(run_id, payload["decision"], vacancy_id=payload.get("vacancy_id"), assessment_version=payload.get("assessment_version"))
                elif action == "outcome-approval":
                    if set(payload) != {"decision", "application_id", "proposal_version"}:
                        raise ValueError("Outcome approval requires its decision, application, and proposal version.")
                    run = controller.outcome_decision(run_id, payload["application_id"], payload["proposal_version"], payload["decision"])
                elif action == "cancel":
                    if payload:
                        raise ValueError("Cancellation takes an empty object.")
                    run = controller.cancel(run_id)
                elif approval_id:
                    if set(payload) != {"decision"}:
                        raise ValueError("Codex tool approval requires one decision.")
                    run = controller.approve_native(run_id, approval_id, payload["decision"])
                elif input_id:
                    if set(payload) != {"answers"}:
                        raise ValueError("Codex user-input response requires answers.")
                    run = controller.answer_user_input(run_id, input_id, payload["answers"])
                return self._workflow_json(200, {"run": run})
            except KeyError:
                return self._workflow_json(404, {"error": "Workflow not found."})
            except LookupError as exc:
                return self._workflow_json(409, {"error": str(exc)})
            except PermissionError as exc:
                return self._workflow_json(403, {"error": str(exc)})
            except ValueError as exc:
                return self._workflow_json(400, {"error": str(exc)})

        def _vacancy_post(self, parts):
            if not self._vacancy_write_authorized():
                return
            if len(parts) != 4 or parts[:2] != ["api", "jobs"] or parts[3] != "disposition":
                return self._json(404, {"error": "Unknown saved-vacancy route."})
            if controller is not None:
                terminal = {"completed", "partial", "failed", "interrupted", "cancelled", "needs_attention"}
                active_job_runs = [
                    run for run in controller.list_runs()
                    if run.get("action") in {"find_jobs", "rank_jobs"} and run.get("status") not in terminal
                ]
                if active_job_runs:
                    return self._json(409, {"error": "Finish Find Jobs or Rank Jobs before rejecting or restoring a vacancy."})
            try:
                payload = self._body(1024)
                if set(payload) != {"disposition"}:
                    raise ValueError("Saved-vacancy action requires one disposition.")
                if controller is not None and payload["disposition"] == "reject":
                    target = next((job for job in store.snapshot(refresh=True)["jobs"] if job.get("vacancy_key") == parts[2]), None)
                    if target:
                        active_application_runs = [
                            run for run in controller.list_runs()
                            if run.get("action") == "prepare_application"
                            and run.get("vacancy_id") == target.get("vacancy_id")
                            and run.get("status") not in terminal
                        ]
                        if active_application_runs:
                            return self._json(409, {"error": "Finish or cancel this vacancy's Prepare Application workflow before rejecting it."})
                result = store.set_vacancy_disposition(parts[2], payload["disposition"])
                return self._json(200, result)
            except LookupError as exc:
                return self._json(409, {"error": str(exc)})
            except PermissionError as exc:
                return self._json(403, {"error": str(exc)})
            except ValueError as exc:
                return self._json(400, {"error": str(exc)})
            except OSError:
                return self._json(500, {"error": "Could not update the saved vacancy."})

        def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
            if not _loopback_host(self.headers.get("Host", "")):
                self._json(403, {"error": "Local requests only."})
                return
            parts = [unquote(part) for part in urlsplit(self.path).path.split("/") if part]
            if parts[:2] == ["api", "status"] and len(parts) == 2:
                if not self._origin_allowed():
                    self._json(403, {"error": "Origin is not allowed."})
                    return
                config = getattr(self.server, "runtime_config", None)
                data = store.snapshot()
                authoritative_mode = config.get("mode") if isinstance(config, dict) else store.mode
                authoritative_environment = (
                    "demo" if authoritative_mode == "demo" else
                    config.get("workspace_environment") if isinstance(config, dict) else store.workspace_environment
                )
                live_configured = bool(getattr(self.server, "live_workspace_configured", False))
                live_setup_complete = bool(getattr(self.server, "live_setup_complete", False))
                workspace_label = (
                    "Fictional sample data" if authoritative_mode == "demo" else
                    "Test workspace" if authoritative_environment == "test" else
                    "Configured private workspace"
                )
                configuration_matches_data = (
                    authoritative_mode == data["mode"]
                    and authoritative_environment == data["workspace_environment"]
                )
                if isinstance(config, dict) and authoritative_mode == "demo":
                    configuration_matches_data = configuration_matches_data and store.root == DEMO_ROOT.resolve()
                elif isinstance(config, dict) and authoritative_mode == "live":
                    configured_root = config.get("live_root")
                    try:
                        configuration_matches_data = configuration_matches_data and bool(configured_root) and Path(configured_root).expanduser().resolve() == store.root
                    except (OSError, RuntimeError):
                        configuration_matches_data = False
                status = {
                    "mode": authoritative_mode, "connected": True, "warning_count": len(data["warnings"]),
                    "workflows_enabled": authoritative_mode == "live" and store.mode == "live" and controller is not None,
                    "workspace_environment": authoritative_environment,
                    "workspace_label": workspace_label,
                    "workspace_key": data["workspace_key"],
                    "instance_id": getattr(self.server, "instance_id", store.instance_id),
                    "configuration_matches_data": configuration_matches_data,
                    "live_workspace_configured": live_configured,
                    "live_setup_complete": live_setup_complete,
                    "live_mode_available": live_configured and live_setup_complete,
                    "mode_switch_enabled": getattr(self.server, "runtime_config_path", None) is not None,
                    "mode_token": getattr(self.server, "mode_token", ""),
                    "action_token": action_token,
                    "data_write_token": getattr(self.server, "data_write_token", ""),
                }
                if getattr(self.server, "startup_warning", ""):
                    status["startup_warning"] = self.server.startup_warning
                self._json(200, status)
                return
            if parts and parts[0] == "api" and not self._instance_authorized():
                return
            if parts[:2] == ["api", "data"] and len(parts) == 2:
                refresh = urlsplit(self.path).query == "refresh=1"
                self._json(200, store.snapshot(refresh=refresh))
                return
            if parts[:2] == ["api", "documents"] and len(parts) == 4 and parts[3] == "content":
                result = store.document_bytes(parts[2])
                if not result:
                    self._json(404, {"error": "Document is unavailable."})
                    return
                metadata, content = result
                path = Path(metadata["path"])
                content_type = "application/pdf" if metadata["extension"] == ".pdf" else "text/plain; charset=utf-8"
                disposition = "inline" if metadata["extension"] in {".pdf", ".tex", ".md", ".txt"} else "attachment"
                filename = quote(path.name, safe="")
                self.send_response(200)
                self._headers(content_type, len(content), pdf_document=metadata["extension"] == ".pdf")
                self.send_header("Content-Disposition", f"{disposition}; filename*=UTF-8''{filename}")
                self.end_headers()
                self.wfile.write(content)
                return
            if parts[:2] == ["api", "workflows"]:
                self._workflow_get(parts, urlsplit(self.path).query)
                return
            if parts and parts[0] == "api":
                self._json(404, {"error": "Unknown read-only API route."})
                return
            relative = "index.html" if not parts else "/".join(parts)
            if relative.startswith(".") or ".." in PurePosixPath(relative).parts:
                self._json(404, {"error": "Not found."})
                return
            candidate = (web_root / relative).resolve()
            try:
                candidate.relative_to(web_root)
                if not candidate.is_file():
                    candidate = web_root / "index.html"
                    candidate.relative_to(web_root)
                content = candidate.read_bytes()
            except (OSError, ValueError):
                self._json(404, {"error": "Frontend build is not available. Run the Vite development server or build the frontend."})
                return
            content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
            if content_type.startswith("text/") or content_type in {"application/javascript", "application/json"}:
                content_type += "; charset=utf-8"
            self._send(200, content, content_type)

        def do_HEAD(self) -> None:  # noqa: N802
            self._json(405, {"error": "Method not allowed."})

        def do_POST(self) -> None:  # noqa: N802
            parts = [unquote(part) for part in urlsplit(self.path).path.split("/") if part]
            if parts[:1] == ["api"] and not self._instance_authorized():
                return
            if parts == ["api", "mode"]:
                self._switch_mode()
                return
            if parts[:2] == ["api", "jobs"]:
                self._vacancy_post(parts)
                return
            if parts[:2] == ["api", "workflows"]:
                self._workflow_post(parts)
                return
            self._json(405, {"error": "This service is read-only."})

        def do_OPTIONS(self) -> None:  # noqa: N802
            if not _loopback_host(self.headers.get("Host", "")) or not self._origin_allowed(required=True):
                self._json(403, {"error": "A same-origin loopback request is required."})
                return
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", self.headers.get("Origin", ""))
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Action-Token, X-Data-Token, X-Mode-Token, X-Bridge-Instance, Idempotency-Key")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_PUT = do_POST
        do_PATCH = do_POST
        do_DELETE = do_POST

    return Handler


def serve(
    mode: str | None,
    live_root: str | None,
    port: int,
    *,
    enable_workflows=False,
    runtime_config_path: Path | None = None,
) -> None:
    config = load_runtime_config(runtime_config_path) if runtime_config_path is not None else None
    if config is not None:
        port = config["port"]
        mode = config["mode"]
        live_root = config.get("live_root")
        enable_workflows = config["workflows_enabled"]
        workspace_environment = config["workspace_environment"]
    else:
        mode = mode or "demo"
        workspace_environment = "demo" if mode == "demo" else "private"
    if mode not in {"demo", "live"}:
        raise ValueError("Mode must be demo or live.")
    if enable_workflows and mode != "live":
        if config is None:
            raise ValueError("Workflow execution is disabled in demo mode.")
        # The saved Live workflow preference is retained for the next Live
        # session, but a Demo process never constructs a Codex controller.
        enable_workflows = False

    startup_warning = ""
    try:
        root = resolve_root(mode, live_root)
    except ValueError as exc:
        if config is None or mode != "live":
            raise
        # If a configured Live root disappeared, recover into the pinned demo
        # root while retaining the explicit local configuration for repair.
        config["mode"] = "demo"
        save_runtime_config(runtime_config_path, config)
        mode = "demo"
        workspace_environment = "demo"
        root = resolve_root("demo", None)
        startup_warning = f"Live workspace is unavailable ({exc}). Returned safely to Demo mode."

    if mode == "demo":
        # Never stat, resolve, or open the configured live workspace while the
        # active service is Demo. Only its trusted setup flag is read.
        workspace_environment = "demo"
        setup_complete = bool(config and config.get("setup_complete"))
        live_workspace_configured = bool(config and config.get("live_root"))
        live_setup_complete = setup_complete
    else:
        actual_setup_complete, missing_setup = setup_completion(root)
        setup_complete = actual_setup_complete and (config is None or bool(config.get("setup_complete", True)))
        live_workspace_configured = True
        live_setup_complete = setup_complete
        if not setup_complete:
            needed = ", ".join(missing_setup) if missing_setup else "the local setup confirmation"
            startup_warning = f"Live workflows are disabled until setup is complete: {needed}."

    if workspace_environment == "test" and mode == "live":
        try:
            root.relative_to(PROJECT_ROOT.resolve())
        except ValueError:
            pass
        else:
            raise ValueError("A Test workspace must be separate from the project/private workspace.")

    instance_id = secrets.token_urlsafe(18)
    store = DataStore(root, mode, instance_id=instance_id, workspace_environment=workspace_environment)
    web_root = PROJECT_ROOT / "web" / "dist"
    controller = None
    if enable_workflows and mode == "live" and setup_complete:
        from tools.appserver_workflow import WorkflowController
        controller = WorkflowController(project_root=root)
    token = secrets.token_urlsafe(32) if controller is not None else None
    mode_token = secrets.token_urlsafe(32)
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(store, web_root, controller=controller, action_token=token))
    server.daemon_threads = True
    server.allowed_origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}", "http://127.0.0.1:5173", "http://localhost:5173"}
    server.instance_id = instance_id
    server.mode_token = mode_token
    server.data_write_token = secrets.token_urlsafe(32) if mode == "live" else ""
    server.runtime_config_path = validate_runtime_path(runtime_config_path) if runtime_config_path is not None else None
    server.runtime_config = config
    server.restart_requested = False
    server.startup_warning = startup_warning
    server.live_workspace_configured = live_workspace_configured
    server.live_setup_complete = live_setup_complete
    server.setup_complete = setup_complete
    print(f"AI Job Search {mode} mode at http://127.0.0.1:{port} (workflows {'enabled' if controller is not None else 'disabled'})", flush=True)
    previous_sigterm = None
    if threading.current_thread() is threading.main_thread():
        previous_sigterm = signal.getsignal(signal.SIGTERM)
        signal.signal(signal.SIGTERM, _handle_service_sigterm)
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if controller is not None:
            controller.shutdown()
        if previous_sigterm is not None:
            signal.signal(signal.SIGTERM, previous_sigterm)
        if server.restart_requested and server.runtime_config_path is not None:
            executable = sys.executable
            os.execv(executable, [executable, "-m", "tools.local_bridge", "--runtime-config", str(server.runtime_config_path)])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("demo", "live"), default=None)
    parser.add_argument("--live-root", help="private workspace root required for live mode")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--enable-workflows", action="store_true", help="enable the whitelisted Codex skill actions in live mode")
    parser.add_argument("--runtime-config", type=Path, help="trusted local per-port frontend configuration")
    args = parser.parse_args(argv)
    try:
        serve(args.mode, args.live_root, args.port, enable_workflows=args.enable_workflows, runtime_config_path=args.runtime_config)
    except (ValueError, OSError) as exc:
        print(f"local bridge: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
