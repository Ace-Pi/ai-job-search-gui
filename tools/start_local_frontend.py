#!/usr/bin/env python3
"""Start, stop, or configure the local AI Job Search frontend."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import signal
import socket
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


if sys.platform == "linux":
    import fcntl


ROOT = PROJECT_ROOT
DEFAULT_PORT = 8765
READY_TIMEOUT = 15
LEGACY_PID_FILE = ROOT / "workflow_runs/frontend-service.pid"


def _url(port: int) -> str:
    return f"http://127.0.0.1:{port}/"


def _status(port: int):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=1.5) as response:
            value = json.loads(response.read().decode("utf-8"))
            return value if isinstance(value, dict) else None
    except (OSError, urllib.error.URLError, ValueError):
        return None


def _workspace_key(root: Path) -> str:
    return hashlib.sha256(str(root.resolve()).encode("utf-8")).hexdigest()


def _read_pid(path: Path) -> int | None:
    try:
        return int(path.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return None


def _process_args(pid: int) -> list[str]:
    return Path(f"/proc/{pid}/cmdline").read_bytes().decode("utf-8").split("\0")[:-1]


def _alive(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return False


def _stop(port: int) -> int:
    _config_path, pid_path, _log_path = service_paths(port)
    source = pid_path if pid_path.exists() else LEGACY_PID_FILE
    pid = _read_pid(source)
    if pid is None or pid <= 1:
        source.unlink(missing_ok=True)
        print(f"No managed frontend process is recorded for port {port}.")
        return 0
    descriptor = None
    try:
        # A pidfd pins the process identity, even if its numeric PID is reused.
        descriptor = os.pidfd_open(pid)
        if not _alive(pid):
            raise ProcessLookupError
        command = _process_args(pid)
        bridge = "tools.local_bridge" in command
        supervisor = "tools.start_local_frontend" in command or any(Path(arg).resolve() == Path(__file__).resolve() for arg in command[1:] if arg.endswith(".py"))
        def option(name):
            for index, arg in enumerate(command):
                if arg == name:
                    return command[index + 1]
                if arg.startswith(name + "="):
                    return arg.split("=", 1)[1]
            return None

        configured_port = option("--port")
        runtime_config = option("--runtime-config")
        if configured_port is not None:
            correct_port = configured_port == str(port)
        elif runtime_config is not None:
            correct_port = Path(runtime_config) == service_paths(port)[0]
        else:
            correct_port = port == DEFAULT_PORT
        if not (bridge or supervisor) or not correct_port:
            print("The recorded PID belongs to another process or port; it was left untouched.", file=sys.stderr)
            if _read_pid(source) == pid:
                source.unlink(missing_ok=True)
            return 2
        signal.pidfd_send_signal(descriptor, signal.SIGTERM)
        deadline = time.monotonic() + 30
        while _alive(pid):
            if time.monotonic() >= deadline:
                print("Frontend shutdown is still in progress; its PID file was retained.", file=sys.stderr)
                return 2
            time.sleep(0.05)
    except ProcessLookupError:
        pass
    except FileNotFoundError:
        pass
    except (OSError, ValueError, IndexError) as exc:
        print(f"The recorded PID could not be safely stopped: {exc}", file=sys.stderr)
        return 2
    finally:
        if descriptor is not None:
            os.close(descriptor)
    if _read_pid(source) == pid:
        source.unlink(missing_ok=True)
    print(f"Local frontend service on port {port} stopped. Any active Codex turn is recorded as interrupted and is not replayed.")
    return 0


class _Shutdown(BaseException):
    def __init__(self, signum):
        self.signum = signum


def _handle_signal(signum, _frame):
    raise _Shutdown(signum)


def _children() -> set[int]:
    """Include descendants in separate sessions (for example Codex)."""
    parents = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            fields = (entry / "stat").read_text().rsplit(")", 1)[1].split()
            parents[int(entry.name)] = int(fields[1])
        except (OSError, ValueError, IndexError):
            continue
    owned = {os.getpid()}
    while True:
        expanded = owned | {pid for pid, parent in parents.items() if parent in owned}
        if expanded == owned:
            return owned - {os.getpid()}
        owned = expanded


def _signal_children(signum):
    for pid in _children():
        descriptor = None
        try:
            descriptor = os.pidfd_open(pid)
            # Recheck ancestry after pinning identity; never signal a reused PID.
            if pid in _children():
                signal.pidfd_send_signal(descriptor, signum)
        except ProcessLookupError:
            pass
        finally:
            if descriptor is not None:
                os.close(descriptor)


def _reap():
    while True:
        try:
            if os.waitpid(-1, os.WNOHANG)[0] == 0:
                return
        except ChildProcessError:
            return


def _cleanup(process):
    # Give the bridge time to record interrupted turns and close Codex itself.
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=18)
        except subprocess.TimeoutExpired:
            pass
    for signum, timeout in ((signal.SIGTERM, 2), (signal.SIGKILL, 2)):
        deadline = time.monotonic() + timeout
        while _children():
            _signal_children(signum)
            _reap()
            if time.monotonic() >= deadline:
                break
            time.sleep(0.05)
    _reap()


def _supervise(args, config, config_path, pid_path, ready):
    process = None
    libc = None
    previous_subreaper = None
    previous = {sig: signal.signal(sig, _handle_signal) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        # Linux subreaper: adopt grandchildren if their parent exits, including
        # children that create a separate session. They remain ours to clean up.
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        previous_subreaper = ctypes.c_int()
        if libc.prctl(37, ctypes.byref(previous_subreaper), 0, 0, 0) != 0:
            raise OSError(ctypes.get_errno(), "cannot inspect child process cleanup")
        if libc.prctl(36, 1, 0, 0, 0) != 0:  # PR_SET_CHILD_SUBREAPER
            raise OSError(ctypes.get_errno(), "cannot enable child process cleanup")
        pid_path.write_text(f"{os.getpid()}\n", encoding="ascii")
        pid_path.chmod(0o600)
        build = subprocess.Popen(["npm", "run", "build"], cwd=ROOT, stdin=subprocess.DEVNULL, start_new_session=True)
        if build.wait() != 0:
            raise RuntimeError("Frontend build failed.")
        # Do not overwrite configuration until the build succeeds.
        save_runtime_config(config_path, config)
        process = subprocess.Popen(
            [sys.executable, "-m", "tools.local_bridge", "--runtime-config", str(config_path)],
            cwd=ROOT, stdin=subprocess.DEVNULL, start_new_session=True,
        )
        deadline = time.monotonic() + READY_TIMEOUT
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"Local bridge exited with status {process.returncode}.")
            status = _status(args.port)
            if status:
                if status.get("mode") != config["mode"]:
                    raise RuntimeError("Local bridge started in a different mode than its trusted runtime config.")
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("Local bridge did not become ready.")
        print(f"AI Job Search {config['mode']} mode started at {_url(args.port)}", flush=True)
        if ready is not None:
            os.write(ready, b"1")
            os.close(ready)
            ready = None
        if not args.no_browser:
            webbrowser.open(_url(args.port))
        return process.wait()
    except _Shutdown as exc:
        return 128 + exc.signum
    except (ImportError, OSError, RuntimeError) as exc:
        print(f"Frontend launcher: {exc}", file=sys.stderr, flush=True)
        return 1
    finally:
        # Repeated signals must not interrupt cleanup.
        for sig in previous:
            signal.signal(sig, signal.SIG_IGN)
        _cleanup(process)
        if libc is not None and previous_subreaper is not None:
            libc.prctl(36, previous_subreaper.value, 0, 0, 0)
        if _read_pid(pid_path) == os.getpid():
            pid_path.unlink(missing_ok=True)
        if ready is not None:
            os.close(ready)
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def _launch(args, config, config_path, pid_path, log_path):
    if args.foreground:
        return _supervise(args, config, config_path, pid_path, None)
    read_fd, write_fd = os.pipe()
    child = os.fork()
    if child == 0:
        os.close(read_fd)
        os.setsid()
        with open(os.devnull, "rb") as null, log_path.open("a", encoding="utf-8") as log:
            os.dup2(null.fileno(), 0)
            os.dup2(log.fileno(), 1)
            os.dup2(log.fileno(), 2)
        code = _supervise(args, config, config_path, pid_path, write_fd)
        os._exit(code)
    os.close(write_fd)
    previous = {sig: signal.signal(sig, _handle_signal) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        if os.read(read_fd, 1) != b"1":
            os.waitpid(child, 0)
            print(f"Frontend startup failed; see {log_path}.", file=sys.stderr)
            return 1
        print(f"AI Job Search {config['mode']} mode started at {_url(args.port)} (log: {log_path})")
        return 0
    except _Shutdown as exc:
        for sig in previous:
            signal.signal(sig, signal.SIG_IGN)
        os.kill(child, signal.SIGTERM)
        os.waitpid(child, 0)
        return 128 + exc.signum
    finally:
        os.close(read_fd)
        for sig, handler in previous.items():
            signal.signal(sig, handler)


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


def _main(argv=None):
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
    parser.add_argument("--foreground", action="store_true", help="stay attached and supervise the service until stopped (Linux)")
    parser.add_argument("--stop", action="store_true", help="stop the managed service on this port")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")

    if args.stop:
        return _stop(args.port)

    config_path, pid_path, log_path = service_paths(args.port)
    pid_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Keep the lock file inode stable: never unlink it, including on shutdown.
    with pid_path.with_suffix(".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
        except BlockingIOError:
            acquired = False
        try:
            config = _build_config(args, config_path)
        except (FileNotFoundError, OSError, ValueError) as exc:
            parser.error(str(exc))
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
            if args.foreground:
                parser.error(f"port {args.port} is already running; foreground mode cannot supervise an existing service")
            print(f"AI Job Search is already running at {_url(args.port)}")
            if not args.no_browser:
                webbrowser.open(_url(args.port))
            return 0
        if not acquired:
            parser.error(f"a managed frontend on port {args.port} is starting or stopping; try again later")
        # An older launcher may have started a bridge without a lifecycle lock.
        recorded_pid = _read_pid(pid_path)
        if recorded_pid and recorded_pid > 1 and _alive(recorded_pid):
            command = _process_args(recorded_pid)
            if "tools.local_bridge" in command:
                parser.error("the recorded bridge is not ready; stop it before restarting")
        # Remove stale records only while holding the per-port lifecycle lock.
        pid_path.unlink(missing_ok=True)
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(("127.0.0.1", args.port))
            except OSError:
                parser.error(f"port {args.port} is in use; its owner was left untouched")
        return _launch(args, config, config_path, pid_path, log_path)


def main(argv=None):
    if sys.platform != "linux" or not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
        try:
            from tools.portable_frontend_launcher import main as portable_main
        except ModuleNotFoundError:
            from portable_frontend_launcher import main as portable_main
        return portable_main(argv)
    try:
        return _main(argv)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
