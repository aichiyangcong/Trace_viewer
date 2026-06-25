import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.fastapi_app import create_app


class FakeClient:
    def __init__(self):
        self.session_calls = []

    def list_sessions(self, project, limit):
        self.session_calls.append((project["name"], limit))
        return [{"id": "session-1", "createdAt": "2026-06-23T00:00:00Z"}]

    def list_observations(self, project, session_id, limit):
        return [{"id": "obs-1", "type": "GENERATION", "output": "hello"}]


class FastApiAppTest(unittest.TestCase):
    def test_scan_sessions_detail_and_raw(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(db_path=Path(tmp) / "trace.sqlite", api_key_path=None, client=FakeClient())
            repo = app.state.repo
            repo.upsert_project("alpha", "https://langfuse.example.com", "pk", "sk")
            client = TestClient(app)

            scan = client.post("/api/scan/run-once?wait=true")
            self.assertEqual(scan.status_code, 200)
            self.assertEqual(scan.json()["imported_sessions"], 1)

            sessions = client.get("/api/sessions")
            self.assertEqual(sessions.status_code, 200)
            session_id = sessions.json()["items"][0]["id"]

            detail = client.get(f"/api/sessions/{session_id}")
            self.assertEqual(detail.status_code, 200)
            step_id = detail.json()["steps"][0]["id"]

            raw = client.get(f"/api/sessions/{session_id}/steps/{step_id}/raw")
            self.assertEqual(raw.status_code, 200)
            self.assertEqual(raw.json()["output"], "hello")


if __name__ == "__main__":
    unittest.main()

class FastApiV1FeaturesTest(unittest.TestCase):
    def test_annotation_history_cleanup_and_reparse(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(db_path=Path(tmp) / "trace.sqlite", api_key_path=None, client=FakeClient())
            repo = app.state.repo
            repo.upsert_project("alpha", "https://langfuse.example.com", "pk", "sk")
            client = TestClient(app)
            client.post("/api/scan/run-once?wait=true")
            session_id = client.get("/api/sessions").json()["items"][0]["id"]

            saved = client.put(
                f"/api/sessions/{session_id}/annotation",
                json={"label": "fail", "tags": ["权限"], "note": "bad", "annotator_name": "zzw"},
            )
            self.assertEqual(saved.status_code, 200)
            self.assertEqual(saved.json()["label"], "fail")

            history = client.get(f"/api/sessions/{session_id}/annotation-history")
            self.assertEqual(len(history.json()["items"]), 1)

            reparse = client.post(f"/api/sessions/{session_id}/reparse")
            self.assertEqual(reparse.status_code, 200)
            self.assertGreaterEqual(reparse.json()["total_steps"], 1)

            cleanup = client.post("/api/maintenance/cleanup", json={"retention_days": 99999})
            self.assertEqual(cleanup.status_code, 200)
            self.assertEqual(cleanup.json()["deleted_sessions"], 0)

    def test_sessions_support_project_and_label_filters(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(db_path=Path(tmp) / "trace.sqlite", api_key_path=None, client=FakeClient())
            repo = app.state.repo
            repo.upsert_project("alpha", "https://langfuse.example.com", "pk", "sk")
            client = TestClient(app)
            client.post("/api/scan/run-once?wait=true")
            item = client.get("/api/sessions").json()["items"][0]
            client.put(f"/api/sessions/{item['id']}/annotation", json={"label": "pass", "tags": [], "note": ""})

            by_project = client.get(f"/api/sessions?project_id={item['project_id']}")
            by_label = client.get("/api/sessions?label=pass")

            self.assertEqual(len(by_project.json()["items"]), 1)
            self.assertEqual(len(by_label.json()["items"]), 1)
            self.assertEqual(by_label.json()["items"][0]["label"], "pass")

    def test_projects_reload_keys_enable_project_scan_all_and_tags(self):
        with tempfile.TemporaryDirectory() as tmp:
            key_file = Path(tmp) / "APIkey.md"
            key_file.write_text(
                """# Keys

## alpha
host: https://langfuse.example.com
public_key: pk-alpha
secret_key: sk-alpha
enabled: true

## beta
host: https://langfuse.example.com
public_key: pk-beta
secret_key: sk-beta
enabled: false
""",
                encoding="utf-8",
            )
            fake = FakeClient()
            app = create_app(db_path=Path(tmp) / "trace.sqlite", api_key_path=key_file, client=fake)
            client = TestClient(app)

            projects = client.get("/api/projects").json()["items"]
            alpha = next(project for project in projects if project["name"] == "alpha")
            beta = next(project for project in projects if project["name"] == "beta")

            enabled = client.put(f"/api/projects/{beta['id']}/enabled", json={"enabled": True})
            self.assertEqual(enabled.status_code, 200)
            self.assertEqual(enabled.json()["enabled"], 1)

            scan_one = client.post(f"/api/scan/projects/{alpha['id']}/run?wait=true")
            self.assertEqual(scan_one.status_code, 200)
            self.assertEqual(fake.session_calls[-1][0], "alpha")

            scan_all = client.post("/api/scan/run-all?wait=true")
            self.assertEqual(scan_all.status_code, 200)
            self.assertGreaterEqual(scan_all.json()["imported_sessions"], 1)

            session_id = client.get("/api/sessions").json()["items"][0]["id"]
            client.put(f"/api/sessions/{session_id}/annotation", json={"label": "fail", "tags": ["权限"], "note": ""})

            tags = client.get("/api/tags?keyword=权").json()["items"]
            self.assertEqual(tags, ["权限"])

class SlowFakeClient(FakeClient):
    pass

class FastApiV1JobTest(unittest.TestCase):
    def test_run_all_starts_background_job_and_job_detail_tracks_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(db_path=Path(tmp) / "trace.sqlite", api_key_path=None, client=FakeClient())
            repo = app.state.repo
            repo.upsert_project("alpha", "https://langfuse.example.com", "pk", "sk")
            client = TestClient(app)

            started = client.post("/api/scan/run-all")
            self.assertEqual(started.status_code, 200)
            self.assertIn("job_id", started.json())
            self.assertIn(started.json()["status"], {"pending", "running", "success"})

            job = client.get(f"/api/scan/jobs/{started.json()['job_id']}")
            self.assertEqual(job.status_code, 200)
            self.assertIn(job.json()["status"], {"pending", "running", "success"})

            jobs = client.get("/api/scan/jobs").json()["items"]
            self.assertEqual(jobs[0]["id"], started.json()["job_id"])

    def test_run_once_can_wait_for_sync_result_for_compatibility(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(db_path=Path(tmp) / "trace.sqlite", api_key_path=None, client=FakeClient())
            repo = app.state.repo
            repo.upsert_project("alpha", "https://langfuse.example.com", "pk", "sk")
            client = TestClient(app)

            scan = client.post("/api/scan/run-once?wait=true")

            self.assertEqual(scan.status_code, 200)
            self.assertEqual(scan.json()["imported_sessions"], 1)

class FastApiTraceIoAnalysisTest(unittest.TestCase):
    def test_trace_io_and_template_analysis_api(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(db_path=Path(tmp) / "trace.sqlite", api_key_path=None, client=FakeClient())
            repo = app.state.repo
            repo.upsert_project("alpha", "https://langfuse.example.com", "pk", "sk")
            client = TestClient(app)
            client.post("/api/scan/run-once?wait=true")
            session_id = client.get("/api/sessions").json()["items"][0]["id"]

            trace_io = client.get(f"/api/sessions/{session_id}/trace-io")
            self.assertEqual(trace_io.status_code, 200)
            self.assertGreaterEqual(len(trace_io.json()["items"]), 1)
            self.assertIn("output_json", trace_io.json()["items"][0])

            generated = client.post(f"/api/sessions/{session_id}/analysis/generate")
            self.assertEqual(generated.status_code, 200)
            self.assertIn("Session Trace 分析报告", generated.json()["markdown_report"])

            fetched = client.get(f"/api/sessions/{session_id}/analysis")
            self.assertEqual(fetched.status_code, 200)
            self.assertEqual(fetched.json()["status"], "success")
