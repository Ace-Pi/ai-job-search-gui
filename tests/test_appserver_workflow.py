import json
import http.client
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

from tools.appserver_workflow import (
    ACTION_SKILLS,
    AppServerSession,
    CHECK_NAMES,
    WorkflowController,
    WorkflowHTTPServer,
    approval_operation_forbidden,
    _final_agent_message,
)


def fit_result(*, eligibility="PASS", language="PASS", confirmation_required=False):
    match = {"score": 80, "summary": "Good evidence match.", "matches": ["Python"], "gaps": ["Production cloud tenure"]}
    return {
        "assessment_complete": True,
        "company": "Example Employer",
        "role_title": "AI Engineer",
        "application_deadline": None,
        "posting_integrity": {
            "verdict": "posting_guard: clean",
            "confirmation_required": confirmation_required,
            "findings": [],
            "counts": {"hidden_blocks": 0, "instruction_like_lines": 0, "hidden_urls": 0, "invisible_characters": 0, "mixed_script_words": 0},
        },
        "source_host_verification": {"verdict": "pasted text", "hostname": "", "summary": "Pasted posting."},
        "eligibility": {"verdict": eligibility, "evidence": [], "summary": "Work-rights check."},
        "language_gate": {"verdict": language, "evidence": [], "summary": "Language check."},
        "skills_match": match,
        "experience_match": match,
        "behavioral_culture_fit": match,
        "logistics": {"verdict": "PASS", "summary": "Within target location."},
        "salary_benchmark": {"available": False, "summary": "No benchmark configured."},
        "strengths": ["Python", "Applied AI"],
        "gaps": ["Formal product-team tenure"],
        "overall_fit_score": 78,
        "recommendation": "moderate fit",
        "summary": "A plausible fit with specific gaps.",
        "drafting_started": False,
    }


def draft_result(**overrides):
    checks = {name: True for name in CHECK_NAMES}
    checks.update(overrides)
    return {
        "workflow_state": "verified",
        "checks": checks,
        "artifacts": ["cv/main_example_employer_ai_engineer.tex", "cover_letters/cover_example_employer_ai_engineer.tex"],
        "summary": "Every required application check passed.",
        "recording_started": False,
        "submission_attempted": False,
        "employer_contacted": False,
    }


def record_result(**overrides):
    value = {
        "recording_state": "completed",
        "application_record_drafted": True,
        "posting_archive_status": "written",
        "submitted": False,
        "employer_contacted": False,
        "summary": "Tracker row and posting archive are recorded.",
    }
    value.update(overrides)
    return value


def generic_action_result(**overrides):
    value = {
        "workflow_state": "completed", "workflow_verified": True,
        "summary": "The existing workflow completed its required checks.",
        "artifacts": [], "diagnostics": [], "external_action_attempted": False,
        "new_vacancies": 0, "ranked_count": 0,
    }
    value.update(overrides)
    return value


def clean_guard(text, python=None):
    return {
        "verdict": "posting_guard: clean",
        "verdict_line": "posting_guard: clean",
        "hidden_blocks": [], "instruction_like": [], "hidden_urls": [],
        "invisible_chars": {}, "invisible_flagged": 0, "invisible_text": [], "homoglyph_runs": [],
        "cleaned_text": text,
    }


class Script:
    def __init__(self, result=None, *, status="completed", approval=None, blocking=False, notifications=(), handoff=None):
        self.result = result
        self.handoff = handoff
        self.status = status
        self.approval = approval
        self.blocking = blocking
        self.notifications = list(notifications)
        self.started = threading.Event()
        self.release = threading.Event()


class FakeSession:
    def __init__(self, factory, cwd, on_server_request, on_notification, texmf_cache=None):
        self.factory = factory
        self.cwd = cwd
        self.texmf_cache = texmf_cache
        self.on_server_request = on_server_request
        self.on_notification = on_notification
        self.thread_id = None
        self.current_script = None
        self.responses = []
        self.interrupts = []
        self.closed = False
        self.turn_count = 0

    def start(self):
        return None

    def request(self, method, params=None, timeout=30):
        if method == "skills/list":
            skills = [{"name": "job-application-assistant"}, {"name": "apply"}]
            skills.extend({"name": name} for name, _ in ACTION_SKILLS.values())
            return {"data": [{"skills": skills}]}
        if method == "turn/interrupt":
            return self.interrupt(params["threadId"], params["turnId"])
        raise AssertionError(f"unexpected app-server method {method}")

    def start_thread(self):
        self.thread_id = self.factory.thread_id
        return self.thread_id

    def resume_thread(self, thread_id):
        self.factory.resumed_threads.append(thread_id)
        self.thread_id = thread_id

    def run_turn(self, thread_id, inputs, sandbox_policy, output_schema, timeout, on_started, handoff_path=None):
        script = self.factory.scripts.pop(0)
        self.current_script = script
        self.turn_count += 1
        turn_id = f"turn-{self.turn_count}"
        self.factory.turn_calls.append({
            "thread_id": thread_id, "turn_id": turn_id, "inputs": inputs,
            "sandbox_policy": sandbox_policy, "output_schema": output_schema,
            "cwd": str(getattr(self, "next_turn_cwd", self.cwd)),
        })
        self.next_turn_cwd = self.cwd
        on_started(turn_id)
        if script.approval:
            self.on_server_request({"id": script.approval.get("protocol_id", 900 + self.turn_count),
                                    "method": script.approval["method"], "params": script.approval["params"]})
        for event in script.notifications:
            self.on_notification(event)
        if handoff_path is not None and script.handoff is not None:
            handoff_path.write_text(json.dumps(script.handoff))
        script.started.set()
        if script.blocking:
            script.release.wait(timeout=5)
        if script.status == "interrupted":
            return {"status": "interrupted", "text": "", "turn_id": turn_id}
        raw = {"turn": {"status": script.status, "error": {"message": "synthetic fixture failure"}}} if script.status == "failed" else {}
        return {"status": script.status, "text": json.dumps(script.result), "turn_id": turn_id, "raw": raw}

    def respond(self, protocol_id, result=None, error=None):
        self.responses.append({"id": protocol_id, "result": result, "error": error})
        if self.current_script:
            self.current_script.release.set()

    def interrupt(self, thread_id, turn_id):
        self.interrupts.append((thread_id, turn_id))
        if self.current_script:
            self.current_script.status = "interrupted"
            self.current_script.release.set()
        return {"turnId": turn_id}

    def close(self):
        self.closed = True


