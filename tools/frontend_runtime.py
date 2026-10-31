"""Trusted local runtime configuration for the AI Job Search frontend."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_ROOT = PROJECT_ROOT / "workflow_runs" / "frontend"
RUNTIME_VERSION = 1


def service_paths(port: int) -> tuple[Path, Path, Path]:
    """Return private per-port config, pid, and log paths."""
    if not 1 <= int(port) <= 65535:
        raise ValueError("port must be between 1 and 65535")
    stem = f"service-{int(port)}"
    return (
        RUNTIME_ROOT / f"{stem}.json",
        RUNTIME_ROOT / f"{stem}.pid",
        RUNTIME_ROOT / f"{stem}.log",
    )


def validate_runtime_path(path: Path) -> Path:
    """Keep switchable runtime state inside the gitignored local runtime dir."""
    resolved = path.expanduser().resolve()
    try:
        resolved.relative_to(RUNTIME_ROOT.resolve())
    except ValueError as exc:
        raise ValueError("runtime configuration must be inside workflow_runs/frontend") from exc
    return resolved


def load_runtime_config(path: Path) -> dict[str, Any]:
    config_path = validate_runtime_path(path)
    try:
        value = json.loads(config_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("local frontend runtime configuration is unreadable") from exc
    if not isinstance(value, dict) or value.get("version") != RUNTIME_VERSION:
        raise ValueError("unsupported local frontend runtime configuration")
    if value.get("mode") not in {"demo", "live"}:
        raise ValueError("runtime mode must be demo or live")
    if not isinstance(value.get("port"), int) or not 1 <= value["port"] <= 65535:
        raise ValueError("runtime port is invalid")
    if value.get("workspace_environment") not in {"private", "test"}:
        raise ValueError("workspace environment must be private or test")
    if value.get("live_root") is not None and not isinstance(value.get("live_root"), str):
        raise ValueError("configured live workspace is invalid")
    if not isinstance(value.get("setup_complete"), bool) or not isinstance(value.get("workflows_enabled"), bool):
        raise ValueError("runtime readiness settings are invalid")
    return value


def save_runtime_config(path: Path, config: dict[str, Any]) -> None:
    config_path = validate_runtime_path(path)
    config_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        config_path.parent.chmod(0o700)
    except OSError:
        pass
    payload = json.dumps(config, ensure_ascii=False, separators=(",", ":")) + "\n"
    fd, temporary_name = tempfile.mkstemp(prefix=".frontend-config-", dir=config_path.parent)
    temporary = Path(temporary_name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, config_path)
        try:
            config_path.chmod(0o600)
        except OSError:
            pass
    finally:
        temporary.unlink(missing_ok=True)


def setup_completion(root: Path) -> tuple[bool, list[str]]:
    """Conservatively verify required canonical setup files exist and are non-empty.

    This is called only while configuring or running Live mode. A Demo bridge
    uses the trusted boolean stored by its local launcher and never opens the
    configured live workspace. Candidate profile files are checked only for
    the generic unfilled-name sentinel; their contents are never logged or
    sent elsewhere.
    """
    root = root.resolve(strict=True)
    requirements = (
        ("CLAUDE.md", "candidate profile"),
        (".claude/skills/job-application-assistant/01-candidate-profile.md", "candidate profile details"),
        ("cv/main_example.tex", "master CV"),
        (".agents/codex-runtime.md", "Codex runtime setup"),
        (".agents/skills/job-application-assistant/SKILL.md", "job application skill"),
        (".agents/skills/apply/SKILL.md", "application workflow skill"),
    )
    missing: list[str] = []
    for relative, label in requirements:
        path = root / relative
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
                missing.append(label)
        except OSError:
            missing.append(label)

    for relative in (
        "CLAUDE.md",
        ".claude/skills/job-application-assistant/01-candidate-profile.md",
    ):
        path = root / relative
        try:
            if "[YOUR_NAME]" in path.read_text(encoding="utf-8"):
                missing.append("completed candidate profile")
                break
        except (OSError, UnicodeError):
            missing.append("completed candidate profile")
            break

    return not missing, sorted(set(missing))
