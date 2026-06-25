from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from typing import Any


def _uuid() -> str:
    return str(uuid.uuid4())


def _to_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _from_json(value: str) -> Any:
    return json.loads(value)


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


class TraceRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def upsert_project(self, name: str, host: str, public_key: str, secret_key: str, enabled: bool = True) -> str:
        existing = self.conn.execute("SELECT id FROM project_config WHERE name = ?", (name,)).fetchone()
        project_id = existing["id"] if existing else _uuid()
        self.conn.execute(
            """
            INSERT INTO project_config (id, name, host, public_key, secret_key, enabled, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(name) DO UPDATE SET
              host = excluded.host,
              public_key = excluded.public_key,
              secret_key = excluded.secret_key,
              enabled = excluded.enabled,
              updated_at = CURRENT_TIMESTAMP
            """,
            (project_id, name, host.rstrip("/"), public_key, secret_key, 1 if enabled else 0),
        )
        self.conn.commit()
        row = self.conn.execute("SELECT id FROM project_config WHERE name = ?", (name,)).fetchone()
        return row["id"]

    def list_projects(self, enabled_only: bool = False) -> list[dict[str, Any]]:
        sql = "SELECT id, name, host, public_key, enabled, last_scan_at, created_at, updated_at FROM project_config"
        params: tuple[Any, ...] = ()
        if enabled_only:
            sql += " WHERE enabled = 1"
        sql += " ORDER BY name"
        return [dict(row) for row in self.conn.execute(sql, params).fetchall()]


    def list_projects_for_scan(self, limit: int | None = None) -> list[dict[str, Any]]:
        sql = """
            SELECT id, name, host, public_key, secret_key, enabled, last_scan_at, created_at, updated_at
            FROM project_config
            WHERE enabled = 1
            ORDER BY name
        """
        rows = [dict(row) for row in self.conn.execute(sql).fetchall()]
        return rows[:limit] if limit is not None else rows

    def get_project_for_scan(self, project_id: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            """
            SELECT id, name, host, public_key, secret_key, enabled, last_scan_at, created_at, updated_at
            FROM project_config
            WHERE id = ?
            """,
            (project_id,),
        ).fetchone()
        return dict(row) if row else None

    def set_project_enabled(self, project_id: str, enabled: bool) -> dict[str, Any] | None:
        with self.conn:
            self.conn.execute(
                "UPDATE project_config SET enabled = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (1 if enabled else 0, project_id),
            )
        rows = [item for item in self.list_projects() if item["id"] == project_id]
        return rows[0] if rows else None

    def mark_project_scanned(self, project_id: str) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE project_config SET last_scan_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (project_id,),
            )

    def create_scan_job(self, *, project_id: str | None = None, scan_type: str = "manual") -> str:
        job_id = _uuid()
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO scan_job (id, project_id, status, scan_type)
                VALUES (?, ?, 'pending', ?)
                """,
                (job_id, project_id, scan_type),
            )
        return job_id

    def start_scan_job(self, job_id: str) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE scan_job SET status = 'running', started_at = CURRENT_TIMESTAMP WHERE id = ?",
                (job_id,),
            )

    def finish_scan_job(self, job_id: str, result: dict[str, Any], status: str = "success") -> None:
        with self.conn:
            self.conn.execute(
                """
                UPDATE scan_job SET
                  status = ?,
                  finished_at = CURRENT_TIMESTAMP,
                  scanned_sessions = ?,
                  imported_sessions = ?,
                  failed_sessions = ?,
                  error_message = ?
                WHERE id = ?
                """,
                (
                    status,
                    int(result.get("scanned_sessions") or 0),
                    int(result.get("imported_sessions") or 0),
                    int(result.get("failed_sessions") or 0),
                    _to_json(result.get("errors") or []) if result.get("errors") else None,
                    job_id,
                ),
            )

    def fail_scan_job(self, job_id: str, error: str) -> None:
        with self.conn:
            self.conn.execute(
                """
                UPDATE scan_job SET
                  status = 'failed',
                  finished_at = CURRENT_TIMESTAMP,
                  failed_sessions = failed_sessions + 1,
                  error_message = ?
                WHERE id = ?
                """,
                (error[:1000], job_id),
            )

    def get_scan_job(self, job_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM scan_job WHERE id = ?", (job_id,)).fetchone()
        return dict(row) if row else None

    def list_scan_jobs(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM scan_job ORDER BY created_at DESC LIMIT ?",
            (max(1, min(int(limit), 100)),),
        ).fetchall()
        return [dict(row) for row in rows]

    def upsert_session(
        self,
        *,
        project_id: str,
        langfuse_session_id: str,
        user_query: str | None = None,
        final_output: str | None = None,
        model_name: str | None = None,
        status: str = "unknown",
        session_started_at: str | None = None,
    ) -> str:
        existing = self.conn.execute(
            "SELECT id FROM session WHERE project_id = ? AND langfuse_session_id = ?",
            (project_id, langfuse_session_id),
        ).fetchone()
        session_id = existing["id"] if existing else _uuid()
        self.conn.execute(
            """
            INSERT INTO session (
              id, project_id, langfuse_session_id, user_query, final_output, model_name,
              status, session_started_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(project_id, langfuse_session_id) DO UPDATE SET
              user_query = COALESCE(excluded.user_query, session.user_query),
              final_output = COALESCE(excluded.final_output, session.final_output),
              model_name = COALESCE(excluded.model_name, session.model_name),
              status = excluded.status,
              session_started_at = COALESCE(excluded.session_started_at, session.session_started_at),
              updated_at = CURRENT_TIMESTAMP
            """,
            (session_id, project_id, langfuse_session_id, user_query, final_output, model_name, status, session_started_at),
        )
        self.conn.commit()
        row = self.conn.execute(
            "SELECT id FROM session WHERE project_id = ? AND langfuse_session_id = ?",
            (project_id, langfuse_session_id),
        ).fetchone()
        return row["id"]

    def insert_raw(
        self,
        session_id: str,
        raw_type: str,
        raw_payload: Any,
        *,
        external_trace_id: str | None = None,
        external_observation_id: str | None = None,
        message_index: int | None = None,
        tool_call_id: str | None = None,
    ) -> int:
        raw_text = _to_json(raw_payload)
        digest = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
        cur = self.conn.execute(
            """
            INSERT INTO trace_raw (
              session_id, raw_type, external_trace_id, external_observation_id,
              message_index, tool_call_id, raw_payload, payload_size, payload_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                raw_type,
                external_trace_id,
                external_observation_id,
                message_index,
                tool_call_id,
                raw_text,
                len(raw_text.encode("utf-8")),
                digest,
            ),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def clear_imported_raw(self, session_id: str) -> None:
        # Scans are idempotent for a session: keep annotations, replace imported raw and derived steps.
        with self.conn:
            self.conn.execute("DELETE FROM step WHERE session_id = ?", (session_id,))
            self.conn.execute("DELETE FROM trace_raw WHERE session_id = ?", (session_id,))

    def replace_steps(self, session_id: str, steps: list[dict[str, Any]], parser_version: str = "v0") -> None:
        with self.conn:
            self.conn.execute("DELETE FROM step WHERE session_id = ?", (session_id,))
            for i, step in enumerate(steps, start=1):
                self.conn.execute(
                    """
                    INSERT INTO step (
                      session_id, step_index, parent_step_id, external_trace_id, external_observation_id,
                      tool_call_id, raw_input_id, raw_output_id, tool_name, description, input_summary,
                      output_summary, status, category, is_retry, retry_group, error_message, duration_ms,
                      prompt_tokens, completion_tokens, total_tokens
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id,
                        step.get("step_index") or i,
                        step.get("parent_step_id"),
                        step.get("external_trace_id"),
                        step.get("external_observation_id"),
                        step.get("tool_call_id"),
                        step.get("raw_input_id"),
                        step.get("raw_output_id"),
                        step.get("tool_name"),
                        step.get("description"),
                        step.get("input_summary"),
                        step.get("output_summary"),
                        step.get("status", "success"),
                        step.get("category"),
                        1 if step.get("is_retry") else 0,
                        step.get("retry_group"),
                        step.get("error_message"),
                        step.get("duration_ms"),
                        int(step.get("prompt_tokens") or 0),
                        int(step.get("completion_tokens") or 0),
                        int(step.get("total_tokens") or 0),
                    ),
                )
            totals = self.conn.execute(
                """
                SELECT COUNT(*) AS total_steps,
                       SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) AS error_steps,
                       COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens,
                       COALESCE(SUM(completion_tokens), 0) AS completion_tokens,
                       COALESCE(SUM(total_tokens), 0) AS total_tokens
                FROM step WHERE session_id = ?
                """,
                (session_id,),
            ).fetchone()
            self.conn.execute(
                """
                UPDATE session SET
                  total_steps = ?, error_steps = ?, prompt_tokens = ?, completion_tokens = ?,
                  total_tokens = ?, parser_version = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (
                    totals["total_steps"],
                    totals["error_steps"],
                    totals["prompt_tokens"],
                    totals["completion_tokens"],
                    totals["total_tokens"],
                    parser_version,
                    session_id,
                ),
            )

    def replace_trace_io(self, session_id: str, items: list[dict[str, Any]], parser_version: str = "v2") -> None:
        with self.conn:
            self.conn.execute("DELETE FROM trace_io WHERE session_id = ?", (session_id,))
            for item in items:
                self.conn.execute(
                    """
                    INSERT INTO trace_io (
                      session_id, trace_id, observation_id, name, type, status, start_time, end_time,
                      input_json, output_json, metadata_json, usage_json, error_message, raw_id, parser_version
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id,
                        item.get("trace_id"),
                        item.get("observation_id"),
                        item.get("name"),
                        item.get("type"),
                        item.get("status") or "unknown",
                        item.get("start_time"),
                        item.get("end_time"),
                        _to_json(item.get("input_json")) if item.get("input_json") is not None else None,
                        _to_json(item.get("output_json")) if item.get("output_json") is not None else None,
                        _to_json(item.get("metadata_json")) if item.get("metadata_json") is not None else None,
                        _to_json(item.get("usage_json")) if item.get("usage_json") is not None else None,
                        item.get("error_message"),
                        item.get("raw_id"),
                        parser_version,
                    ),
                )

    def list_trace_io(self, session_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM trace_io WHERE session_id = ? ORDER BY id",
            (session_id,),
        ).fetchall()
        items = []
        for row in rows:
            data = dict(row)
            for key in ("input_json", "output_json", "metadata_json", "usage_json"):
                data[key] = _from_json(data[key]) if data.get(key) else None
            items.append(data)
        return items

    def save_session_analysis(
        self,
        session_id: str,
        *,
        markdown_report: str,
        analysis_input: dict[str, Any],
        parser_version: str,
        analysis_version: str,
        model_name: str,
        status: str,
    ) -> None:
        existing = self.conn.execute("SELECT id FROM session_analysis WHERE session_id = ?", (session_id,)).fetchone()
        analysis_id = existing["id"] if existing else _uuid()
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO session_analysis (
                  id, session_id, parser_version, analysis_version, model_name, status,
                  markdown_report, analysis_input_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(session_id) DO UPDATE SET
                  parser_version = excluded.parser_version,
                  analysis_version = excluded.analysis_version,
                  model_name = excluded.model_name,
                  status = excluded.status,
                  markdown_report = excluded.markdown_report,
                  analysis_input_json = excluded.analysis_input_json,
                  updated_at = CURRENT_TIMESTAMP
                """,
                (
                    analysis_id,
                    session_id,
                    parser_version,
                    analysis_version,
                    model_name,
                    status,
                    markdown_report,
                    _to_json(analysis_input),
                ),
            )

    def get_session_analysis(self, session_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM session_analysis WHERE session_id = ?", (session_id,)).fetchone()
        if not row:
            return None
        data = dict(row)
        data["analysis_input_json"] = _from_json(data["analysis_input_json"])
        return data

    def list_sessions(
        self,
        *,
        project_id: str | None = None,
        label: str | None = None,
        status: str | None = None,
        keyword: str | None = None,
        page: int = 1,
        size: int = 50,
    ) -> list[dict[str, Any]]:
        where = []
        params: list[Any] = []
        if project_id:
            where.append("s.project_id = ?")
            params.append(project_id)
        if label:
            where.append("a.label = ?")
            params.append(label)
        if status:
            where.append("s.status = ?")
            params.append(status)
        if keyword:
            where.append(
                "(s.langfuse_session_id LIKE ? OR s.user_query LIKE ? OR s.final_output LIKE ? OR p.name LIKE ?)"
            )
            like = f"%{keyword}%"
            params.extend([like, like, like, like])

        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        limit = max(1, min(int(size), 200))
        offset = max(0, int(page) - 1) * limit
        rows = self.conn.execute(
            f"""
            SELECT s.id, s.project_id, p.name AS project_name, s.langfuse_session_id,
                   s.user_query, s.final_output, s.model_name, s.status,
                   s.total_steps, s.error_steps, s.prompt_tokens, s.completion_tokens,
                   s.total_tokens, s.parser_version, s.session_started_at, s.imported_at, s.updated_at,
                   a.label, a.tags, a.note, a.annotator_name, a.parser_version_at_annotation,
                   CASE
                     WHEN a.parser_version_at_annotation IS NOT NULL
                      AND a.parser_version_at_annotation != s.parser_version
                     THEN 1 ELSE 0
                   END AS annotation_stale
            FROM session s
            JOIN project_config p ON p.id = s.project_id
            LEFT JOIN annotation a ON a.session_id = s.id
            {where_sql}
            ORDER BY COALESCE(s.session_started_at, s.imported_at) DESC
            LIMIT ? OFFSET ?
            """,
            (*params, limit, offset),
        ).fetchall()
        items = []
        for row in rows:
            data = dict(row)
            data["tags"] = _from_json(data["tags"]) if data.get("tags") else []
            data["annotation_stale"] = bool(data.get("annotation_stale"))
            items.append(data)
        return items

    def count_sessions(
        self,
        *,
        project_id: str | None = None,
        label: str | None = None,
        status: str | None = None,
        keyword: str | None = None,
    ) -> int:
        where = []
        params: list[Any] = []
        if project_id:
            where.append("s.project_id = ?")
            params.append(project_id)
        if label:
            where.append("a.label = ?")
            params.append(label)
        if status:
            where.append("s.status = ?")
            params.append(status)
        if keyword:
            where.append(
                "(s.langfuse_session_id LIKE ? OR s.user_query LIKE ? OR s.final_output LIKE ? OR p.name LIKE ?)"
            )
            like = f"%{keyword}%"
            params.extend([like, like, like, like])
        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        row = self.conn.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM session s
            JOIN project_config p ON p.id = s.project_id
            LEFT JOIN annotation a ON a.session_id = s.id
            {where_sql}
            """,
            params,
        ).fetchone()
        return int(row["total"] if row else 0)

    def get_session_detail(self, session_id: str) -> dict[str, Any] | None:
        session = _row_to_dict(
            self.conn.execute(
                """
                SELECT s.*, p.name AS project_name, p.host AS project_host
                FROM session s JOIN project_config p ON p.id = s.project_id
                WHERE s.id = ?
                """,
                (session_id,),
            ).fetchone()
        )
        if not session:
            return None
        steps = self.conn.execute("SELECT * FROM step WHERE session_id = ? ORDER BY step_index", (session_id,)).fetchall()
        session["steps"] = [dict(row) for row in steps]
        return session

    def get_raw_payload(self, raw_id: int) -> Any | None:
        row = self.conn.execute("SELECT raw_payload FROM trace_raw WHERE id = ?", (raw_id,)).fetchone()
        return _from_json(row["raw_payload"]) if row else None

    def list_raw_records(self, session_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT id, raw_type, external_trace_id, external_observation_id, message_index, tool_call_id, raw_payload
            FROM trace_raw
            WHERE session_id = ?
            ORDER BY id
            """,
            (session_id,),
        ).fetchall()
        return [
            {
                "raw_id": row["id"],
                "raw_type": row["raw_type"],
                "external_trace_id": row["external_trace_id"],
                "external_observation_id": row["external_observation_id"],
                "message_index": row["message_index"],
                "tool_call_id": row["tool_call_id"],
                "payload": _from_json(row["raw_payload"]),
            }
            for row in rows
        ]
    def get_annotation(self, session_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM annotation WHERE session_id = ?", (session_id,)).fetchone()
        if not row:
            return None
        data = dict(row)
        data["tags"] = _from_json(data["tags"]) if data.get("tags") else []
        return data

    def save_annotation(self, session_id: str, label: str, tags: list[str], note: str, annotator_name: str) -> None:
        session = self.conn.execute("SELECT parser_version FROM session WHERE id = ?", (session_id,)).fetchone()
        if not session:
            raise ValueError(f"Session not found: {session_id}")
        parser_version = session["parser_version"]
        existing = self.get_annotation(session_id)
        annotation_id = existing["id"] if existing else _uuid()
        tags_json = _to_json(tags or [])
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO annotation (
                  id, session_id, label, tags, note, annotator_name, parser_version_at_annotation, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(session_id) DO UPDATE SET
                  label = excluded.label,
                  tags = excluded.tags,
                  note = excluded.note,
                  annotator_name = excluded.annotator_name,
                  parser_version_at_annotation = excluded.parser_version_at_annotation,
                  updated_at = CURRENT_TIMESTAMP
                """,
                (annotation_id, session_id, label, tags_json, note, annotator_name or "local", parser_version),
            )
            self.conn.execute(
                """
                INSERT INTO annotation_history (
                  session_id, from_label, to_label, from_tags, to_tags, from_note, to_note,
                  annotator_name, parser_version_at_annotation
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    existing["label"] if existing else None,
                    label,
                    _to_json(existing["tags"]) if existing else None,
                    tags_json,
                    existing["note"] if existing else None,
                    note,
                    annotator_name or "local",
                    parser_version,
                ),
            )

    def list_annotation_history(self, session_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM annotation_history WHERE session_id = ? ORDER BY id",
            (session_id,),
        ).fetchall()
        items = []
        for row in rows:
            data = dict(row)
            data["from_tags"] = _from_json(data["from_tags"]) if data.get("from_tags") else []
            data["to_tags"] = _from_json(data["to_tags"]) if data.get("to_tags") else []
            items.append(data)
        return items

    def list_tags(self, keyword: str | None = None, limit: int = 20) -> list[str]:
        rows = self.conn.execute("SELECT tags FROM annotation WHERE tags IS NOT NULL AND tags != ''").fetchall()
        seen: set[str] = set()
        tags: list[str] = []
        for row in rows:
            for tag in _from_json(row["tags"]):
                if keyword and keyword not in tag:
                    continue
                if tag not in seen:
                    seen.add(tag)
                    tags.append(tag)
                if len(tags) >= limit:
                    return tags
        return tags

    def cleanup_old_data(self, retention_days: int, vacuum_after_cleanup: bool = False) -> int:
        threshold_expr = f"datetime('now', '-{int(retention_days)} days')"
        rows = self.conn.execute(
            f"SELECT id FROM session WHERE datetime(imported_at) < {threshold_expr}"
        ).fetchall()
        session_ids = [row["id"] for row in rows]
        if not session_ids:
            return 0
        placeholders = ",".join("?" for _ in session_ids)
        with self.conn:
            self.conn.execute(f"DELETE FROM annotation_history WHERE session_id IN ({placeholders})", session_ids)
            self.conn.execute(f"DELETE FROM annotation WHERE session_id IN ({placeholders})", session_ids)
            self.conn.execute(f"DELETE FROM step WHERE session_id IN ({placeholders})", session_ids)
            self.conn.execute(f"DELETE FROM trace_raw WHERE session_id IN ({placeholders})", session_ids)
            self.conn.execute(f"DELETE FROM session WHERE id IN ({placeholders})", session_ids)
        if vacuum_after_cleanup:
            self.conn.execute("VACUUM")
        return len(session_ids)
