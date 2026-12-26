#!/usr/bin/env python3
"""Start, stop, or configure the local AI Job Search frontend."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

try:
    from tools.frontend_runtime import (
        PROJECT_ROOT,
        load_runtime_config,
        save_runtime_config,
        service_paths,
        setup_completion,
    )
except ModuleNotFoundError:  # Supports the documented `python tools/...py` invocation.
    from frontend_runtime import (
        PROJECT_ROOT,
        load_runtime_config,
        save_runtime_config,
        service_paths,
        setup_completion,
    )


ROOT = PROJECT_ROOT
DEFAULT_PORT = 8765
LEGACY_PID_FILE = ROOT / "workflow_runs/frontend-service.pid"


def _url(port: int) -> str:
    return f"http://127.0.0.1:{port}/"


def _status(port: int):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=1.5) as response:
            return json.loads(response.read().decode("utf-8"))
    except (OSError, urllib.error.URLError, ValueError):
        return None


def _workspace_key(root: Path) -> str:
    return hashlib.sha256(str(root.resolve()).encode("utf-8")).hexdigest()


def _read_pid(path: Path) -> int | None:
    try:
        return int(path.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return None


def _stop(port: int) -> int:
    _config_path, pid_path, _log_path = service_paths(port)
    pid = _read_pid(pid_path)
    source_pid_path = pid_path
    if pid is None and LEGACY_PID_FILE.exists():
        pid = _read_pid(LEGACY_PID_FILE)
        source_pid_path = LEGACY_PID_FILE
    if pid is None:
        print(f"No managed frontend process is recorded for port {port}.")
        return 0

    proc_cmd = Path(f"/proc/{pid}/cmdline")
    try:
        command = proc_cmd.read_bytes().replace(b"\0", b" ").decode("utf-8", errors="replace")
    except FileNotFoundError:
        source_pid_path.unlink(missing_ok=True)
        print("The recorded service process is no longer running.")
        return 0
    except PermissionError:
        print("The recorded PID could not be verified; its PID file was left untouched. Retry with the required local process permission.", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"The recorded PID could not be verified ({type(exc).__name__}); its PID file was left untouched.", file=sys.stderr)
        return 2
    if "tools.local_bridge" not in command:
        print("The recorded PID does not belong to the local bridge; it was left untouched.", file=sys.stderr)
        return 2
    if f"--port {port}" not in command and f"service-{port}.json" not in command:
        print(f"The recorded PID is not bound to port {port}; it was left untouched.", file=sys.stderr)
        return 2
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        source_pid_path.unlink(missing_ok=True)
        print("The recorded service process is no longer running.")
        return 0
    source_pid_path.unlink(missing_ok=True)
    print(f"Local frontend service on port {port} stopped. Any active Codex turn is recorded as interrupted and is not replayed.")
    return 0


def _resolve_workspace(path: Path | None) -> Path | None:
    if path is None:
        return None
    root = path.expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("the configured workspace is not a directory")
    demo_root = (ROOT / "demo-fixtures").resolve()
    if root == demo_root or demo_root in root.parents:
        raise ValueError("the live workspace cannot be inside demo-fixtures")
    return root


def _new_config(port: int) -> dict:
    return {
        "version": 1,
        "port": port,
        "mode": "demo",
        "live_root": None,
        "workspace_environment": "private",
        "setup_complete": False,
        "workflows_enabled": False,
    }


def _build_config(args, config_path: Path) -> dict:
    try:
        saved = load_runtime_config(config_path)
    except FileNotFoundError:
        saved = None
    except ValueError as exc:
        raise ValueError(f"{exc}; move the corrupt local config aside before starting") from exc
    config = dict(saved or _new_config(args.port))
    config["port"] = args.port
    if args.mode is not None:
        config["mode"] = args.mode
    if args.workspace is not None:
        config["live_root"] = str(_resolve_workspace(args.workspace))
        if args.setup_complete is None:
            config["setup_complete"] = False
    if args.workspace_environment is not None:
        if config.get("live_root") is None:
            raise ValueError("--workspace-environment requires a configured --workspace")
        config["workspace_environment"] = args.workspace_environment
    if args.setup_complete is not None:
        if config.get("live_root") is None:
            raise ValueError("--setup-complete requires a configured --workspace")
        config["setup_complete"] = args.setup_complete
    elif config.get("mode") == "live" and config.get("live_root"):
        # Live startup may verify canonical setup files. Demo startup never
        # inspects the configured live root.
        complete, _missing = setup_completion(Path(config["live_root"]))
        config["setup_complete"] = complete

    if args.enable_workflows is not None:
        config["workflows_enabled"] = args.enable_workflows
    if config["mode"] == "live" and not config.get("live_root"):
        raise ValueError("Live mode requires --workspace or a previously configured workspace")
    if config.get("workspace_environment") == "test" and config.get("live_root"):
        root = Path(config["live_root"]).resolve()
        try:
            root.relative_to(ROOT.resolve())
        except ValueError:
            pass
        else:
            raise ValueError("a Test workspace must be separate from the project/private workspace")
    return config


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("demo", "live"), default=None, help="initial mode; a fresh install defaults to Demo, saved mode is restored on restart")
    parser.add_argument("--workspace", type=Path, help="locally configured private or disposable fictional workspace root")
    parser.add_argument("--workspace-environment", choices=("private", "test"), help="trusted local label for the configured workspace; never inferred from its path or contents")
    parser.add_argument("--setup-complete", action="store_true", default=None, help="trusted local confirmation that setup has been completed (use when configuring Live while starting Demo)")
    parser.add_argument("--setup-incomplete", action="store_false", dest="setup_complete", default=None, help="mark the configured workspace as needing setup")
    parser.add_argument("--enable-workflows", action="store_true", default=None, help="enable the existing allowlisted Codex workflows after setup checks pass")
    parser.add_argument("--disable-workflows", action="store_false", dest="enable_workflows", default=None, help="keep the Live workspace read-only")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"loopback port (default: {DEFAULT_PORT})")
    parser.add_argument("--no-browser", action="store_true", help="start the service without opening a browser")
    parser.add_argument("--stop", action="store_true", help="stop the managed service on this port")
    args = parser.parse_args(argv)
    if args.stop:
        return _stop(args.port)
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")

    config_path, pid_path, log_path = service_paths(args.port)
    try:
        config = _build_config(args, config_path)
    except (FileNotFoundError, OSError, ValueError) as exc:
        parser.error(str(exc))
    url = _url(args.port)
    current = _status(args.port)
    if current:
        expected_root = (ROOT / "demo-fixtures").resolve() if config["mode"] == "demo" else Path(config["live_root"]).resolve(strict=True)
        expected_enabled = config["mode"] == "live" and config["workflows_enabled"] and config["setup_complete"]
        if (current.get("mode") != config["mode"] or current.get("workflows_enabled", False) != expected_enabled
                or current.get("workspace_key") != _workspace_key(expected_root)
                or current.get("workspace_environment") != ("demo" if config["mode"] == "demo" else config["workspace_environment"])
                or current.get("mode_switch_enabled") is not True
                or current.get("live_workspace_configured") is not bool(config.get("live_root"))
                or current.get("live_setup_complete") is not bool(config.get("setup_complete"))):
            parser.error(f"port {args.port} already serves a different workspace or mode; select a mode in the frontend or stop this service first")
        save_runtime_config(config_path, config)
        print(f"AI Job Search is already running at {url}")
        if not args.no_browser:
            webbrowser.open(url)
        return 0

    save_runtime_config(config_path, config)
    subprocess.run(["npm", "run", "build"], cwd=ROOT, check=True)
    command = [sys.executable, "-m", "tools.local_bridge", "--runtime-config", str(config_path)]
    log_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with log_path.open("a", encoding="utf-8") as log:
        process = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    pid_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    pid_path.write_text(f"{process.pid}\n", encoding="ascii")
    pid_path.chmod(0o600)
    for _ in range(60):
        status = _status(args.port)
        if status:
            if status.get("mode") != config["mode"]:
                raise RuntimeError("Local bridge started in a different mode than its trusted runtime config.")
            break
        if process.poll() is not None:
            pid_path.unlink(missing_ok=True)
            raise RuntimeError(f"Local bridge exited with status {process.returncode}; see {log_path}.")
        time.sleep(0.2)
    else:
        raise RuntimeError(f"Local bridge did not become ready; see {log_path}.")
    print(f"AI Job Search {config['mode']} mode started at {url}")
    if not args.no_browser:
        webbrowser.open(url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
