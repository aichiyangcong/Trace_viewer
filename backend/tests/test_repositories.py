import tempfile
import unittest
from pathlib import Path

from app.db import init_db
from app.repositories import TraceRepository


class TraceRepositoryTest(unittest.TestCase):
    def test_upserts_session_and_fetches_raw_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "trace.sqlite"
            conn = init_db(db_path)
            repo = TraceRepository(conn)

            project_id = repo.upsert_project("alpha", "https://langfuse.example.com", "pk", "sk")
            session_id = repo.upsert_session(
                project_id=project_id,
                langfuse_session_id="sess-1",
                user_query="hello",
                final_output="world",
                model_name="gpt-test",
                status="completed",
            )
            same_session_id = repo.upsert_session(
                project_id=project_id,
                langfuse_session_id="sess-1",
                user_query="hello again",
                final_output="world again",
                model_name="gpt-test",
                status="completed",
            )
            raw_id = repo.insert_raw(session_id, "observation", {"hello": "raw"})
            repo.replace_steps(session_id, [
                {
                    "step_index": 1,
                    "tool_name": "__text__",
                    "description": "hello",
                    "input_summary": "",
                    "output_summary": "world",
                    "status": "success",
                    "category": "output",
                    "raw_output_id": raw_id,
                }
            ])

            self.assertEqual(session_id, same_session_id)
            self.assertEqual(repo.get_raw_payload(raw_id), {"hello": "raw"})
            sessions = repo.list_sessions()
            self.assertEqual(len(sessions), 1)
            self.assertEqual(sessions[0]["user_query"], "hello again")
            detail = repo.get_session_detail(session_id)
            self.assertEqual(detail["steps"][0]["tool_name"], "__text__")
            self.assertEqual(detail["steps"][0]["raw_output_id"], raw_id)

    def test_sqlite_uses_wal_and_busy_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = init_db(Path(tmp) / "trace.sqlite")
            journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            busy_timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]

            self.assertEqual(journal_mode.lower(), "wal")
            self.assertGreaterEqual(busy_timeout, 15000)


if __name__ == "__main__":
    unittest.main()

class ProjectSecretAccessTest(unittest.TestCase):
    def test_public_project_list_hides_secret_but_scan_list_includes_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = init_db(Path(tmp) / "trace.sqlite")
            repo = TraceRepository(conn)
            repo.upsert_project("alpha", "https://langfuse.example.com", "pk", "sk")

            public_project = repo.list_projects(enabled_only=True)[0]
            scan_project = repo.list_projects_for_scan(limit=1)[0]

            self.assertNotIn("secret_key", public_project)
            self.assertEqual(scan_project["secret_key"], "sk")

class V1RepositoryFeaturesTest(unittest.TestCase):
    def _repo_with_session(self, tmp):
        conn = init_db(Path(tmp) / "trace.sqlite")
        repo = TraceRepository(conn)
        project_id = repo.upsert_project("alpha", "https://langfuse.example.com", "pk", "sk")
        session_id = repo.upsert_session(
            project_id=project_id,
            langfuse_session_id="sess-1",
            user_query="hello",
            final_output="world",
            status="completed",
        )
        return repo, session_id

    def test_saves_annotation_and_history_with_parser_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, session_id = self._repo_with_session(tmp)

            repo.save_annotation(session_id, "fail", ["DSL错误"], "needs review", "alice")
            repo.save_annotation(session_id, "pass", ["已修复"], "ok", "bob")

            annotation = repo.get_annotation(session_id)
            history = repo.list_annotation_history(session_id)

            self.assertEqual(annotation["label"], "pass")
            self.assertEqual(annotation["tags"], ["已修复"])
            self.assertEqual(annotation["annotator_name"], "bob")
            self.assertEqual(annotation["parser_version_at_annotation"], "v0")
            self.assertEqual(len(history), 2)
            self.assertEqual(history[-1]["from_label"], "fail")
            self.assertEqual(history[-1]["to_label"], "pass")

    def test_replace_steps_is_reparse_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, session_id = self._repo_with_session(tmp)
            repo.replace_steps(session_id, [{"tool_name": "first", "status": "success"}], parser_version="v0")
            repo.replace_steps(session_id, [
                {"tool_name": "second", "status": "success"},
                {"tool_name": "third", "status": "error"},
            ], parser_version="v1")

            detail = repo.get_session_detail(session_id)

            self.assertEqual([step["tool_name"] for step in detail["steps"]], ["second", "third"])
            self.assertEqual(detail["parser_version"], "v1")
            self.assertEqual(detail["total_steps"], 2)
            self.assertEqual(detail["error_steps"], 1)

    def test_cleanup_old_data_removes_related_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, session_id = self._repo_with_session(tmp)
            raw_id = repo.insert_raw(session_id, "observation", {"old": True})
            repo.replace_steps(session_id, [{"tool_name": "old", "raw_output_id": raw_id}])
            repo.save_annotation(session_id, "fail", ["old"], "old", "alice")
            repo.conn.execute("UPDATE session SET imported_at = '2000-01-01T00:00:00' WHERE id = ?", (session_id,))
            repo.conn.commit()

            deleted = repo.cleanup_old_data(retention_days=1, vacuum_after_cleanup=False)

            self.assertEqual(deleted, 1)
            self.assertEqual(repo.list_sessions(), [])
            self.assertIsNone(repo.get_raw_payload(raw_id))
