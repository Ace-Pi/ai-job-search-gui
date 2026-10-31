import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.appserver_workflow import APP_SERVER_ENV, AppServerError, resolve_app_server_executable


class CodexExecutableTests(unittest.TestCase):
    def test_configured_executable_path_is_resolved(self):
        with tempfile.TemporaryDirectory() as temporary:
            executable = Path(temporary) / "codex"
            executable.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            executable.chmod(0o700)
            with patch.dict(os.environ, {APP_SERVER_ENV: str(executable)}):
                self.assertEqual(resolve_app_server_executable(), str(executable.resolve()))

    def test_codex_on_path_remains_the_default(self):
        with patch.dict(os.environ, {}, clear=True), patch(
            "tools.appserver_workflow.shutil.which", return_value="/fictional/bin/codex"
        ) as which:
            self.assertEqual(resolve_app_server_executable(), "/fictional/bin/codex")
            which.assert_called_once_with("codex")

    def test_missing_codex_has_actionable_setup_message(self):
        with patch.dict(os.environ, {}, clear=True), patch(
            "tools.appserver_workflow.shutil.which", return_value=None
        ):
            with self.assertRaisesRegex(AppServerError, "not found on PATH") as error:
                resolve_app_server_executable()
        self.assertIn(APP_SERVER_ENV, str(error.exception))

    def test_invalid_explicit_path_is_not_silently_ignored(self):
        with patch.dict(os.environ, {APP_SERVER_ENV: "/no/such/fictional/codex"}):
            with self.assertRaisesRegex(AppServerError, APP_SERVER_ENV):
                resolve_app_server_executable()


if __name__ == "__main__":
    unittest.main()
