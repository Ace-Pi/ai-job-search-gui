"""Regression coverage for shipping public Demo fixtures without ignore negations."""

import subprocess
import sys
import tempfile
import unittest
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class PublicDemoPackagingTests(unittest.TestCase):
    def test_demo_fixtures_do_not_require_personal_data_ignore_negations(self):
        with tempfile.TemporaryDirectory() as temporary:
            repository = Path(temporary)
            (repository / ".gitignore").write_bytes((ROOT / ".gitignore").read_bytes())
            subprocess.run(["git", "init", "--quiet", str(repository)], check=True)

            fixture_paths = [
                "demo-fixtures/applications.csv",
                "demo-fixtures/vacancies.json",
                "demo-fixtures/documents/applications/example/cv.pdf.fixture",
            ]
            protected_paths = [
                "job_search_tracker.csv",
                "job_scraper/seen_jobs.json",
                "documents/applications/example/cv.pdf",
            ]
            checked = subprocess.run(
                ["git", "-C", str(repository), "check-ignore", "--no-index", "--stdin"],
                input="\n".join(fixture_paths + protected_paths) + "\n",
                text=True,
                capture_output=True,
                check=False,
            )

        ignored = set(checked.stdout.splitlines())
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertTrue(set(protected_paths).issubset(ignored), ignored)
        self.assertTrue(set(fixture_paths).isdisjoint(ignored), ignored)

        guard = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "security_guards.py")],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(guard.returncode, 0, guard.stdout + guard.stderr)

        with tempfile.TemporaryDirectory() as temporary:
            export_shape = Path(temporary) / "export"
            shutil.copytree(
                ROOT,
                export_shape,
                ignore=shutil.ignore_patterns(".git", "node_modules", "workflow_runs", "__pycache__", ".venv", "venv"),
            )
            privacy = subprocess.run(
                [sys.executable, str(export_shape / "tools" / "publication_privacy_scan.py"), str(export_shape)],
                cwd=export_shape,
                text=True,
                capture_output=True,
                check=False,
            )
        self.assertEqual(privacy.returncode, 0, privacy.stdout + privacy.stderr)


if __name__ == "__main__":
    unittest.main()
