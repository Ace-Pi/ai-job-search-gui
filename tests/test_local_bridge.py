import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import tools.local_bridge as local_bridge
import tools.frontend_runtime as frontend_runtime
from tools.start_local_frontend import _build_config
from tools.local_bridge import (
    DEMO_ROOT,
    DataStore,
    ThreadingHTTPServer,
    _match_vacancy,
    _safe_path,
    make_handler,
    resolve_root,
)


class LocalBridgeTests(unittest.TestCase):
    def temp_root(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        (root / "job_scraper").mkdir()
        (root / "documents" / "applications").mkdir(parents=True)
        (root / "cv").mkdir()
        (root / "cover_letters").mkdir()
        (root / "job_search_tracker.csv").write_text(
            "date,company,sector,role,role_type,channel,status,contact_person,fit_rating,notes,cv_file,cover_letter_file,source\n"
            "2026-01-01,Example Co,Technology,Engineer,Full-time,portal,applied,,,,,,\n",
            encoding="utf-8",
        )
        (root / "job_scraper" / "seen_jobs.json").write_text(json.dumps({"seen": {}}), encoding="utf-8")
        return root

    def start_server(self, root, mode, *, workspace_environment=None, controller=None, action_token=None):
        store = DataStore(root, mode, workspace_environment=workspace_environment)
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(
            store, Path(__file__).resolve().parents[1] / "web" / "dist",
            controller=controller, action_token=action_token,
        ))
        port = server.server_address[1]
        origin = f"http://127.0.0.1:{port}"
        server.allowed_origins = {origin}
        server.instance_id = store.instance_id
        server.mode_token = "fictional-mode-token"
        server.runtime_config_path = None
        server.runtime_config = None
        server.live_workspace_configured = False
        server.live_setup_complete = False
        server.startup_warning = ""
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        return server, store, origin

    def request(self, port, method, route, *, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        request_headers = {"Host": f"127.0.0.1:{port}"}
        request_headers.update(headers or {})
        encoded = json.dumps(body).encode("utf-8") if body is not None else None
        connection.request(method, route, body=encoded, headers=request_headers)
        response = connection.getresponse()
        payload = response.read()
        status = response.status
        response_headers = dict(response.getheaders())
        connection.close()
        return status, payload, response_headers

    def test_reject_restore_preserves_saved_entry_and_demo_is_read_only(self):
        root = self.temp_root()
        path = root / "job_scraper/seen_jobs.json"
        original = {"seen": {"example:1": {"status": "ranked", "rank_score": 75, "title": "Engineer"}}}
        path.write_text(json.dumps(original))
        store = DataStore(root, "live")
        store.set_vacancy_disposition("example:1", "reject")
        rejected = json.loads(path.read_text())["seen"]["example:1"]
        self.assertEqual(rejected["status"], "rejected")
        self.assertEqual(rejected["rank_score"], 75)
        store.set_vacancy_disposition("example:1", "restore")
        self.assertEqual(json.loads(path.read_text()), original)
        before = path.read_bytes()
        with self.assertRaises(PermissionError):
            DataStore(root, "demo").set_vacancy_disposition("example:1", "reject")
        self.assertEqual(path.read_bytes(), before)

    def test_vacancy_update_requires_current_token_origin_and_instance(self):
        root = self.temp_root()
        path = root / "job_scraper/seen_jobs.json"
        path.write_text(json.dumps({"seen": {"example:1": {"status": "new"}}}))
        server, store, origin = self.start_server(root, "live")
        server.data_write_token = "fictional-data-token"
        route = "/api/jobs/example%3A1/disposition"
        headers = {"Origin": origin, "Content-Type": "application/json", "X-Bridge-Instance": store.instance_id}
        body = {"disposition": "reject"}
        port = server.server_address[1]
        self.assertEqual(self.request(port, "POST", route, body=body, headers=headers)[0], 403)
        headers["X-Data-Token"] = server.data_write_token
        self.assertEqual(self.request(port, "POST", route, body=body, headers={**headers, "Origin": "https://example.invalid"})[0], 403)
        self.assertEqual(self.request(port, "POST", route, body=body, headers={**headers, "X-Bridge-Instance": "stale"})[0], 409)
        self.assertEqual(self.request(port, "POST", route, body=body, headers=headers)[0], 200)
        self.assertEqual(json.loads(path.read_text())["seen"]["example:1"]["status"], "rejected")

    def test_demo_root_is_pinned_and_live_root_must_be_outside_demo(self):
        self.assertEqual(resolve_root("demo", "/definitely/not/the/demo/root"), DEMO_ROOT.resolve())
        with self.assertRaises(ValueError):
            resolve_root("live", str(DEMO_ROOT))
        with tempfile.TemporaryDirectory() as tmp:
            fake_demo = Path(tmp) / "demo-fixtures"
            fake_demo.symlink_to(Path(tmp), target_is_directory=True)
            with patch.object(local_bridge, "DEMO_ROOT", fake_demo):
                with self.assertRaises(ValueError):
                    resolve_root("demo", None)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(resolve_root("live", tmp), Path(tmp).resolve())

    def test_safe_path_rejects_traversal_and_symlink_escape(self):
        root = self.temp_root()
        outside_dir = tempfile.TemporaryDirectory()
        self.addCleanup(outside_dir.cleanup)
        outside = Path(outside_dir.name) / "secret.txt"
        outside.write_text("private", encoding="utf-8")
        (root / "documents" / "applications" / "escape.txt").symlink_to(outside)
        self.assertIsNone(_safe_path(root, "../private.txt", ("documents/applications",)))
        self.assertIsNone(_safe_path(root, "./documents/applications/escape.txt", ("documents/applications",)))
        self.assertIsNone(_safe_path(root, "documents/applications/escape.txt", ("documents/applications",)))

    def test_ambiguous_company_role_is_not_linked(self):
        row = {"company": "Example Co", "role": "Engineer", "source": ""}
        duplicates = [
            {"company": "Example Co", "title": "Engineer", "url": "https://example.invalid/1", "vacancy_id": "v1"},
            {"company": "Example Co", "title": "Engineer", "url": "https://example.invalid/2", "vacancy_id": "v2"},
        ]
        self.assertIsNone(_match_vacancy(row, duplicates))

    def test_snapshot_distinguishes_vacancy_and_application_ids_and_missing_files(self):
        root = self.temp_root()
        (root / "job_search_tracker.csv").write_text(
            "date,company,sector,role,role_type,channel,status,fit_rating,cv_file,cover_letter_file,source\n"
            "2026-01-01,Example Co,Technology,Engineer,Full-time,portal,applied,72,cv/missing.tex,cover_letters/missing.tex,https://example.invalid/jobs/700001\n",
            encoding="utf-8",
        )
        (root / "job_scraper" / "seen_jobs.json").write_text(json.dumps({"seen": {
            "example_engineer": {"id": "700001", "company": "Example Co", "title": "Engineer", "url": "https://example.invalid/jobs/700001", "status": "ranked", "rank_score": 72}
        }}), encoding="utf-8")
        data = DataStore(root, "live").snapshot()
        app = data["applications"][0]
        job = data["jobs"][0]
        self.assertEqual(app["application_id"], "application:1")
        self.assertEqual(app["vacancy_id"], "700001")
        self.assertNotEqual(app["application_id"], app["vacancy_id"])
        self.assertEqual(job["application_ids"], ["application:1"])
        self.assertEqual([item["state"] for item in app["missing_documents"]], ["missing", "missing"])

    def test_demo_snapshot_cannot_read_outside_pinned_demo_root(self):
        private_dir = tempfile.TemporaryDirectory()
        self.addCleanup(private_dir.cleanup)
        private = Path(private_dir.name)
        (private / "private-marker.txt").write_text("DO NOT EXPOSE", encoding="utf-8")
        root = resolve_root("demo", str(private))
        data = DataStore(root, "demo").snapshot()
        self.assertEqual(root, DEMO_ROOT.resolve())
        self.assertNotIn("DO NOT EXPOSE", json.dumps(data))
        document_ids = [doc["id"] for doc in data["documents"]]
        self.assertEqual(len(document_ids), len(set(document_ids)))
        self.assertFalse(any(doc["kind"] == "independent_review" for doc in data["documents"]))

    def test_symlinked_tracker_is_not_read(self):
        root = self.temp_root()
        private_dir = tempfile.TemporaryDirectory()
        self.addCleanup(private_dir.cleanup)
        private_tracker = Path(private_dir.name) / "tracker.csv"
        private_tracker.write_text("date,company,role,status\n2026-01-01,Private Co,Private Role,applied\n", encoding="utf-8")
        (root / "job_search_tracker.csv").unlink()
        (root / "job_search_tracker.csv").symlink_to(private_tracker)
        data = DataStore(root, "live").snapshot()
        self.assertEqual(data["applications"], [])
        self.assertTrue(any("tracker is not available" in warning for warning in data["warnings"]))

    def test_fictional_demo_pdf_fixtures_are_discovered_with_pdf_metadata(self):
        server, store, _origin = self.start_server(DEMO_ROOT, "demo")
        port = server.server_address[1]
        snapshot = store.snapshot()
        self.assertEqual(len(snapshot["applications"]), 3)
        pdfs = [document for document in snapshot["documents"] if document["extension"] == ".pdf"]
        self.assertEqual(len(pdfs), 6)
        for document in pdfs:
            path = store._safe_document_path(document["path"])
            self.assertIsNotNone(path)
            self.assertTrue(path.name.endswith(".pdf.fixture"))
            self.assertTrue(path.stat().st_mode & 0o444)
            metadata, content = store.document_bytes(document["id"])
            self.assertEqual(metadata["extension"], ".pdf")
            self.assertTrue(content.startswith(b"%PDF-"))
        status, body, headers = self.request(
            port,
            "GET",
            f"/api/documents/{pdfs[0]['id']}/content",
            headers={"X-Bridge-Instance": store.instance_id},
        )
        self.assertEqual(status, 200)
        self.assertTrue(body.startswith(b"%PDF-"))
        self.assertEqual(headers.get("Content-Type"), "application/pdf")
        self.assertIn("inline", headers.get("Content-Disposition", ""))
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")

    def test_demo_dashboard_uses_fictional_vacancies_and_applications(self):
        snapshot = DataStore(DEMO_ROOT, "demo").snapshot()
        self.assertGreater(len(snapshot["jobs"]), 0)
        self.assertEqual({app["company"] for app in snapshot["applications"]}, {
            "Orbit Works", "Brightfield Health", "Cedar & Sage",
        })
        self.assertGreater(len(snapshot["documents"]), 0)
        self.assertTrue(all(".invalid/" in job["url"] for job in snapshot["jobs"]))

    def test_api_serves_pdf_and_source_inline_but_has_no_write_or_arbitrary_path_route(self):
        root = self.temp_root()
        (root / "cv" / "sample.tex").write_text("% fictional source", encoding="utf-8")
        (root / "job_search_tracker.csv").write_text(
            "date,company,role,status,cv_file\n2026-01-01,Example Co,Engineer,applied,cv/sample.tex\n",
            encoding="utf-8",
        )
        (root / "cv" / "sample.pdf").write_bytes(b"%PDF-1.4 demo fixture")
        store = DataStore(root, "live")
        project_build = Path(__file__).resolve().parents[1] / "web" / "dist"
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store, project_build))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        port = server.server_address[1]
        data = store.snapshot()
        pdf = next(doc for doc in data["documents"] if doc["extension"] == ".pdf")
        source = next(doc for doc in data["documents"] if doc["extension"] == ".tex")

        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        instance_headers = {"Host": f"127.0.0.1:{port}", "X-Bridge-Instance": store.instance_id}
        connection.request("GET", f"/api/documents/{pdf['id']}/content", headers=instance_headers)
        response = connection.getresponse()
        self.assertEqual(response.status, 200)
        self.assertEqual(response.getheader("Content-Type"), "application/pdf")
        self.assertIn("inline", response.getheader("Content-Disposition"))
        self.assertEqual(response.getheader("Content-Security-Policy"), "frame-ancestors 'self'")
        self.assertEqual(response.getheader("X-Content-Type-Options"), "nosniff")
        response.read()
        connection.close()

        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        connection.request("GET", f"/api/documents/{source['id']}/content", headers=instance_headers)
        response = connection.getresponse()
        self.assertEqual(response.status, 200)
        self.assertIn("text/plain", response.getheader("Content-Type"))
        self.assertIn("inline", response.getheader("Content-Disposition"))
        self.assertIn(b"fictional source", response.read())
        connection.close()

        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        connection.request("GET", "/api/files/etc/passwd", headers=instance_headers)
        self.assertEqual(connection.getresponse().status, 404)
        connection.close()

        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        connection.request("POST", "/api/data", body=b"{}", headers=instance_headers)
        self.assertEqual(connection.getresponse().status, 405)
        connection.close()

    def test_unrecorded_workflow_drafts_are_previewable_without_becoming_applications(self):
        root = self.temp_root()
        report = root / "workflow_runs/appserver_runs/fictional-run/draft_verification.json"
        report.parent.mkdir(parents=True)
        (root / "cv/main_draft.tex").write_text("Fictional CV")
        (root / "cv/main_draft.pdf").write_bytes(b"%PDF-fictional")
        (root / "cover_letters/cover_draft.pdf").write_bytes(b"%PDF-fictional")
        (root / "cv/outside.pdf").symlink_to("/etc/passwd")
        report.write_text(json.dumps({"artifacts": [str(root / "cv/main_draft.tex"), "cover_letters/cover_draft.pdf", "/etc/passwd", "../private.pdf", "cv/outside.pdf"]}))
        store = DataStore(root, "live")
        snapshot = store.snapshot()
        drafts = [doc for doc in snapshot["documents"] if "draft" in doc["path"]]
        self.assertEqual({doc["path"] for doc in drafts}, {"cv/main_draft.tex", "cv/main_draft.pdf", "cover_letters/cover_draft.pdf"})
        self.assertTrue(all(doc["application_ids"] == [] for doc in drafts))
        self.assertEqual(len(snapshot["applications"]), 1)
        for doc in drafts:
            self.assertIsNotNone(store.document_bytes(doc["id"]))

    def test_workflow_api_requires_live_mode_origin_and_action_token(self):
        class FakeController:
            def list_runs(self):
                return []

            def repair_drafts(self, run_id):
                return {"id": run_id, "status": "running", "phase": "drafting"}

            def continue_recording(self, run_id):
                return {"id": run_id, "status": "running", "phase": "recording"}

        token = "fictional-test-action-token"
        root = self.temp_root()
        live_store = DataStore(root, "live")
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(live_store, Path(__file__).resolve().parents[1] / "web" / "dist", controller=FakeController(), action_token=token))
        port = server.server_address[1]
        origin = f"http://127.0.0.1:{port}"
        server.allowed_origins = {origin}
        server.instance_id = live_store.instance_id
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)

        def post(payload, *, origin_header=origin, action_token=token, path="/api/workflows/runs"):
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            headers = {"Host": f"127.0.0.1:{port}", "Origin": origin_header, "Content-Type": "application/json", "X-Bridge-Instance": live_store.instance_id}
            if action_token:
                headers["X-Action-Token"] = action_token
            connection.request("POST", path, body=json.dumps(payload), headers=headers)
            response = connection.getresponse()
            body = response.read()
            connection.close()
            return response.status, body

        status, body = post({"action": "run_command", "inputs": {}})
        self.assertEqual(status, 400)
        self.assertIn(b"Action is not available", body)
        self.assertEqual(post({"action": "find_jobs", "inputs": {"focus": "", "location": ""}}, action_token="")[0], 403)
        self.assertEqual(post({"action": "find_jobs", "inputs": {"focus": "", "location": ""}}, origin_header="https://attacker.invalid")[0], 403)
        repair_path = "/api/workflows/runs/00000000-0000-4000-8000-000000000000/repair-drafts"
        self.assertEqual(post({}, path=repair_path, action_token="")[0], 403)
        self.assertEqual(post({}, path=repair_path, origin_header="https://attacker.invalid")[0], 403)
        self.assertEqual(post({"command": "ignored"}, path=repair_path)[0], 400)
        status, body = post({}, path=repair_path)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["run"]["phase"], "drafting")
        record_path = "/api/workflows/runs/00000000-0000-4000-8000-000000000000/continue-recording"
        self.assertEqual(post({}, path=record_path, action_token="")[0], 403)
        self.assertEqual(post({}, path=record_path, origin_header="https://attacker.invalid")[0], 403)
        self.assertEqual(post({"command": "ignored"}, path=record_path)[0], 400)
        status, body = post({}, path=record_path)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["run"]["phase"], "recording")

        demo_store = DataStore(DEMO_ROOT, "demo")
        demo_server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(demo_store, Path(__file__).resolve().parents[1] / "web" / "dist", controller=FakeController(), action_token=token))
        demo_port = demo_server.server_address[1]
        demo_origin = f"http://127.0.0.1:{demo_port}"
        demo_server.allowed_origins = {demo_origin}
        demo_server.instance_id = demo_store.instance_id
        demo_thread = threading.Thread(target=demo_server.serve_forever, daemon=True)
        demo_thread.start()
        self.addCleanup(demo_server.server_close)
        self.addCleanup(demo_thread.join, 2)
        self.addCleanup(demo_server.shutdown)
        connection = http.client.HTTPConnection("127.0.0.1", demo_port, timeout=2)
        connection.request("POST", "/api/workflows/runs", body=json.dumps({"action": "find_jobs", "inputs": {"focus": "", "location": ""}}), headers={"Host": f"127.0.0.1:{demo_port}", "Origin": demo_origin, "X-Bridge-Instance": demo_store.instance_id, "X-Action-Token": token, "Content-Type": "application/json"})
        self.assertEqual(connection.getresponse().status, 403)
        connection.close()

    def test_prepare_application_uses_saved_posting_text_before_unreachable_url(self):
        class CaptureController:
            def __init__(self):
                self.received = None

            def create_run(self, posting, request_key=None, *, vacancy_id=None):
                self.received = (posting, request_key, vacancy_id)
                return {"id": "fictional-run", "action": "prepare_application", "status": "queued"}, False

        root = self.temp_root()
        posting = "Fictional employer. Junior engineer role. Python and SQL required."
        (root / "job_scraper" / "seen_jobs.json").write_text(json.dumps({"seen": {
            "example_engineer": {
                "id": "fictional-vacancy-001", "company": "Example Co", "title": "Engineer",
                "url": "https://example.invalid/jobs/fictional-vacancy-001", "description": posting,
            }
        }}), encoding="utf-8")
        controller = CaptureController()
        token = "fictional-test-action-token"
        store = DataStore(root, "live")
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(
            store, Path(__file__).resolve().parents[1] / "web" / "dist",
            controller=controller, action_token=token,
        ))
        port = server.server_address[1]
        origin = f"http://127.0.0.1:{port}"
        server.allowed_origins = {origin}
        server.instance_id = store.instance_id
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)

        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        connection.request("POST", "/api/workflows/runs", body=json.dumps({
            "action": "prepare_application", "inputs": {"vacancy_id": "fictional-vacancy-001"},
        }), headers={
            "Host": f"127.0.0.1:{port}", "Origin": origin,
            "X-Action-Token": token, "Idempotency-Key": "fictional-fit-run",
            "X-Bridge-Instance": server.instance_id,
            "Content-Type": "application/json",
        })
        response = connection.getresponse()
        body = response.read()
        connection.close()
        self.assertEqual(response.status, 202, body)
        self.assertEqual(controller.received, (posting, "fictional-fit-run", "fictional-vacancy-001"))

    def test_status_is_authoritative_and_reports_snapshot_configuration_mismatch(self):
        root = self.temp_root()
        server, store, origin = self.start_server(root, "live", workspace_environment="test")
        status, body, _ = self.request(server.server_address[1], "GET", "/api/status")
        self.assertEqual(status, 200)
        reported = json.loads(body)
        self.assertEqual(reported["mode"], "live")
        self.assertEqual(reported["workspace_environment"], "test")
        self.assertEqual(reported["workspace_label"], "Test workspace")
        self.assertFalse(reported["workflows_enabled"])
        self.assertTrue(reported["configuration_matches_data"])

        status, body, _ = self.request(
            server.server_address[1], "GET", "/api/data",
            headers={"X-Bridge-Instance": store.instance_id},
        )
        self.assertEqual(status, 200)
        snapshot = json.loads(body)
        self.assertEqual(snapshot["mode"], reported["mode"])
        self.assertEqual(snapshot["workspace_environment"], reported["workspace_environment"])
        self.assertEqual(snapshot["workspace_key"], reported["workspace_key"])
        self.assertEqual(snapshot["bridge_instance_id"], reported["instance_id"])

        server.runtime_config = {
            "mode": "demo", "workspace_environment": "test", "live_root": None,
            "setup_complete": False, "workflows_enabled": False,
        }
        status, body, _ = self.request(server.server_address[1], "GET", "/api/status")
        self.assertEqual(status, 200)
        reported = json.loads(body)
        self.assertEqual(reported["mode"], "demo")
        self.assertEqual(reported["workspace_environment"], "demo")
        self.assertEqual(reported["workspace_label"], "Fictional sample data")
        self.assertFalse(reported["configuration_matches_data"])
        self.assertEqual(origin, f"http://127.0.0.1:{server.server_address[1]}")

    def test_stale_data_and_workflow_requests_are_rejected_but_status_is_fresh(self):
        class FakeController:
            def list_runs(self):
                return []

        token = "fictional-test-action-token"
        server, store, origin = self.start_server(
            self.temp_root(), "live", controller=FakeController(), action_token=token,
        )
        port = server.server_address[1]
        self.assertEqual(self.request(port, "GET", "/api/status")[0], 200)
        self.assertEqual(self.request(port, "GET", "/api/data", headers={"X-Bridge-Instance": "stale-instance"})[0], 409)
        self.assertEqual(self.request(port, "GET", "/api/workflows/runs", headers={"X-Bridge-Instance": "stale-instance"})[0], 409)
        status, body, _ = self.request(port, "GET", "/api/data", headers={"X-Bridge-Instance": store.instance_id})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["bridge_instance_id"], store.instance_id)
        self.assertEqual(origin, f"http://127.0.0.1:{port}")

    def test_demo_mode_rejects_start_and_approval_apis_even_if_controller_is_supplied(self):
        class FakeController:
            def list_runs(self):
                return []

        token = "fictional-test-action-token"
        server, store, origin = self.start_server(
            DEMO_ROOT, "demo", controller=FakeController(), action_token=token,
        )
        port = server.server_address[1]
        status, body, _ = self.request(port, "GET", "/api/status")
        reported = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(reported["mode"], "demo")
        self.assertFalse(reported["workflows_enabled"])
        api_headers = {
            "Origin": origin, "X-Bridge-Instance": store.instance_id,
            "X-Action-Token": token, "Content-Type": "application/json",
        }
        self.assertEqual(self.request(port, "GET", "/api/workflows/runs", headers={"X-Bridge-Instance": store.instance_id})[0], 403)
        status, body, _ = self.request(port, "POST", "/api/workflows/runs", body={"action": "find_jobs", "inputs": {"focus": "", "location": ""}}, headers=api_headers)
        self.assertEqual(status, 403)
        status, body, _ = self.request(port, "POST", "/api/workflows/runs/00000000-0000-4000-8000-000000000000/approvals/00000000-0000-4000-8000-000000000001", body={"decision": "approve"}, headers=api_headers)
        self.assertEqual(status, 403)
        for route, body in (
            ("/api/workflows/runs/00000000-0000-4000-8000-000000000000/business-approval", {"decision": "approve_drafting"}),
            ("/api/workflows/runs/00000000-0000-4000-8000-000000000000/user-input/fictional-question", {"answers": {"fictional-question": "Example"}}),
            ("/api/workflows/runs/00000000-0000-4000-8000-000000000000/cancel", {}),
        ):
            with self.subTest(route=route):
                self.assertEqual(self.request(port, "POST", route, body=body, headers=api_headers)[0], 403)

    def test_managed_mode_switch_persists_only_a_mode_choice_and_refuses_active_runs(self):
        class ActiveController:
            def list_runs(self):
                return [{"id": "fictional-run", "status": "awaiting_fit_approval"}]

        with tempfile.TemporaryDirectory() as runtime_tmp:
            runtime_root = Path(runtime_tmp) / "frontend-runtime"
            live_root = self.temp_root()
            required = {
                "CLAUDE.md": "- **Name:** Fictional Candidate\n",
                ".claude/skills/job-application-assistant/01-candidate-profile.md": "- **Name:** Fictional Candidate\n",
                "cv/main_example.tex": "% Fictional candidate CV\n",
                ".agents/codex-runtime.md": "Fictional test runtime\n",
                ".agents/skills/job-application-assistant/SKILL.md": "Fictional test skill\n",
                ".agents/skills/apply/SKILL.md": "Fictional application skill\n",
            }
            for relative, content in required.items():
                destination = live_root / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_text(content, encoding="utf-8")

            with patch.object(frontend_runtime, "RUNTIME_ROOT", runtime_root):
                server, store, origin = self.start_server(live_root, "live", workspace_environment="test", controller=ActiveController())
                port = server.server_address[1]
                config_path = runtime_root / f"service-{port}.json"
                config = {
                    "version": 1, "port": port, "mode": "live", "live_root": str(live_root),
                    "workspace_environment": "test", "setup_complete": True, "workflows_enabled": False,
                }
                frontend_runtime.save_runtime_config(config_path, config)
                server.runtime_config_path = config_path
                server.runtime_config = config
                server.live_workspace_configured = True
                server.live_setup_complete = True
                headers = {
                    "Origin": origin, "X-Bridge-Instance": store.instance_id,
                    "X-Mode-Token": server.mode_token, "Content-Type": "application/json",
                }

                status, body, _ = self.request(port, "POST", "/api/mode", body={"mode": "demo", "live_root": "/tmp/attacker-path"}, headers=headers)
                self.assertEqual(status, 400)
                self.assertEqual(frontend_runtime.load_runtime_config(config_path)["mode"], "live")

                status, body, _ = self.request(port, "POST", "/api/mode", body={"mode": "demo"}, headers=headers)
                self.assertEqual(status, 409)
                self.assertEqual(json.loads(body)["error"], "workflow_active")
                self.assertEqual(frontend_runtime.load_runtime_config(config_path)["mode"], "live")

    def test_demo_to_live_switch_persists_trusted_mode_without_accepting_a_browser_workspace(self):
        with tempfile.TemporaryDirectory() as runtime_tmp:
            runtime_root = Path(runtime_tmp) / "frontend-runtime"
            live_root = self.temp_root()
            with patch.object(frontend_runtime, "RUNTIME_ROOT", runtime_root):
                server, store, origin = self.start_server(DEMO_ROOT, "demo")
                port = server.server_address[1]
                config_path = runtime_root / f"service-{port}.json"
                config = {
                    "version": 1, "port": port, "mode": "demo", "live_root": str(live_root),
                    "workspace_environment": "test", "setup_complete": False, "workflows_enabled": True,
                }
                frontend_runtime.save_runtime_config(config_path, config)
                server.runtime_config_path = config_path
                server.runtime_config = config
                server.live_workspace_configured = True
                server.live_setup_complete = False
                headers = {
                    "Origin": origin, "X-Bridge-Instance": store.instance_id,
                    "X-Mode-Token": server.mode_token, "Content-Type": "application/json",
                }

                status, body, _ = self.request(
                    port, "POST", "/api/mode", body={"mode": "live", "workspace": "/tmp/unapproved"}, headers=headers,
                )
                self.assertEqual(status, 400)
                self.assertEqual(frontend_runtime.load_runtime_config(config_path)["mode"], "demo")

                status, body, _ = self.request(port, "POST", "/api/mode", body={"mode": "live"}, headers=headers)
                self.assertEqual(status, 202, body)
                self.assertTrue(json.loads(body)["restarting"])
                saved = frontend_runtime.load_runtime_config(config_path)
                self.assertEqual(saved["mode"], "live")
                self.assertEqual(saved["live_root"], str(live_root))
                self.assertEqual(saved["workspace_environment"], "test")
                self.assertTrue(saved["workflows_enabled"])
                self.assertFalse(saved["setup_complete"])

                import argparse
                startup_args = argparse.Namespace(
                    port=port, mode=None, workspace=None, workspace_environment=None,
                    setup_complete=None, enable_workflows=None,
                )
                restored = _build_config(startup_args, config_path)
                self.assertEqual(restored["mode"], "live")
                self.assertEqual(restored["workspace_environment"], "test")

    def test_demo_snapshot_ignores_configured_live_root_contents(self):
        private_dir = tempfile.TemporaryDirectory()
        self.addCleanup(private_dir.cleanup)
        private_root = Path(private_dir.name)
        (private_root / "job_search_tracker.csv").write_text("date,company,role,status\n,PRIVATE,Private Role,applied\n", encoding="utf-8")
        (private_root / "private-marker.txt").write_text("PRIVATE CONTENT", encoding="utf-8")
        snapshot = DataStore(resolve_root("demo", str(private_root)), "demo").snapshot()
        self.assertNotIn("PRIVATE CONTENT", json.dumps(snapshot))
        self.assertNotIn("PRIVATE", json.dumps(snapshot))


if __name__ == "__main__":
    unittest.main()
