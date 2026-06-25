import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import Request, urlopen

from app.db import init_db
from app.repositories import TraceRepository
from app.simple_server import create_server


class FakeClient:
    def list_sessions(self, project, limit):
        return [{"id": "session-1", "createdAt": "2026-06-23T00:00:00Z"}]

    def list_observations(self, project, session_id, limit):
        return [{"id": "obs-1", "type": "GENERATION", "output": "hello"}]


class ApiTest(unittest.TestCase):
    def test_scan_and_read_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = init_db(Path(tmp) / "trace.sqlite")
            repo = TraceRepository(conn)
            repo.upsert_project("alpha", "https://langfuse.example.com", "pk", "sk")
            server = create_server(("127.0.0.1", 0), repo, FakeClient())
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                scan_req = Request(f"{base}/api/scan/run-once", method="POST")
                scan_data = json.loads(urlopen(scan_req, timeout=5).read())
                self.assertEqual(scan_data["imported_sessions"], 1)

                sessions = json.loads(urlopen(f"{base}/api/sessions", timeout=5).read())
                self.assertEqual(len(sessions["items"]), 1)

                session_id = sessions["items"][0]["id"]
                detail = json.loads(urlopen(f"{base}/api/sessions/{session_id}", timeout=5).read())
                self.assertEqual(detail["steps"][0]["output_summary"], "hello")

                step_id = detail["steps"][0]["id"]
                raw = json.loads(urlopen(f"{base}/api/sessions/{session_id}/steps/{step_id}/raw", timeout=5).read())
                self.assertEqual(raw["output"], "hello")
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
