import argparse
import json
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import unittest
import shutil
from pathlib import Path
from unittest.mock import patch

import tools.frontend_runtime as frontend_runtime
import tools.start_local_frontend as launcher


class FrontendRuntimeTests(unittest.TestCase):
    def test_pid_config_and_log_paths_are_unique_per_port(self):
        first = frontend_runtime.service_paths(8765)
        second = frontend_runtime.service_paths(8766)
        self.assertEqual(len(set(first + second)), 6)

    def test_fresh_launcher_configuration_defaults_to_demo_and_restart_restores_saved_mode(self):
        with tempfile.TemporaryDirectory() as temporary:
            runtime_root = Path(temporary) / 'frontend'
            fixture_root = Path(temporary) / 'fictional-workspace'
            fixture_root.mkdir()
            config_path = runtime_root / 'service-8765.json'
            args = argparse.Namespace(
                port=8765, mode=None, workspace=None, workspace_environment=None,
                setup_complete=None, enable_workflows=None,
            )
            with patch.object(frontend_runtime, 'RUNTIME_ROOT', runtime_root):
                fresh = launcher._build_config(args, config_path)
                self.assertEqual(fresh['mode'], 'demo')
                fresh.update({
                    'mode': 'live', 'live_root': str(fixture_root),
                    'workspace_environment': 'test', 'setup_complete': False,
                    'workflows_enabled': False,
                })
                frontend_runtime.save_runtime_config(config_path, fresh)
                restored = launcher._build_config(args, config_path)
            self.assertEqual(restored['mode'], 'live')
            self.assertEqual(restored['workspace_environment'], 'test')
            self.assertEqual(restored['live_root'], str(fixture_root))

    def test_default_service_paths_do_not_collide_between_ports(self):
        config_a, pid_a, log_a = frontend_runtime.service_paths(18761)
        config_b, pid_b, log_b = frontend_runtime.service_paths(18762)
        self.assertNotEqual(config_a, config_b)
        self.assertNotEqual(pid_a, pid_b)
        self.assertNotEqual(log_a, log_b)

    def test_setup_check_uses_canonical_file_presence_not_a_private_profile_format(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            files = (
                'CLAUDE.md',
                '.claude/skills/job-application-assistant/01-candidate-profile.md',
                'cv/main_example.tex',
                '.agents/codex-runtime.md',
                '.agents/skills/job-application-assistant/SKILL.md',
                '.agents/skills/apply/SKILL.md',
            )
            for relative in files:
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('Fictional candidate profile and setup fixture.\n', encoding='utf-8')
            complete, missing = frontend_runtime.setup_completion(root)
        self.assertTrue(complete)
        self.assertEqual(missing, [])

    def test_managed_service_switches_isolated_roots_and_restores_mode_after_restart(self):
        with tempfile.TemporaryDirectory() as temporary:
            project_root = Path(temporary) / 'project'
            shutil.copytree(
                frontend_runtime.PROJECT_ROOT,
                project_root,
                ignore=shutil.ignore_patterns('.git', 'node_modules', 'workflow_runs', '__pycache__', '.venv', 'venv'),
            )
            runtime_patch = patch.object(frontend_runtime, 'RUNTIME_ROOT', project_root / 'workflow_runs' / 'frontend')
            runtime_patch.start()
            self.addCleanup(runtime_patch.stop)
            live_root = Path(temporary) / 'fictional-live'
            (live_root / 'job_scraper').mkdir(parents=True)
            (live_root / 'documents' / 'applications').mkdir(parents=True)
            (live_root / 'cv').mkdir()
            (live_root / 'cover_letters').mkdir()
            (live_root / 'job_search_tracker.csv').write_text(
                'date,company,role,status\n2026-10-31,Fictional Live Marker,Engineer,applied\n', encoding='utf-8',
            )
            (live_root / 'job_scraper' / 'seen_jobs.json').write_text(json.dumps({'seen': {}}), encoding='utf-8')

            for _ in range(100):
                with socket.socket() as probe:
                    probe.bind(('127.0.0.1', 0))
                    port = probe.getsockname()[1]
                config_path, _pid_path, _log_path = frontend_runtime.service_paths(port)
                if not config_path.exists():
                    break
            else:
                self.fail('could not find an unused local port/config pair')

            config = {
                'version': 1, 'port': port, 'mode': 'demo', 'live_root': str(live_root),
                'workspace_environment': 'test', 'setup_complete': False, 'workflows_enabled': False,
            }
            frontend_runtime.save_runtime_config(config_path, config)
            base_url = f'http://127.0.0.1:{port}'
            process = None

            def launch():
                return subprocess.Popen(
                    [sys.executable, '-m', 'tools.local_bridge', '--runtime-config', str(config_path)],
                    cwd=project_root,
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )

            def status_now():
                try:
                    with urllib.request.urlopen(f'{base_url}/api/status', timeout=0.5) as response:
                        return json.loads(response.read().decode('utf-8'))
                except (OSError, urllib.error.URLError, ValueError):
                    return None

            def wait_status(predicate):
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        self.fail(f'local bridge exited with {process.returncode}')
                    current = status_now()
                    if current and predicate(current):
                        return current
                    time.sleep(0.1)
                self.fail('local bridge did not reach the expected mode')

            def api_request(route, *, method='GET', payload=None, headers=None):
                body = json.dumps(payload).encode('utf-8') if payload is not None else None
                request = urllib.request.Request(f'{base_url}{route}', data=body, method=method, headers=headers or {})
                with urllib.request.urlopen(request, timeout=3) as response:
                    return response.status, response.read()

            def switch(current, target):
                headers = {
                    'Content-Type': 'application/json',
                    'Origin': base_url,
                    'X-Mode-Token': current['mode_token'],
                    'X-Bridge-Instance': current['instance_id'],
                }
                return api_request('/api/mode', method='POST', payload={'mode': target}, headers=headers)

            try:
                process = launch()
                demo = wait_status(lambda item: item.get('mode') == 'demo')
                self.assertEqual(demo['workspace_environment'], 'demo')
                self.assertEqual(demo['workspace_label'], 'Fictional sample data')
                self.assertFalse(demo['workflows_enabled'])
                self.assertTrue(demo['configuration_matches_data'])
                status, body = api_request('/api/data', headers={'X-Bridge-Instance': demo['instance_id']})
                self.assertEqual(status, 200)
                self.assertNotIn('Fictional Live Marker', body.decode('utf-8'))
                demo_key = demo['workspace_key']

                try:
                    api_request('/api/mode', method='POST', payload={'mode': 'live', 'workspace': str(live_root)}, headers={
                        'Content-Type': 'application/json', 'Origin': base_url,
                        'X-Mode-Token': demo['mode_token'], 'X-Bridge-Instance': demo['instance_id'],
                    })
                    self.fail('browser-supplied workspace paths must be rejected')
                except urllib.error.HTTPError as error:
                    self.assertEqual(error.code, 400)

                self.assertEqual(switch(demo, 'live')[0], 202)
                live = wait_status(lambda item: item.get('mode') == 'live' and item.get('instance_id') != demo['instance_id'])
                self.assertEqual(live['workspace_environment'], 'test')
                self.assertEqual(live['workspace_label'], 'Test workspace')
                self.assertNotEqual(live['workspace_key'], demo_key)
                self.assertFalse(live['workflows_enabled'])
                self.assertTrue(live['configuration_matches_data'])
                status, body = api_request('/api/data', headers={'X-Bridge-Instance': live['instance_id']})
                self.assertEqual(status, 200)
                self.assertIn('Fictional Live Marker', body.decode('utf-8'))

                self.assertEqual(switch(live, 'demo')[0], 202)
                demo_again = wait_status(lambda item: item.get('mode') == 'demo' and item.get('instance_id') != live['instance_id'])
                self.assertEqual(demo_again['workspace_key'], demo_key)
                self.assertEqual(demo_again['workspace_label'], 'Fictional sample data')
                self.assertFalse(demo_again['workflows_enabled'])
                self.assertNotEqual(live['workspace_key'], demo_again['workspace_key'])

                process.terminate()
                process.wait(timeout=5)
                process = launch()
                restored = wait_status(lambda item: item.get('mode') == 'demo' and item.get('instance_id') != demo_again['instance_id'])
                self.assertEqual(restored['workspace_key'], demo_key)
                self.assertEqual(restored['workspace_environment'], 'demo')
                self.assertFalse(restored['workflows_enabled'])
            finally:
                if process is not None and process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)
                config_path.unlink(missing_ok=True)


if __name__ == '__main__':
    unittest.main()
