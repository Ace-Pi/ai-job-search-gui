#!/usr/bin/env python3
"""Bound expensive workflow stages and keep their diagnostics out of agent output.

No shell is used: pass subprocess arguments after ``--``. Stage files and full
logs live in --run-dir, which should be private and excluded from version control.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_SECONDS = {
    "scrape-search": 600,
    "scrape-fetch": 600,
    "apply-fetch": 180,
    "apply-evaluate": 300,
    "apply-draft-cv": 600,
    "apply-draft-letter": 600,
    "apply-review": 600,
    "apply-pdf-cv": 300,
    "apply-pdf-letter": 300,
}
DEFAULT_ATTEMPT_SECONDS = 90
DEFAULT_MAX_REPAIRS = 3
EXCERPT_CHARS = 1200
ERROR_LINE = re.compile(r"^!|error|fatal|undefined control sequence|emergency stop|failed", re.I)


def state_path(run_dir: Path, stage: str) -> Path:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", stage):
        raise ValueError("stage must contain only lowercase letters, digits and hyphens")
    return run_dir / f"{stage}.json"


def write_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp, path)


def read_state(path: Path, budget: int) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"stage": path.stem, "started_at": time.time(), "budget_seconds": budget,
            "attempts": [], "status": "running", "output_bytes": 0, "retry_count": 0}


def remaining(state: dict) -> float:
    return state["budget_seconds"] - (time.time() - state["started_at"])


def summary(state: dict, *, note: str = "") -> str:
    elapsed = max(0, time.time() - state["started_at"])
    parts = [f"stage={state['stage']}", f"status={state['status']}",
             f"elapsed_s={elapsed:.1f}", f"retries={state['retry_count']}",
             f"output_bytes={state['output_bytes']}"]
    if note:
        parts.append(note)
    return " ".join(parts)


def short_excerpt(log: Path) -> str:
    if not log.exists():
        return ""
    with log.open("rb") as stream:
        stream.seek(max(0, log.stat().st_size - 16000))
        tail = stream.read().decode("utf-8", errors="replace")
    lines = tail.splitlines()
    relevant = [line.strip() for line in lines if ERROR_LINE.search(line)]
    chosen = relevant[-5:] if relevant else lines[-5:]
    return " | ".join(chosen)[-EXCERPT_CHARS:]


def run(args, path: Path, state: dict) -> int:
    command = args.command
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        raise ValueError("run requires a command after --")
    if args.max_repairs < 0 or args.attempt_seconds <= 0:
        raise ValueError("repair count and attempt timeout must be valid")
    if len(state["attempts"]) >= args.max_repairs + 1:
        state["status"] = "repair_limit"
        write_state(path, state)
        print(summary(state, note=f"state={path} limit={args.max_repairs} repairs; files preserved"))
        return 3
    left = remaining(state)
    if left <= 0:
        state["status"] = "budget_exhausted"
        write_state(path, state)
        print(summary(state, note=f"state={path} files preserved"))
        return 3

    attempt = len(state["attempts"]) + 1
    log = path.parent / f"{args.stage}-{attempt}.log"
    base = Path.cwd()
    preserved = (base / args.preserve).resolve() if args.preserve else None
    backup = path.parent / f"{args.stage}-{attempt}.previous"
    if preserved and preserved.exists():
        shutil.copy2(preserved, backup)
    started = time.time()
    expected = (base / args.expect).resolve() if args.expect else None
    previous_mtime = expected.stat().st_mtime_ns if expected and expected.exists() else None
    status = "failure"
    exit_code = 1
    with log.open("wb") as stream:
        try:
            result = subprocess.run(command, cwd=args.cwd, stdout=stream, stderr=subprocess.STDOUT,
                                    timeout=min(args.attempt_seconds, left), check=False)
            exit_code = result.returncode
            status = "success" if exit_code == 0 else "failure"
        except subprocess.TimeoutExpired:
            status = "timeout"
            exit_code = 124
        except OSError as exc:
            stream.write(f"runner error: {exc}\n".encode("utf-8", errors="replace"))
            status = "failure"
            exit_code = 1
    if status == "success" and expected and (not expected.exists() or
       (previous_mtime is not None and expected.stat().st_mtime_ns <= previous_mtime)):
        status = "failure"
        exit_code = 1
        with log.open("ab") as stream:
            stream.write(f"\nexpected fresh output missing: {expected}\n".encode())
    if status != "success" and backup.exists() and preserved:
        shutil.copy2(backup, preserved)
    backup.unlink(missing_ok=True)

    size = log.stat().st_size
    state["attempts"].append({"number": attempt, "status": status, "exit_code": exit_code,
                              "elapsed_seconds": round(time.time() - started, 3),
                              "output_bytes": size, "log": str(log)})
    state["retry_count"] = attempt - 1
    state["output_bytes"] += size
    state["status"] = status
    if remaining(state) <= 0 and status != "success":
        state["status"] = "budget_exhausted"
    write_state(path, state)
    detail = f"state={path} log={log}"
    excerpt = short_excerpt(log) if status != "success" else ""
    if excerpt:
        detail += f" excerpt={excerpt}"
    print(summary(state, note=detail))
    return 0 if status == "success" else exit_code


def main(argv=None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    split = raw.index("--") if "--" in raw else len(raw)
    command = raw[split + 1:] if split < len(raw) else []
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("start", "check", "finish", "run"))
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--stage", required=True)
    parser.add_argument("--budget-seconds", type=int)
    parser.add_argument("--attempt-seconds", type=int, default=DEFAULT_ATTEMPT_SECONDS)
    parser.add_argument("--max-repairs", type=int, default=DEFAULT_MAX_REPAIRS)
    parser.add_argument("--cwd", type=Path)
    parser.add_argument("--expect", type=Path)
    parser.add_argument("--preserve", type=Path)
    parser.add_argument("--status", choices=("success", "failure"))
    parser.add_argument("--output-bytes", type=int, default=0)
    parser.add_argument("--retries", type=int, default=0)
    args = parser.parse_args(raw[:split])
    args.command = command
    try:
        budget = args.budget_seconds or DEFAULT_SECONDS.get(args.stage, 300)
        if budget <= 0 or args.output_bytes < 0 or args.retries < 0:
            raise ValueError("budgets and counters must be non-negative; budget must be positive")
        path = state_path(args.run_dir, args.stage)
        state = read_state(path, budget)
        if args.action == "run":
            path.parent.mkdir(parents=True, exist_ok=True)
            return run(args, path, state)
        if args.action == "start":
            write_state(path, state)
            print(summary(state, note=f"state={path}"))
            return 0
        if not path.exists():
            raise ValueError("stage has not been started")
        if args.action == "finish":
            if not args.status:
                raise ValueError("finish requires --status")
            state["status"] = "budget_exhausted" if remaining(state) <= 0 else args.status
            state["output_bytes"] += args.output_bytes
            state["retry_count"] += args.retries
        elif remaining(state) <= 0 and state["status"] != "success":
            state["status"] = "budget_exhausted"
        write_state(path, state)
        note = f"state={path}"
        if state["status"] == "budget_exhausted":
            note += " files preserved"
        print(summary(state, note=note))
        if state["status"] in ("budget_exhausted", "repair_limit"):
            return 3
        return 1 if args.action == "check" and state["status"] == "failure" else 0
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"workflow_budget: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