class FakeFactory:
    def __init__(self, scripts):
        self.scripts = list(scripts)
        self.sessions = []
        self.thread_id = "codex-thread-1"
        self.turn_calls = []
        self.resumed_threads = []

    def __call__(self, **kwargs):
        session = FakeSession(self, **kwargs)
        self.sessions.append(session)
        return session


class AppServerWorkflowTests(unittest.TestCase):
    def make_controller(self, scripts, *, guard=clean_guard):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        for relative in (Path(".agents/skills/job-application-assistant/SKILL.md"), Path(".agents/skills/apply/SKILL.md"), *(path for _, path in ACTION_SKILLS.values())):
            skill_file = root / relative
            skill_file.parent.mkdir(parents=True, exist_ok=True)
            skill_file.write_text("fictional test skill entry\n", encoding="utf-8")
        factory = FakeFactory(scripts)
        controller = WorkflowController(
            root / "workflow_runs/appserver_ledger.json", root / "workflow_runs/appserver_runs",
            project_root=root, appserver_factory=factory, posting_guard=guard,
        )
        self.addCleanup(controller.shutdown)
        return controller, factory, root

    def wait_status(self, controller, run_id, status, timeout=3):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            current = controller.get_run(run_id)
            if current["status"] == status:
                return current
            time.sleep(0.01)
        self.fail(f"run did not reach {status}; latest={controller.get_run(run_id)}")

    def start_fit_run(self, controller, posting="Role: Python Engineer"):
        run, duplicate = controller.create_run(posting, request_key="request-1")
        self.assertFalse(duplicate)
        return run["id"]

    def test_fit_assessment_stops_before_drafting_and_turn_completion_is_not_workflow_completion(self):
        script = Script(fit_result(), notifications=[{"method": "turn/completed", "params": {"status": "completed"}}])
        controller, factory, root = self.make_controller([script])
        run_id = self.start_fit_run(controller)

        run = self.wait_status(controller, run_id, "awaiting_fit_approval")

        self.assertEqual(len(factory.turn_calls), 1)
        call = factory.turn_calls[0]
        scratch = Path(call["cwd"])
        self.assertNotEqual(scratch, root)
        self.assertNotIn(root, scratch.parents)
        self.assertEqual(call["sandbox_policy"], {
            "type": "workspaceWrite", "networkAccess": False, "writableRoots": [str(scratch)],
        })
        prompt = "\n".join(item.get("text", "") for item in call["inputs"])
        self.assertIn(str(root), prompt)
        self.assertIn("Temporary files for posting retrieval", prompt)
        self.assertIn("Do not edit or create project files", prompt)
        self.assertIn("job-application-assistant", [item.get("name") for item in factory.turn_calls[0]["inputs"]])
        self.assertFalse(run["drafting_turn_started"] if "drafting_turn_started" in run else False)
        self.assertNotEqual(run["status"], "completed")
        self.assertEqual(controller.get_assessment(run_id)["company"], "Example Employer")
        self.assertTrue(any(event["type"] == "codex_turn_completed" for event in run["events"]))
        self.assertNotIn("Role: Python Engineer", json.dumps(controller.ledger))

    def test_retrieval_cwd_override_is_used_once_and_does_not_change_later_turns(self):
        session = AppServerSession(Path("/project"), lambda _event: None, lambda _event: None)
        calls = []

        def request(method, params):
            self.assertEqual(method, "turn/start")
            calls.append(params)
            session._turn_events.put({"method": "turn/completed", "params": {"turn": {"id": "turn-1", "status": "completed"}}})
            return {"turn": {"id": "turn-1"}}

        session.request = request
        session.next_turn_cwd = Path("/tmp/retrieval")
        for _ in range(2):
            session.run_turn("thread-1", [], {"type": "readOnly"}, {}, 1, lambda _id: None)
        self.assertEqual([call["cwd"] for call in calls], ["/tmp/retrieval", "/project"])

    def test_failed_codex_turn_is_failed_and_keeps_a_bounded_diagnostic(self):
        controller, _, _ = self.make_controller([Script(status="failed")])
        run_id = self.start_fit_run(controller)

        run = self.wait_status(controller, run_id, "failed")

        self.assertEqual(run["diagnostics"], ['{"message": "synthetic fixture failure"}'])
        self.assertTrue(any(event["type"] == "failed" for event in run["events"]))

    def test_completed_turn_uses_final_agent_message_not_reviewer_commentary(self):
        result = _final_agent_message({"turn": {"items": [
            {"type": "agentMessage", "text": "review edit: old_string/new_string", "phase": "commentary"},
            {"type": "agentMessage", "text": "{\"workflow_state\":\"verified\"}", "phase": "final_answer"},
        ]}})
        self.assertEqual(result, '{"workflow_state":"verified"}')

    def test_completed_turn_supports_unphased_final_item_without_delta_concatenation(self):
        result = _final_agent_message({"turn": {"items": [
            {"type": "agentMessage", "text": "reviewer response"},
            {"type": "agentMessage", "text": "structured result"},
        ]}})
        self.assertEqual(result, "structured result")

    def test_approval_resumes_same_thread_exactly_once_and_is_idempotently_blocked(self):
        controller, factory, root = self.make_controller([Script(fit_result()), Script(draft_result()), Script(record_result())])
        run_id = self.start_fit_run(controller)
        self.wait_status(controller, run_id, "awaiting_fit_approval")

        controller.business_decision(run_id, "approve_drafting")
        with self.assertRaises(LookupError):
            controller.business_decision(run_id, "approve_drafting")
        run = self.wait_status(controller, run_id, "completed")

        self.assertEqual(len(factory.turn_calls), 3)
        self.assertEqual({call["thread_id"] for call in factory.turn_calls}, {"codex-thread-1"})
        self.assertEqual(factory.resumed_threads, ["codex-thread-1", "codex-thread-1"])
        drafting_roots = factory.turn_calls[1]["sandbox_policy"]["writableRoots"]
        self.assertFalse(any(path.endswith("job_search_tracker.csv") or "/documents/applications/" in path for path in drafting_roots))
        recording_roots = factory.turn_calls[2]["sandbox_policy"]["writableRoots"]
        self.assertIn(str(root), recording_roots)
        self.assertIn(str(root / "documents/applications/example_employer_ai_engineer"), recording_roots)
        self.assertTrue(all(Path(path).is_dir() for path in recording_roots))
        self.assertTrue(run["application_record_drafted"])
        self.assertTrue(run["verification_passed"])
        self.assertIn("Do not submit an application", factory.turn_calls[1]["inputs"][0]["text"])
        self.assertIn("Do not submit the application", factory.turn_calls[2]["inputs"][0]["text"])

    def test_skip_creates_no_documents_or_application_records(self):
        controller, factory, root = self.make_controller([Script(fit_result())])
        run_id = self.start_fit_run(controller)
        self.wait_status(controller, run_id, "awaiting_fit_approval")

        run = controller.business_decision(run_id, "skip")

        self.assertEqual(run["status"], "cancelled")
        self.assertEqual(len(factory.turn_calls), 1)
        self.assertFalse((root / "job_search_tracker.csv").exists())
        self.assertFalse((root / "cv").exists())
        self.assertFalse((root / "cover_letters").exists())
        self.assertFalse((root / "documents/applications").exists())

    def test_native_tool_approval_is_distinct_from_business_fit_approval(self):
        request_params = {"itemId": "item-1", "threadId": "codex-thread-1", "turnId": "turn-1", "command": ["python3", "-V"], "reason": "fixture"}
        script = Script(fit_result(), approval={"method": "item/commandExecution/requestApproval", "params": request_params}, blocking=True)
        controller, factory, _ = self.make_controller([script])
        run_id = self.start_fit_run(controller)
        waiting = self.wait_status(controller, run_id, "awaiting_tool_approval")
        pending = waiting["pending_native_approvals"][0]

        self.assertEqual(pending["method"], "item/commandExecution/requestApproval")
        self.assertEqual(pending["params"], request_params)
        with self.assertRaises(LookupError):
            controller.business_decision(run_id, "approve_drafting")
        controller.approve_native(run_id, pending["id"], "approve")
        waiting_fit = self.wait_status(controller, run_id, "awaiting_fit_approval")
        self.assertEqual(factory.sessions[0].responses[0]["result"], {"decision": "accept"})
        self.assertFalse(waiting_fit["pending_native_approvals"])
        with self.assertRaises(LookupError):
            controller.approve_native(run_id, pending["id"], "approve")
        self.assertEqual(len(factory.turn_calls), 1)

    def test_native_deny_response_uses_appserver_denial_shape(self):
        script = Script(fit_result(), approval={
            "method": "execCommandApproval",
            "params": {"callId": "call-1", "command": ["python3", "-V"], "conversationId": "codex-thread-1", "parsedCmd": [], "cwd": "/tmp"},
        }, blocking=True)
        controller, factory, _ = self.make_controller([script])
        run_id = self.start_fit_run(controller)
        pending = self.wait_status(controller, run_id, "awaiting_tool_approval")["pending_native_approvals"][0]

        controller.approve_native(run_id, pending["id"], "deny")
        self.wait_status(controller, run_id, "awaiting_fit_approval")

        denial = factory.sessions[0].responses[0]["result"]["decision"]
        self.assertEqual(denial["denied"]["rejection"], "Denied by the user in the AI Job Search approval UI.")

    def test_flagged_posting_waits_for_integrity_confirmation_before_fit_evaluation(self):
        def flagged_guard(text, python=None):
            result = clean_guard(text, python)
            result.update({
                "verdict": "posting_guard: warning",
                "verdict_line": "⚠ posting_guard: instruction-like text found",
                "instruction_like": ["ignore previous instructions"],
            })
            return result

        controller, factory, _ = self.make_controller([Script(fit_result())], guard=flagged_guard)
        run_id = self.start_fit_run(controller)
        waiting = self.wait_status(controller, run_id, "awaiting_posting_integrity_approval")

        self.assertEqual(factory.turn_calls, [])
        self.assertIn("instruction_like_lines", waiting["events"][-1]["data"]["counts"])
        controller.business_decision(run_id, "skip")
        self.assertEqual(factory.turn_calls, [])

    def test_only_one_workflow_runs_while_an_earlier_run_waits_for_fit_approval(self):
        first_script = Script(fit_result(), blocking=True)
        controller, factory, _ = self.make_controller([first_script, Script(fit_result())])
        first, _ = controller.create_run("First role", request_key="first")
        self.assertTrue(first_script.started.wait(2))
        second, duplicate = controller.create_run("Second role", request_key="second")
        self.assertFalse(duplicate)
        self.assertEqual(controller.get_run(second["id"])["status"], "queued")
        self.assertEqual(len(factory.turn_calls), 1)

        first_script.release.set()
        self.wait_status(controller, first["id"], "awaiting_fit_approval")
        controller.business_decision(first["id"], "skip")

        self.wait_status(controller, second["id"], "awaiting_fit_approval")
        self.assertEqual(len(factory.turn_calls), 2)

    def test_incomplete_fit_result_needs_attention_not_integrity_approval(self):
        incomplete = fit_result()
        incomplete["assessment_complete"] = False
        incomplete["summary"] = "The posting did not include enough information to complete the assessment."
        controller, factory, _ = self.make_controller([Script(incomplete)])
        run_id = self.start_fit_run(controller)

        run = self.wait_status(controller, run_id, "needs_attention")

        self.assertFalse(run["fit_approval_eligible"])
        self.assertIn("assessment_incomplete", run["fit_approval_blocked_reasons"])
        self.assertEqual(len(factory.turn_calls), 1)

    def test_url_retrieval_handoff_separates_network_fetch_from_offline_fit(self):
        posting = "Example Employer needs an AI Engineer."
        handoff = {"version": 1, "verdict": "posting_guard: clean", "verdict_line": "posting_guard: clean",
                   "findings": clean_guard(posting), "cleaned_text": posting,
                   "source_url": "https://jobs.example.invalid/role", "fetch_method": "fixture"}
        controller, factory, root = self.make_controller([
            Script({"retrieval_complete": True, "summary": "Saved checked posting"}, handoff=handoff),
            Script(fit_result()),
        ])
        run_id = self.start_fit_run(controller, handoff["source_url"])
        run = self.wait_status(controller, run_id, "awaiting_fit_approval")
        self.assertEqual(len(factory.turn_calls), 2)
        self.assertTrue(factory.turn_calls[0]["sandbox_policy"]["networkAccess"])
        self.assertFalse(factory.turn_calls[1]["sandbox_policy"]["networkAccess"])
        self.assertNotEqual(Path(factory.turn_calls[0]["cwd"]), root)
        self.assertIn(posting, factory.turn_calls[1]["inputs"][0]["text"])
        self.assertTrue(run["posting_handoff_reusable"])
        self.assertFalse(run.get("application_record_drafted", False))

    def test_url_retrieval_cannot_evaluate_without_a_guarded_handoff(self):
        controller, factory, _ = self.make_controller([
            Script({"retrieval_complete": False, "summary": "Posting unavailable"}),
        ])
        run_id = self.start_fit_run(controller, "https://jobs.example.invalid/unavailable")
        run = self.wait_status(controller, run_id, "failed")
        self.assertFalse(run["posting_handoff_available"])
        self.assertTrue(run["retry_fit_available"])
        self.assertEqual(len(factory.turn_calls), 1)
        self.assertIn("without a guarded posting handoff", run["events"][-1]["message"])

    def test_browser_event_stream_closure_does_not_cancel_running_workflow(self):
        script = Script(fit_result(), blocking=True)
        controller, factory, _ = self.make_controller([script])
        run_id = self.start_fit_run(controller)
        self.assertTrue(script.started.wait(2))
        server = WorkflowHTTPServer(("127.0.0.1", 0), controller)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        sock = socket.create_connection(server.server_address, timeout=2)
        sock.sendall(f"GET /runs/{run_id}/events HTTP/1.1\r\nHost: 127.0.0.1:{server.server_address[1]}\r\n\r\n".encode())
        self.assertIn(b"text/event-stream", sock.recv(4096))
        sock.close()

        self.assertEqual(controller.get_run(run_id)["status"], "running")
        self.assertEqual(factory.sessions[0].interrupts, [])
        script.release.set()
        self.wait_status(controller, run_id, "awaiting_fit_approval")

    def test_http_api_starts_run_and_accepts_business_approval_once(self):
        controller, _, _ = self.make_controller([Script(fit_result()), Script(draft_result()), Script(record_result())])
        server = WorkflowHTTPServer(("127.0.0.1", 0), controller)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        connection = http.client.HTTPConnection(*server.server_address, timeout=3)
        self.addCleanup(connection.close)

        connection.request("POST", "/runs", body=json.dumps({"posting": "Role: Python Engineer"}), headers={"Content-Type": "application/json", "Idempotency-Key": "http-run-1"})
        response = connection.getresponse()
        self.assertEqual(response.status, 202)
        run_id = json.loads(response.read())["run"]["id"]
        self.wait_status(controller, run_id, "awaiting_fit_approval")

        approval = json.dumps({"decision": "approve_drafting"})
        connection.request("POST", f"/runs/{run_id}/business-approval", body=approval, headers={"Content-Type": "application/json"})
        first = connection.getresponse()
        self.assertEqual(first.status, 200)
        first.read()
        self.wait_status(controller, run_id, "completed")

        connection.request("POST", f"/runs/{run_id}/business-approval", body=approval, headers={"Content-Type": "application/json"})
        duplicate = connection.getresponse()
        self.assertEqual(duplicate.status, 409)
        duplicate.read()

    def test_cancellation_interrupts_the_current_turn_id(self):
        script = Script(fit_result(), blocking=True)
        controller, factory, _ = self.make_controller([script])
        run_id = self.start_fit_run(controller)
        self.assertTrue(script.started.wait(2))

        controller.cancel(run_id)
        run = self.wait_status(controller, run_id, "cancelled")

        self.assertEqual(factory.sessions[0].interrupts, [("codex-thread-1", "turn-1")])
        self.assertFalse(run["application_record_drafted"] if "application_record_drafted" in run else False)
        self.assertEqual(len(factory.turn_calls), 1)

    def test_failed_review_or_pdf_validation_prevents_drafted_recording(self):
        for failed_check in ("independent_review_passed", "cv_pdf_compiled", "cover_letter_layout_passed", "retry_limits_respected"):
            with self.subTest(failed_check=failed_check):
                controller, factory, root = self.make_controller([Script(fit_result()), Script(draft_result(**{failed_check: False}))])
                run_id = self.start_fit_run(controller)
                self.wait_status(controller, run_id, "awaiting_fit_approval")
                controller.business_decision(run_id, "approve_drafting")
                run = self.wait_status(controller, run_id, "failed" if failed_check in {"independent_review_passed", "cv_pdf_compiled"} else "needs_attention")
                self.assertFalse(run.get("application_record_drafted", False))
                self.assertFalse(run.get("record_turn_started", False))
                self.assertEqual(len(factory.turn_calls), 2)
                self.assertFalse((root / "job_search_tracker.csv").exists())
                controller.shutdown()

    def test_continue_recording_reuses_verified_drafts_and_the_original_record_step(self):
        stopped = record_result(recording_state="needs_attention", application_record_drafted=False, posting_archive_status="not_written", summary="Tracker could not be opened: Not a directory.")
        continuation = Script(record_result(), blocking=True)
        controller, factory, root = self.make_controller([Script(fit_result()), Script(draft_result()), Script(stopped), continuation])
        run_id = self.start_fit_run(controller)
        self.wait_status(controller, run_id, "awaiting_fit_approval")
        controller.business_decision(run_id, "approve_drafting")
        run = self.wait_status(controller, run_id, "needs_attention")
        controller.workers[run_id].join(timeout=1)
        self.assertEqual(run["result_summary"], stopped["summary"])
        self.assertTrue(run["recording_continuation_available"])
        controller.continue_recording(run_id)
        self.assertTrue(continuation.started.wait(timeout=1))
        with self.assertRaises(LookupError):
            controller.continue_recording(run_id)
        self.assertEqual(factory.turn_calls[3]["inputs"], factory.turn_calls[2]["inputs"])
        self.assertEqual(factory.turn_calls[3]["thread_id"], factory.turn_calls[2]["thread_id"])
        self.assertIn("at Step 6b only", factory.turn_calls[3]["inputs"][0]["text"])
        continuation.release.set()
        run = self.wait_status(controller, run_id, "completed")
        self.assertTrue(run["application_record_drafted"])
        self.assertFalse(run["recording_continuation_available"])
        self.assertEqual(len(factory.turn_calls), 4)

    def test_continue_recording_requires_saved_verification_and_an_idle_controller(self):
        stopped = record_result(recording_state="needs_attention", application_record_drafted=False, posting_archive_status="not_written")
        controller, factory, root = self.make_controller([Script(fit_result()), Script(draft_result()), Script(stopped)])
        run_id = self.start_fit_run(controller)
        self.wait_status(controller, run_id, "awaiting_fit_approval")
        with self.assertRaises(LookupError):
            controller.continue_recording(run_id)
        controller.business_decision(run_id, "approve_drafting")
        run = self.wait_status(controller, run_id, "needs_attention")
        controller.workers[run_id].join(timeout=1)
        with controller.lock:
            controller.ledger["runs"]["other"] = {"status": "running"}
            controller.ledger["active_run_id"] = "other"
        with self.assertRaisesRegex(LookupError, "active workflow"):
            controller.continue_recording(run_id)
        with controller.lock:
            controller.ledger["active_run_id"] = None
            del controller.ledger["runs"]["other"]
        Path(run["draft_result_file"]).write_text(json.dumps(draft_result(cv_layout_passed=False)))
        with self.assertRaisesRegex(LookupError, "saved document validation"):
            controller.continue_recording(run_id)
        self.assertEqual(len(factory.turn_calls), 3)

    def test_repair_resumes_approved_drafts_and_records_only_after_validation(self):
        failed = draft_result(cv_layout_passed=False)
        repair = Script(draft_result(), blocking=True)
        controller, factory, root = self.make_controller([Script(fit_result()), Script(failed), repair, Script(record_result())])
        run_id = self.start_fit_run(controller)
        self.wait_status(controller, run_id, "awaiting_fit_approval")
        controller.business_decision(run_id, "approve_drafting")
        run = self.wait_status(controller, run_id, "needs_attention")
        controller.workers[run_id].join(timeout=1)
        self.assertTrue(run["draft_repair_available"])
        controller.repair_drafts(run_id)
        self.assertTrue(repair.started.wait(timeout=1))
        self.assertFalse(controller.get_run(run_id).get("application_record_drafted", False))
        with self.assertRaises(LookupError):
            controller.repair_drafts(run_id)
        prompt = factory.turn_calls[2]["inputs"][0]["text"]
        self.assertIn("Reuse the existing drafts", prompt)
        self.assertIn(f"workflow_runs/{run_id}/repair-1", prompt)
        self.assertNotIn(str(root / "job_search_tracker.csv"), factory.turn_calls[2]["sandbox_policy"]["writableRoots"])
        repair.release.set()
        run = self.wait_status(controller, run_id, "completed")
        self.assertEqual(len(factory.turn_calls), 4)
        self.assertEqual(run["draft_repair_count"], 1)
        self.assertTrue(run["application_record_drafted"])
        previous = json.loads((root / f"workflow_runs/appserver_runs/{run_id}/draft_verification_before_repair.json").read_text())
        self.assertFalse(previous["checks"]["cv_layout_passed"])

    def test_failed_repair_cannot_record_or_repeat_and_active_work_blocks_repair(self):
        failure = draft_result(cv_layout_passed=False)
        controller, factory, root = self.make_controller([Script(fit_result()), Script(failure), Script(failure)])
        run_id = self.start_fit_run(controller)
        self.wait_status(controller, run_id, "awaiting_fit_approval")
        controller.business_decision(run_id, "approve_drafting")
        self.wait_status(controller, run_id, "needs_attention")
        controller.workers[run_id].join(timeout=1)
        with controller.lock:
            controller.ledger["runs"]["other"] = {"status": "running"}
            controller.ledger["active_run_id"] = "other"
        with self.assertRaisesRegex(LookupError, "active workflow"):
            controller.repair_drafts(run_id)
        with controller.lock:
            controller.ledger["active_run_id"] = None
            del controller.ledger["runs"]["other"]
        controller.repair_drafts(run_id)
        run = self.wait_status(controller, run_id, "needs_attention")
        self.assertFalse(run["draft_repair_available"])
        self.assertFalse(run.get("application_record_drafted", False))
        with self.assertRaisesRegex(LookupError, "repair attempt has been used"):
            controller.repair_drafts(run_id)
        self.assertEqual(len(factory.turn_calls), 3)

    def test_repair_cannot_bypass_exhausted_limits_or_early_recording(self):
        for check in ("workflow_budgets_respected", "retry_limits_respected"):
            controller, factory, root = self.make_controller([Script(fit_result()), Script(draft_result(**{check: False}))])
            run_id = self.start_fit_run(controller)
            self.wait_status(controller, run_id, "awaiting_fit_approval")
            controller.business_decision(run_id, "approve_drafting")
            run = self.wait_status(controller, run_id, "needs_attention")
            self.assertFalse(run["draft_repair_available"])
            with self.assertRaisesRegex(LookupError, "workflow limit"):
                controller.repair_drafts(run_id)
            self.assertEqual(len(factory.turn_calls), 2)

    def test_saved_absolute_artifacts_are_recovered_without_exposing_external_paths(self):
        controller, factory, root = self.make_controller([Script(fit_result())])
        run_id = self.start_fit_run(controller)
        self.wait_status(controller, run_id, "awaiting_fit_approval")
        (root / "cv").mkdir()
        (root / "cv/outside.pdf").symlink_to("/tmp/outside.pdf")
        report = draft_result()
        report["artifacts"] = [str(root / "cv/draft.pdf"), "cover_letters/draft.pdf", "/etc/passwd", "../secret.pdf", "cv/outside.pdf"]
        with controller.lock:
            run = controller.ledger["runs"][run_id]
            Path(run["draft_result_file"]).write_text(json.dumps(report))
            run["result_artifacts"] = []
        self.assertEqual(controller.get_run(run_id)["result_artifacts"], ["cv/draft.pdf", "cover_letters/draft.pdf"])

    def test_restart_recovery_never_assumes_pending_native_approval(self):
        script = Script(fit_result(), approval={"method": "item/commandExecution/requestApproval", "params": {"itemId": "item-r", "threadId": "codex-thread-1", "turnId": "turn-1", "command": ["python3", "-V"]}}, blocking=True)
        controller, factory, root = self.make_controller([script])
        run_id = self.start_fit_run(controller)
        self.wait_status(controller, run_id, "awaiting_tool_approval")
        pending = controller.get_run(run_id)["pending_native_approvals"]
        queued_run, duplicate = controller.create_run("Role: queued fictional run", request_key="queued-request")
        self.assertFalse(duplicate)
        self.assertEqual(queued_run["status"], "queued")
        controller.shutdown()

        # Recreate the persisted crash boundary: the request was outstanding,
        # and no user decision had been received.
        ledger_path = root / "workflow_runs/appserver_ledger.json"
        ledger = json.loads(ledger_path.read_text())
        ledger["runs"][run_id]["status"] = "awaiting_tool_approval"
        ledger["runs"][run_id]["pending_native_approvals"] = pending
        ledger["active_run_id"] = run_id
        ledger_path.write_text(json.dumps(ledger))

        restarted_factory = FakeFactory([])
        restarted = WorkflowController(
            root / "workflow_runs/appserver_ledger.json", root / "workflow_runs/appserver_runs",
            project_root=root, appserver_factory=restarted_factory, posting_guard=clean_guard,
        )
        self.addCleanup(restarted.shutdown)

        run = restarted.get_run(run_id)
        self.assertEqual(run["status"], "interrupted")
        self.assertFalse(run["pending_native_approvals"])
        self.assertEqual(restarted_factory.turn_calls, [])
        self.assertEqual(restarted_factory.sessions, [])
        self.assertIn("no approval was inferred", run["interruption_reason"])
        queued_recovered = restarted.get_run(queued_run["id"])
        self.assertEqual(queued_recovered["status"], "interrupted")
        self.assertIn("not automatically resumed", queued_recovered["interruption_reason"])
        self.assertEqual(restarted_factory.turn_calls, [])

        # An orderly shutdown can persist `interrupted` before the next service
        # start while stale native requests remain in an older ledger record.
        ledger = json.loads(ledger_path.read_text())
        ledger["runs"][run_id]["status"] = "interrupted"
        ledger["runs"][run_id]["pending_native_approvals"] = pending
        ledger["runs"][run_id]["pending_user_inputs"] = [{"id": "stale-input"}]
        ledger["active_run_id"] = None
        ledger_path.write_text(json.dumps(ledger))

        final_factory = FakeFactory([])
        final_recovery = WorkflowController(
            ledger_path, root / "workflow_runs/appserver_runs", project_root=root,
            appserver_factory=final_factory, posting_guard=clean_guard,
        )
        self.addCleanup(final_recovery.shutdown)
        recovered = final_recovery.get_run(run_id)
        self.assertEqual(recovered["status"], "interrupted")
        self.assertFalse(recovered["pending_native_approvals"])
        self.assertFalse(recovered["pending_user_inputs"])
        with self.assertRaises(LookupError):
            final_recovery.approve_native(run_id, pending[0]["id"], "approve")
        self.assertEqual(final_factory.turn_calls, [])

    def test_hard_eligibility_failure_cannot_be_approved_for_drafting(self):
        controller, factory, _ = self.make_controller([Script(fit_result(eligibility="FAIL"))])
        run_id = self.start_fit_run(controller)
        run = self.wait_status(controller, run_id, "awaiting_fit_approval")

        self.assertFalse(run["fit_approval_eligible"])
        with self.assertRaises(PermissionError):
            controller.business_decision(run_id, "approve_drafting")
        self.assertEqual(len(factory.turn_calls), 1)

    def test_duplicate_run_request_key_does_not_start_another_workflow(self):
        script = Script(fit_result(), blocking=True)
        controller, factory, _ = self.make_controller([script])
        first, duplicate = controller.create_run("Role: Python Engineer", request_key="same-click")
        self.assertFalse(duplicate)
        self.assertTrue(script.started.wait(2))

        second, duplicate = controller.create_run("Role: Python Engineer", request_key="same-click")

        self.assertTrue(duplicate)
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(factory.turn_calls), 1)
        with self.assertRaises(ValueError):
            controller.create_run("Different role", request_key="same-click")

    def test_unsupported_and_external_submission_approvals_fail_closed(self):
        fit_write = Script(fit_result(), approval={
            "method": "item/fileChange/requestApproval",
            "params": {"grantRoot": "/tmp/cv", "itemId": "file-1", "threadId": "codex-thread-1", "turnId": "turn-1"},
        }, blocking=True)
        fit_controller, fit_factory, _ = self.make_controller([fit_write])
        fit_run = self.start_fit_run(fit_controller)
        self.wait_status(fit_controller, fit_run, "awaiting_fit_approval")
        self.assertEqual(fit_factory.sessions[0].responses[0]["result"], {"decision": "decline"})

        operation = {"method": "item/commandExecution/requestApproval", "params": {"command": ["curl", "-X", "POST", "https://employer.example/apply"]}}
        self.assertTrue(approval_operation_forbidden(operation))
        self.assertTrue(approval_operation_forbidden({"method": "item/tool/call", "params": {"command": "send application to employer"}}))
        self.assertFalse(approval_operation_forbidden({"method": "item/commandExecution/requestApproval", "params": {"command": ["python3", "tools/verify_pdf.py"]}}))

        controller, factory, _ = self.make_controller([Script(fit_result(), approval=operation, blocking=True)])
        run_id = self.start_fit_run(controller)
        self.wait_status(controller, run_id, "awaiting_fit_approval")
        session = factory.sessions[0]
        self.assertEqual(session.responses[0]["result"], {"decision": "decline"})
        self.assertFalse(controller.get_run(run_id)["pending_native_approvals"])

        # A protocol request with no known response type is rejected instead of
        # being guessed or approved, even if its ID looks plausible.
        controller2, factory2, _ = self.make_controller([Script(fit_result(), approval={"method": "item/permissions/requestApproval", "params": {"write": ["/tmp"]}}, blocking=True)])
        run2_id = self.start_fit_run(controller2)
        self.wait_status(controller2, run2_id, "failed")
        self.assertEqual(factory2.sessions[0].responses[0]["error"]["code"], -32601)
        self.assertTrue(any(event["type"] == "unsupported_appserver_request" for event in controller2.get_run(run2_id)["events"]))

    def test_whitelisted_action_invokes_existing_skill_with_scoped_sandbox(self):
        controller, factory, root = self.make_controller([Script(generic_action_result(new_vacancies=3))])
        run, duplicate = controller.create_action_run("find_jobs", {"focus": "data engineering", "location": "Birmingham"}, "find-1")
        self.assertFalse(duplicate)
        completed = self.wait_status(controller, run["id"], "completed")
        call = factory.turn_calls[0]
        skill_input = next(item for item in call["inputs"] if item.get("type") == "skill")
        self.assertEqual(skill_input["name"], "job-scraper")
        self.assertTrue(skill_input["path"].startswith(str(root)))
        self.assertEqual(call["sandbox_policy"]["type"], "workspaceWrite")
        self.assertTrue(call["sandbox_policy"]["networkAccess"])
        roots = call["sandbox_policy"]["writableRoots"]
        self.assertIn(str(root / "job_scraper"), roots)
        self.assertNotIn(str(root / "job_scraper/seen_jobs.json"), roots)
        self.assertTrue(all("job_search_tracker.csv" not in item for item in roots))
        self.assertEqual(completed["new_vacancies"], 3)
        duplicate_run, is_duplicate = controller.create_action_run("find_jobs", {"focus": "data engineering", "location": "Birmingham"}, "find-1")
        self.assertTrue(is_duplicate)
        self.assertEqual(duplicate_run["id"], run["id"])
        with self.assertRaises(ValueError):
            controller.create_action_run("free_form", {"prompt": "run shell"})
        with self.assertRaises(ValueError):
            controller.create_action_run("rank_jobs", {"focus": "", "limit": 50})

    def test_record_outcome_requires_versioned_business_approval_and_narrow_write_scope(self):
        controller, factory, root = self.make_controller([Script({
            "workflow_verified": True, "summary": "Outcome proposal ready.", "company": "Example Co", "role": "Engineer",
            "current_status": "drafted", "proposed_status": "interview", "date": "2026-01-02",
            "tracker_note": "interview scheduled", "archive_changes": ["mark interview stage"],
            "approval_required": True, "write_started": False,
        }), Script({
            "workflow_state": "completed", "tracker_updated": True, "archive_updated": True,
            "tracker_status": "interview", "summary": "Outcome recorded.", "submitted": False, "employer_contacted": False,
        })])
        (root / "job_search_tracker.csv").write_text(
            "date,company,role,status\n2025-12-20,Example Co,Engineer,drafted\n", encoding="utf-8")
        arguments = {
            "application": {"application_id": "application:1", "company": "Example Co", "role": "Engineer",
                             "current_status": "drafted", "tracker_row": 1, "archive_folder": "example_co_engineer", "vacancy_id": "vac-1"},
            "details": {"status": "interview", "date": "2026-01-02", "stage": "phone", "notes": "Interview scheduled."},
        }
        run, _ = controller.create_action_run("record_outcome", arguments)
        waiting = self.wait_status(controller, run["id"], "awaiting_outcome_approval")
        self.assertEqual(len(factory.turn_calls), 1)
        self.assertEqual(factory.turn_calls[0]["sandbox_policy"], {"type": "readOnly", "networkAccess": False})
        version = waiting["outcome_proposal_version"]
        with self.assertRaises(LookupError):
            controller.outcome_decision(run["id"], "application:2", version, "approve")
        with self.assertRaises(LookupError):
            controller.outcome_decision(run["id"], "application:1", "stale", "approve")
        controller._outcome_records_match_workspace = lambda _args: True
        controller.outcome_decision(run["id"], "application:1", version, "approve")
        completed = self.wait_status(controller, run["id"], "completed")
        self.assertEqual(completed["application_id"], "application:1")
        write_call = factory.turn_calls[1]
        roots = write_call["sandbox_policy"]["writableRoots"]
        self.assertIn(str(root / "job_search_tracker.csv"), roots)
        self.assertIn(str(root / "documents/applications/example_co_engineer"), roots)
        self.assertNotIn(str(root / "documents/applications"), roots)
        with self.assertRaises(LookupError):
            controller.outcome_decision(run["id"], "application:1", version, "approve")


if __name__ == "__main__":
    unittest.main()
