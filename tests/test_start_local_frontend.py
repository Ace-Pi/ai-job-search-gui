"""Real launcher lifecycle tests; no private workspace or Codex calls."""
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

from tools import frontend_runtime as runtime
from tools import start_local_frontend as launcher


class PortableLauncherTests(unittest.TestCase):
    def test_non_linux_keeps_existing_launcher(self):
        with patch.object(launcher.sys, 'platform', 'win32'), patch('tools.portable_frontend_launcher.main', return_value=0) as fallback:
            self.assertEqual(launcher.main(['--no-browser']), 0)
            fallback.assert_called_once_with(['--no-browser'])

@unittest.skipUnless(sys.platform == 'linux', 'launcher process ownership uses Linux /proc')
class LauncherTests(unittest.TestCase):
    def setUp(self):
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            self.port = probe.getsockname()[1]
        self.paths = runtime.service_paths(self.port)
        self.command = [sys.executable, str(Path(launcher.__file__).resolve()), '--port', str(self.port), '--no-browser']
        self.processes = []
        self.addCleanup(self.cleanup)

    def cleanup(self):
        for process in self.processes:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=30)
        if self.paths[1].exists():
            subprocess.run(self.command + ['--stop'], capture_output=True, timeout=35)
        for path in (*self.paths, self.paths[1].with_suffix('.lock')):
            path.unlink(missing_ok=True)

    def launch(self, *args, env=None):
        process = subprocess.Popen(self.command + list(args), cwd='/tmp', env=env,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True, start_new_session=True)
        self.processes.append(process)
        return process

    def wait_ready(self, process):
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            status = launcher._status(self.port)
            if status:
                self.assertEqual(status['mode'], 'demo')
                self.assertFalse(status['workflows_enabled'])
                return status
            if process.poll() is not None and process.returncode:
                self.fail(process.communicate()[0])
            time.sleep(0.05)
        self.fail('service not ready')

    def assert_stopped(self):
        self.assertFalse(self.paths[1].exists(), 'stale PID file')
        self.assertIsNone(launcher._status(self.port))
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(('127.0.0.1', self.port))

    def test_foreground_noninteractive_sigint_and_sigterm_and_restart(self):
        for signum in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(signum=signum):
                process = self.launch('--foreground')
                self.wait_ready(process)
                self.assertEqual(launcher._read_pid(self.paths[1]), process.pid)
                self.assertIsNone(process.poll())
                process.send_signal(signum)
                output, _ = process.communicate(timeout=30)
                self.assertEqual(process.returncode, 128 + signum, output)
                self.assert_stopped()

    def test_background_duplicate_stop_and_foreground_refusal(self):
        self.command = self.command[:2] + [f'--port={self.port}', '--no-browser']
        process = self.launch()
        output, _ = process.communicate(timeout=30)
        self.assertEqual(process.returncode, 0, output)
        self.wait_ready(process)
        pid = launcher._read_pid(self.paths[1])
        self.assertNotEqual(pid, process.pid)
        duplicate = subprocess.run(self.command, capture_output=True, text=True, timeout=10)
        self.assertEqual(duplicate.returncode, 0, duplicate.stderr)
        self.assertIn('already running', duplicate.stdout)
        self.assertEqual(launcher._read_pid(self.paths[1]), pid)
        refused = subprocess.run(self.command + ['--foreground'], capture_output=True, text=True, timeout=10)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn('cannot supervise', refused.stderr)
        stop = subprocess.run(self.command + ['--stop'], capture_output=True, text=True, timeout=35)
        self.assertEqual(stop.returncode, 0, stop.stderr)
        self.assert_stopped()

    def test_background_sigterm_cleans_service(self):
        process = self.launch()
        output, _ = process.communicate(timeout=30)
        self.assertEqual(process.returncode, 0, output)
        self.wait_ready(process)
        pid = launcher._read_pid(self.paths[1])
        os.kill(pid, signal.SIGTERM)
        deadline = time.monotonic() + 30
        while self.paths[1].exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assert_stopped()

    def test_foreign_port_and_pid_are_left_untouched(self):
        with socket.socket() as foreign:
            foreign.bind(('127.0.0.1', self.port))
            foreign.listen()
            result = subprocess.run(self.command + ['--foreground'], capture_output=True, text=True, timeout=10)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('in use', result.stderr)
            self.assertFalse(self.paths[0].exists())
            self.assertEqual(foreign.getsockname()[1], self.port)
        self.paths[1].parent.mkdir(parents=True, exist_ok=True)
        self.paths[1].write_text(str(os.getpid()))
        result = subprocess.run(self.command + ['--stop'], capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(launcher._alive(os.getpid()))
        self.assertFalse(self.paths[1].exists())

    def test_stop_removes_zombie_and_malformed_pid_records(self):
        process = subprocess.Popen([sys.executable, '-c', 'pass'])
        self.processes.append(process)
        deadline = time.monotonic() + 5
        while launcher._alive(process.pid) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertFalse(launcher._alive(process.pid))
        self.paths[1].parent.mkdir(parents=True, exist_ok=True)
        for value in (str(process.pid), 'invalid PID', '-1'):
            self.paths[1].write_text(value)
            result = subprocess.run(self.command + ['--stop'], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(self.paths[1].exists())
        process.wait(timeout=5)

    def fake_build(self, directory, body):
        path = Path(directory) / 'npm'
        path.write_text(f'#!{sys.executable}\n' + body)
        path.chmod(0o700)
        return {**os.environ, 'PATH': directory + os.pathsep + os.environ['PATH']}

    def test_build_failure_and_stale_pid_cleanup_both_modes(self):
        with tempfile.TemporaryDirectory() as temporary:
            env = self.fake_build(temporary, 'raise SystemExit(7)\n')
            for args in ([], ['--foreground']):
                self.paths[1].parent.mkdir(parents=True, exist_ok=True)
                self.paths[1].write_text('99999999\n')
                process = self.launch(*args, env=env)
                output, _ = process.communicate(timeout=10)
                self.assertNotEqual(process.returncode, 0, output)
                self.assert_stopped()

    def test_stop_during_build_reaps_detached_stubborn_descendants_and_blocks_duplicate(self):
        with tempfile.TemporaryDirectory() as temporary:
            child_file = Path(temporary) / 'child.pid'
            # Parent exits on SIGTERM; the separate-session child ignores it.
            body = (
                'import subprocess, sys, time\n'
                'child = subprocess.Popen([sys.executable, "-c", '
                '"import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(120)"], start_new_session=True)\n'
                f'open({str(child_file)!r}, "w").write(str(child.pid))\n'
                'time.sleep(120)\n'
            )
            env = self.fake_build(temporary, body)
            process = self.launch('--foreground', env=env)
            deadline = time.monotonic() + 10
            while not child_file.exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertTrue(child_file.exists())
            child = int(child_file.read_text())
            duplicate = subprocess.run(self.command, capture_output=True, text=True, timeout=10)
            self.assertNotEqual(duplicate.returncode, 0)
            self.assertIn('starting or stopping', duplicate.stderr)
            stop = subprocess.run(self.command + ['--stop'], capture_output=True, text=True, timeout=35)
            self.assertEqual(stop.returncode, 0, stop.stderr)
            output, _ = process.communicate(timeout=30)
            self.assertEqual(process.returncode, 143, output)
            self.assertFalse(Path(f'/proc/{child}').exists(), 'owned descendant not reaped')
            self.assert_stopped()

    def test_interrupt_background_launcher_during_build_cleans_children(self):
        with tempfile.TemporaryDirectory() as temporary:
            child_file = Path(temporary) / 'child.pid'
            body = (
                'import subprocess, sys, time\n'
                'child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], start_new_session=True)\n'
                f'open({str(child_file)!r}, "w").write(str(child.pid))\n'
                'time.sleep(120)\n'
            )
            process = self.launch(env=self.fake_build(temporary, body))
            deadline = time.monotonic() + 10
            while not child_file.exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertTrue(child_file.exists())
            child = int(child_file.read_text())
            process.terminate()
            output, _ = process.communicate(timeout=30)
            self.assertEqual(process.returncode, 143, output)
            self.assertFalse(Path(f'/proc/{child}').exists())
            self.assert_stopped()

    def test_supervised_mode_switch_keeps_launcher_alive(self):
        with tempfile.TemporaryDirectory() as temporary:
            config = launcher._new_config(self.port)
            config['live_root'] = temporary
            config['workspace_environment'] = 'test'
            runtime.save_runtime_config(self.paths[0], config)
            process = self.launch('--foreground')
            current = self.wait_ready(process)
            base = launcher._url(self.port).rstrip('/')
            request = urllib.request.Request(base + '/api/mode',
                data=json.dumps({'mode': 'live'}).encode(), method='POST', headers={
                    'Content-Type': 'application/json', 'Origin': base,
                    'X-Mode-Token': current['mode_token'], 'X-Bridge-Instance': current['instance_id'],
                })
            with urllib.request.urlopen(request, timeout=3) as response:
                self.assertEqual(response.status, 202)
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                status = launcher._status(self.port)
                if status and status['mode'] == 'live':
                    break
                time.sleep(0.05)
            else:
                self.fail('supervised bridge did not restart into Live mode')
            self.assertIsNone(process.poll())
            self.assertEqual(launcher._read_pid(self.paths[1]), process.pid)
            self.assertFalse(status['workflows_enabled'])
            self.assertEqual(list(Path(temporary).iterdir()), [])
            process.terminate()
            process.communicate(timeout=30)
            self.assert_stopped()
            self.assertEqual(runtime.load_runtime_config(self.paths[0])['mode'], 'live')

    def test_bridge_readiness_timeout_and_early_exit_clean_up(self):
        # Isolate the supervisor from the test runner's own subprocesses.
        script = (
            'import argparse, subprocess; from unittest.mock import patch; '
            'from tools import start_local_frontend as l; '
            f'p = l.service_paths({self.port}); '
            'p[1].parent.mkdir(parents=True, exist_ok=True); '
            f'a = argparse.Namespace(port={self.port}, no_browser=True); '
            'original = subprocess.Popen\n'
            'def spawn(command, **kwargs):\n'
            '    if "tools.local_bridge" in command:\n'
            '        command = [l.sys.executable, "-c", BRIDGE]\n'
            '    return original(command, **kwargs)\n'
            'with patch.object(l, "READY_TIMEOUT", TIMEOUT), patch.object(l.subprocess, "Popen", side_effect=spawn):\n'
            '    raise SystemExit(l._supervise(a, {"mode": "demo"}, p[0], p[1], None))\n'
        )
        for timeout, bridge in ((0, 'import time; time.sleep(120)'), (15, 'raise SystemExit(3)')):
            process = subprocess.run([sys.executable, '-c', f'TIMEOUT={timeout}; BRIDGE={bridge!r}; ' + script],
                                     cwd=runtime.PROJECT_ROOT, capture_output=True, text=True, timeout=30)
            self.assertEqual(process.returncode, 1, process.stdout + process.stderr)
            self.assertIn('Local bridge', process.stderr)
            self.assert_stopped()

    def test_default_port_8765_released_in_both_modes(self):
        port = launcher.DEFAULT_PORT
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(('127.0.0.1', port))
            except OSError:
                self.skipTest('port 8765 is already in use; leave its service untouched')
        paths = runtime.service_paths(port)
        if paths[1].exists():
            self.skipTest('port 8765 has an existing service record')
        saved = {path: path.read_bytes() if path.exists() else None for path in (*paths, paths[1].with_suffix('.lock'))}
        command = [sys.executable, str(Path(launcher.__file__).resolve()), '--no-browser']
        process = None
        try:
            for args in (['--foreground'], []):
                process = subprocess.Popen(command + ['--mode', 'demo', '--disable-workflows'] + args,
                                           cwd='/tmp', stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                           start_new_session=True)
                deadline = time.monotonic() + 30
                while not launcher._status(port) and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertIsNotNone(launcher._status(port))
                stop = subprocess.run(command + ['--stop'], capture_output=True, text=True, timeout=35)
                self.assertEqual(stop.returncode, 0, stop.stderr)
                process.wait(timeout=30)
                self.assertFalse(paths[1].exists())
                with socket.socket() as probe:
                    probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    probe.bind(('127.0.0.1', port))
        finally:
            subprocess.run(command + ['--stop'], capture_output=True, timeout=35)
            if process is not None and process.poll() is None:
                process.terminate()
                process.wait(timeout=30)
            for path, content in saved.items():
                if content is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(content)


if __name__ == '__main__':
    unittest.main()
