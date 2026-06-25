import tempfile
import unittest
from pathlib import Path

from app.db import init_db
from app.parser import (
    build_session_analysis_input,
    generate_template_analysis_report,
    normalize_trace_io,
    parse_raw_records,
)
from app.repositories import TraceRepository


class TraceIoAnalysisTest(unittest.TestCase):
    def _repo_session(self, tmp):
        repo = TraceRepository(init_db(Path(tmp) / "trace.sqlite"))
        project_id = repo.upsert_project("alpha", "https://langfuse.example.com", "pk", "sk")
        session_id = repo.upsert_session(
            project_id=project_id,
            langfuse_session_id="sess-1",
            user_query="请查询昨日预警",
            final_output="已生成预警总结",
            status="completed",
        )
        return repo, session_id

    def test_normalizes_trace_io_from_raw_observations(self):
        raw_records = [
            {
                "raw_id": 7,
                "raw_type": "observation",
                "payload": {
                    "id": "obs-1",
                    "traceId": "trace-1",
                    "type": "TOOL",
                    "name": "saas-cli api post",
                    "input": {"path": "queryAlert", "body": {"status": 0}},
                    "output": {"ok": True, "data": [{"alertRecordNo": "A1"}]},
                    "metadata": {"env": "prod"},
                    "usage": {"input": 3, "output": 5, "total": 8},
                    "startTime": "2026-06-23T00:00:00Z",
                    "endTime": "2026-06-23T00:00:01Z",
                },
            }
        ]

        items = normalize_trace_io(raw_records)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["trace_id"], "trace-1")
        self.assertEqual(items[0]["observation_id"], "obs-1")
        self.assertEqual(items[0]["name"], "saas-cli api post")
        self.assertEqual(items[0]["input_json"]["body"]["status"], 0)
        self.assertTrue(items[0]["output_json"]["ok"])
        self.assertEqual(items[0]["usage_json"]["total"], 8)
        self.assertEqual(items[0]["raw_id"], 7)

    def test_repository_replaces_trace_io_and_stores_analysis(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, session_id = self._repo_session(tmp)
            repo.replace_trace_io(
                session_id,
                [
                    {
                        "trace_id": "trace-1",
                        "observation_id": "obs-1",
                        "name": "queryAlert",
                        "type": "TOOL",
                        "status": "success",
                        "input_json": {"a": 1},
                        "output_json": {"b": 2},
                        "raw_id": 9,
                    }
                ],
                parser_version="v2",
            )
            repo.replace_trace_io(session_id, [], parser_version="v2")

            self.assertEqual(repo.list_trace_io(session_id), [])

            repo.save_session_analysis(
                session_id,
                markdown_report="# 报告",
                analysis_input={"session_meta": {"session_id": session_id}},
                parser_version="v2",
                analysis_version="v1",
                model_name="local-template",
                status="success",
            )
            analysis = repo.get_session_analysis(session_id)

            self.assertEqual(analysis["markdown_report"], "# 报告")
            self.assertEqual(analysis["analysis_input_json"]["session_meta"]["session_id"], session_id)

    def test_builds_session_analysis_input_from_detail_and_trace_io(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, session_id = self._repo_session(tmp)
            raw_id = repo.insert_raw(
                session_id,
                "observation",
                {"id": "obs-1", "name": "queryAlert", "input": {"status": 0}, "output": "Error: failed"},
            )
            raw_records = repo.list_raw_records(session_id)
            repo.replace_steps(session_id, parse_raw_records(raw_records), parser_version="v2")
            repo.replace_trace_io(session_id, normalize_trace_io(raw_records), parser_version="v2")

            analysis_input = build_session_analysis_input(repo.get_session_detail(session_id), repo.list_trace_io(session_id))

            self.assertEqual(analysis_input["session_meta"]["user_goal"], "请查询昨日预警")
            self.assertEqual(analysis_input["trace_io_list"][0]["raw_id"], raw_id)
            self.assertEqual(analysis_input["failure_patterns"][0]["type"], "error_step")

    def test_analysis_input_extracts_user_goal_from_chat_messages(self):
        session_detail = {
            "id": "session-1",
            "langfuse_session_id": "lf-session-1",
            "project_name": "demo",
            "status": "completed",
            "parser_version": "v2",
            "user_query": [
                {"role": "system", "content": "You are 如意数字员工。"},
                {"role": "assistant", "content": "我可以帮你分析经营数据。"},
                {"role": "user", "content": "请分析昨天的预警记录"},
            ],
            "final_output": {"role": "assistant", "content": "昨日共有 1 条预警。"},
            "steps": [],
        }

        analysis_input = build_session_analysis_input(session_detail, [])

        self.assertEqual(analysis_input["session_meta"]["user_goal"], "请分析昨天的预警记录")
        self.assertEqual(analysis_input["session_meta"]["original_request"], "请分析昨天的预警记录")
        self.assertEqual(analysis_input["session_meta"]["final_output"], "昨日共有 1 条预警。")

    def test_analysis_input_falls_back_to_trace_io_when_session_query_is_truncated(self):
        session_detail = {
            "id": "session-1",
            "langfuse_session_id": "lf-session-1",
            "project_name": "demo",
            "status": "completed",
            "parser_version": "v2",
            "user_query": "[{'role': 'system', 'content': 'very long system prompt",
            "final_output": "",
            "steps": [],
        }
        trace_io = [
            {
                "raw_id": 1,
                "name": "PatchedChatDeepSeek",
                "type": "GENERATION",
                "status": "success",
                "input_json": [
                    {"role": "system", "content": "You are 如意数字员工。"},
                    {"role": "user", "content": "Here is a summary of the conversation to date: 请生成外卖专项周报 PDF"},
                ],
                "output_json": [{"role": "assistant", "content": "PDF 已生成"}],
            }
        ]

        analysis_input = build_session_analysis_input(session_detail, trace_io)

        self.assertEqual(
            analysis_input["session_meta"]["user_goal"],
            "Here is a summary of the conversation to date: 请生成外卖专项周报 PDF",
        )
        self.assertEqual(analysis_input["session_meta"]["final_output"], "PDF 已生成")

    def test_template_report_uses_cc77_like_sections(self):
        analysis_input = {
            "session_meta": {
                "session_id": "session-1",
                "langfuse_session_id": "lf-session-1",
                "project_name": "demo",
                "user_goal": "请分析昨天的预警记录",
                "original_request": "请分析昨天的预警记录",
                "final_output": "昨日共有 1 条预警。",
                "status": "completed",
                "total_steps": 2,
                "error_steps": 1,
                "total_tokens": 10,
            },
            "trace_io_list": [
                {
                    "raw_id": 1,
                    "name": "queryAlertRecordPage",
                    "type": "TOOL",
                    "status": "success",
                    "input_summary": '{"status": 0}',
                    "output_summary": '{"ok": true}',
                },
                {
                    "raw_id": 2,
                    "name": "queryAlertRecordDetail",
                    "type": "TOOL",
                    "status": "error",
                    "input_summary": '{"alertRecordId": 1}',
                    "output_summary": "connection list is empty",
                    "error_message": "connection list is empty",
                },
            ],
            "execution_steps": [
                {
                    "step_index": 1,
                    "tool_name": "queryAlertRecordPage",
                    "category": "execute",
                    "status": "success",
                    "duration_ms": 120,
                    "total_tokens": 4,
                    "input_summary": '{"status": 0}',
                    "output_summary": '{"ok": true}',
                },
                {
                    "step_index": 2,
                    "tool_name": "queryAlertRecordDetail",
                    "category": "execute",
                    "status": "error",
                    "duration_ms": 220,
                    "total_tokens": 6,
                    "input_summary": '{"alertRecordId": 1}',
                    "output_summary": "connection list is empty",
                    "error_message": "connection list is empty",
                },
            ],
            "failure_patterns": [
                {
                    "type": "error_step",
                    "step_index": 2,
                    "tool_name": "queryAlertRecordDetail",
                    "error_message": "connection list is empty",
                }
            ],
            "evidence_refs": [{"raw_id": 1}, {"raw_id": 2}],
        }

        report = generate_template_analysis_report(analysis_input)

        self.assertIn("## 文件结构与 Segment 划分", report)
        self.assertIn("## 反复出现的失败模式汇总", report)
        self.assertIn("## 关键观察与问题分析", report)
        self.assertIn("## 改进需求提炼", report)
        self.assertIn("请分析昨天的预警记录", report)
        self.assertIn("connection list is empty", report)


if __name__ == "__main__":
    unittest.main()
