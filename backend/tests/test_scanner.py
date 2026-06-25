import tempfile
import unittest
from pathlib import Path

from app.db import init_db
from app.repositories import TraceRepository
from app.scanner import run_once


class FakeLangfuseClient:
    def list_sessions(self, project, limit):
        return [
            {"id": "session-1", "createdAt": "2026-06-23T00:00:00Z"},
        ]

    def list_observations(self, project, session_id, limit):
        return [
            {"id": "obs-1", "type": "GENERATION", "output": "hello", "usage": {"total": 2}},
        ]


class ScannerTest(unittest.TestCase):
    def test_run_once_imports_sessions_raw_and_steps(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = init_db(Path(tmp) / "trace.sqlite")
            repo = TraceRepository(conn)
            repo.upsert_project("alpha", "https://langfuse.example.com", "pk", "sk")

            result = run_once(repo, FakeLangfuseClient(), max_projects=2, max_sessions_per_project=5)

            self.assertEqual(result["imported_sessions"], 1)
            sessions = repo.list_sessions()
            self.assertEqual(len(sessions), 1)
            detail = repo.get_session_detail(sessions[0]["id"])
            self.assertEqual(detail["steps"][0]["output_summary"], "hello")


if __name__ == "__main__":
    unittest.main()

class LimitCappingClient:
    def __init__(self):
        self.observation_limit = None

    def list_sessions(self, project, limit):
        return [{"id": "session-1"}]

    def list_observations(self, project, session_id, limit):
        self.observation_limit = limit
        return [{"id": "obs-1", "type": "GENERATION", "output": "ok"}]


class ScannerLimitTest(unittest.TestCase):
    def test_observation_limit_is_capped_to_100(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = init_db(Path(tmp) / "trace.sqlite")
            repo = TraceRepository(conn)
            repo.upsert_project("alpha", "https://langfuse.example.com", "pk", "sk")
            client = LimitCappingClient()

            run_once(repo, client, max_projects=1, max_sessions_per_project=1, max_observations_per_session=500)

            self.assertEqual(client.observation_limit, 100)

    def test_repeated_scan_replaces_raw_records_for_same_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = init_db(Path(tmp) / "trace.sqlite")
            repo = TraceRepository(conn)
            project_id = repo.upsert_project("alpha", "https://langfuse.example.com", "pk", "sk")

            run_once(repo, FakeLangfuseClient(), max_projects=1, max_sessions_per_project=1)
            run_once(repo, FakeLangfuseClient(), max_projects=1, max_sessions_per_project=1)

            session = repo.list_sessions(project_id=project_id)[0]
            raw_records = repo.list_raw_records(session["id"])

            self.assertEqual(len(raw_records), 1)

class PagedRecentClient:
    def __init__(self):
        self.pages = []

    def list_sessions(self, project, limit):
        return []

    def list_sessions_page(self, project, *, limit, page, from_timestamp=None):
        self.pages.append((page, from_timestamp))
        if page == 1:
            return {
                "items": [{"id": "session-1", "createdAt": "2026-06-23T00:00:00Z"}],
                "total_pages": 2,
            }
        return {
            "items": [{"id": "session-2", "createdAt": "2026-06-22T00:00:00Z"}],
            "total_pages": 2,
        }

    def list_observations(self, project, session_id, limit):
        return [{"id": f"obs-{session_id}", "type": "GENERATION", "output": "ok"}]


class RecentScannerTest(unittest.TestCase):
    def test_run_recent_days_uses_pagination_and_from_timestamp(self):
        from app.scanner import run_recent_days
        with tempfile.TemporaryDirectory() as tmp:
            conn = init_db(Path(tmp) / "trace.sqlite")
            repo = TraceRepository(conn)
            repo.upsert_project("alpha", "https://langfuse.example.com", "pk", "sk")
            client = PagedRecentClient()

            result = run_recent_days(repo, client, days=7, page_limit=1, max_pages_per_project=5)

            self.assertEqual(result["imported_sessions"], 2)
            self.assertEqual([page for page, _ in client.pages], [1, 2])
            self.assertTrue(client.pages[0][1].endswith("Z"))
            self.assertEqual(len(repo.list_sessions()), 2)
