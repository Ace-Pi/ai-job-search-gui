"""Offline checks for bounded compilation and stage diagnostics."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

from tools.workflow_budget import main


class WorkflowBudgetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.run_dir = self.root / "runs"
        self.output = self.root / "main_test.pdf"

    def call(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(list(args))
        return code, out.getvalue()

    def compile(self, program, *options):
        return self.call("run", "--run-dir", str(self.run_dir), "--stage", "apply-pdf-cv",
                         "--expect", str(self.output), "--preserve", str(self.output),
                         *options, "--", sys.executable, "-c", program, str(self.output))

    def state(self):
        return json.loads((self.run_dir / "apply-pdf-cv.json").read_text(encoding="utf-8"))

    def test_successful_simulated_pdf_compilation_is_quiet_and_measured(self):
        code, output = self.compile("import pathlib,sys; pathlib.Path(sys.argv[1]).write_bytes(b'%PDF-1.4\\n'); print('compile ok')")
        self.assertEqual(0, code)
        self.assertEqual(b"%PDF-1.4\n", self.output.read_bytes())
        self.assertNotIn("compile ok", output)
        self.assertIn("status=success", output)
        self.assertEqual(1, len(self.state()["attempts"]))
        self.assertGreater(self.state()["output_bytes"], 0)
        self.assertIn("compile ok", (self.run_dir / "apply-pdf-cv-1.log").read_text())

    def test_three_repair_attempts_then_stops_and_preserves_previous_pdf(self):
        self.output.write_bytes(b"previous valid PDF")
        program = "import pathlib,sys; pathlib.Path(sys.argv[1]).write_bytes(b'broken'); print('! Fatal compile error'); sys.exit(1)"
        for attempt in range(4):
            code, output = self.compile(program)
            self.assertEqual(1, code)
            self.assertIn("Fatal compile error", output)
            self.assertEqual(b"previous valid PDF", self.output.read_bytes())
            self.assertEqual(attempt + 1, len(self.state()["attempts"]))
        code, output = self.compile(program)
        self.assertEqual(3, code)
        self.assertIn("status=repair_limit", output)
        self.assertEqual(4, len(self.state()["attempts"]))
        self.assertEqual(3, self.state()["retry_count"])
        self.assertEqual(b"previous valid PDF", self.output.read_bytes())

    def test_timeout_stops_command_and_preserves_pdf(self):
        self.output.write_bytes(b"previous valid PDF")
        code, output = self.compile("import time; time.sleep(2)", "--attempt-seconds", "1")
        self.assertEqual(124, code)
        self.assertIn("status=timeout", output)
        self.assertEqual(b"previous valid PDF", self.output.read_bytes())

    def test_zero_exit_without_fresh_pdf_is_failure(self):
        self.output.write_bytes(b"previous valid PDF")
        code, output = self.compile("print('compiler returned without producing output')")
        self.assertEqual(1, code)
        self.assertIn("expected fresh output missing", output)
        self.assertEqual(b"previous valid PDF", self.output.read_bytes())

    def test_large_compile_log_stays_on_disk(self):
        program = "import sys; print('x' * 20000); print('! final error'); sys.exit(1)"
        code, output = self.compile(program)
        self.assertEqual(1, code)
        self.assertLess(len(output), 1600)
        self.assertIn("final error", output)
        self.assertGreater((self.run_dir / "apply-pdf-cv-1.log").stat().st_size, 20000)

    def test_stage_budget_exhaustion_prevents_execution(self):
        self.call("start", "--run-dir", str(self.run_dir), "--stage", "apply-pdf-cv",
                  "--budget-seconds", "1")
        state = self.state()
        state["started_at"] -= 2
        (self.run_dir / "apply-pdf-cv.json").write_text(json.dumps(state), encoding="utf-8")
        code, output = self.compile("raise RuntimeError('should not run')")
        self.assertEqual(3, code)
        self.assertIn("status=budget_exhausted", output)
        self.assertEqual([], self.state()["attempts"])

    def test_model_stage_records_measurable_counters(self):
        code, _ = self.call("start", "--run-dir", str(self.run_dir), "--stage", "apply-review")
        self.assertEqual(0, code)
        code, output = self.call("finish", "--run-dir", str(self.run_dir), "--stage", "apply-review",
                                 "--status", "success", "--output-bytes", "4096", "--retries", "2")
        self.assertEqual(0, code)
        self.assertIn("output_bytes=4096", output)
        self.assertIn("retries=2", output)


if __name__ == "__main__":
    unittest.main()
