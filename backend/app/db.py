from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS project_config (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  host TEXT NOT NULL,
  public_key TEXT NOT NULL,
  secret_key TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  last_scan_at TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS session (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,
  langfuse_session_id TEXT NOT NULL,
  user_query TEXT,
  final_output TEXT,
  model_name TEXT,
  status TEXT NOT NULL DEFAULT 'unknown',
  total_steps INTEGER NOT NULL DEFAULT 0,
  error_steps INTEGER NOT NULL DEFAULT 0,
  prompt_tokens INTEGER NOT NULL DEFAULT 0,
  completion_tokens INTEGER NOT NULL DEFAULT 0,
  total_tokens INTEGER NOT NULL DEFAULT 0,
  parser_version TEXT NOT NULL DEFAULT 'v0',
  session_started_at TEXT,
  imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(project_id, langfuse_session_id)
);

CREATE TABLE IF NOT EXISTS scan_job (
  id TEXT PRIMARY KEY,
  project_id TEXT,
  status TEXT NOT NULL DEFAULT 'pending',
  scan_type TEXT NOT NULL DEFAULT 'manual',
  started_at TEXT,
  finished_at TEXT,
  from_time TEXT,
  to_time TEXT,
  scanned_sessions INTEGER NOT NULL DEFAULT 0,
  imported_sessions INTEGER NOT NULL DEFAULT 0,
  failed_sessions INTEGER NOT NULL DEFAULT 0,
  error_message TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_scan_job_created ON scan_job(created_at);
CREATE INDEX IF NOT EXISTS idx_scan_job_status ON scan_job(status);

CREATE TABLE IF NOT EXISTS trace_raw (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT NOT NULL,
  raw_type TEXT NOT NULL,
  external_trace_id TEXT,
  external_observation_id TEXT,
  message_index INTEGER,
  tool_call_id TEXT,
  raw_payload TEXT NOT NULL,
  payload_size INTEGER NOT NULL DEFAULT 0,
  payload_hash TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_trace_raw_session ON trace_raw(session_id);
CREATE INDEX IF NOT EXISTS idx_trace_raw_trace ON trace_raw(external_trace_id);
CREATE INDEX IF NOT EXISTS idx_trace_raw_tool_call ON trace_raw(session_id, tool_call_id);

CREATE TABLE IF NOT EXISTS step (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT NOT NULL,
  step_index INTEGER NOT NULL,
  parent_step_id INTEGER,
  external_trace_id TEXT,
  external_observation_id TEXT,
  tool_call_id TEXT,
  raw_input_id INTEGER,
  raw_output_id INTEGER,
  tool_name TEXT,
  description TEXT,
  input_summary TEXT,
  output_summary TEXT,
  status TEXT NOT NULL DEFAULT 'success',
  category TEXT,
  is_retry INTEGER NOT NULL DEFAULT 0,
  retry_group TEXT,
  error_message TEXT,
  duration_ms INTEGER,
  prompt_tokens INTEGER NOT NULL DEFAULT 0,
  completion_tokens INTEGER NOT NULL DEFAULT 0,
  total_tokens INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(session_id, step_index)
);

CREATE INDEX IF NOT EXISTS idx_step_session ON step(session_id);
CREATE INDEX IF NOT EXISTS idx_step_status ON step(status);
CREATE INDEX IF NOT EXISTS idx_step_category ON step(category);

CREATE TABLE IF NOT EXISTS trace_io (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT NOT NULL,
  trace_id TEXT,
  observation_id TEXT,
  name TEXT,
  type TEXT,
  status TEXT NOT NULL DEFAULT 'unknown',
  start_time TEXT,
  end_time TEXT,
  input_json TEXT,
  output_json TEXT,
  metadata_json TEXT,
  usage_json TEXT,
  error_message TEXT,
  raw_id INTEGER,
  parser_version TEXT NOT NULL DEFAULT 'v2',
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_trace_io_session ON trace_io(session_id);
CREATE INDEX IF NOT EXISTS idx_trace_io_trace ON trace_io(trace_id);
CREATE INDEX IF NOT EXISTS idx_trace_io_observation ON trace_io(observation_id);

CREATE TABLE IF NOT EXISTS session_analysis (
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL UNIQUE,
  parser_version TEXT NOT NULL,
  analysis_version TEXT NOT NULL,
  model_name TEXT,
  status TEXT NOT NULL DEFAULT 'success',
  markdown_report TEXT NOT NULL,
  analysis_input_json TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_session_analysis_session ON session_analysis(session_id);

CREATE TABLE IF NOT EXISTS annotation (
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL UNIQUE,
  label TEXT NOT NULL DEFAULT 'pending',
  tags TEXT,
  note TEXT,
  annotator_name TEXT NOT NULL DEFAULT 'local',
  parser_version_at_annotation TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS annotation_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT NOT NULL,
  from_label TEXT,
  to_label TEXT NOT NULL,
  from_tags TEXT,
  to_tags TEXT,
  from_note TEXT,
  to_note TEXT,
  annotator_name TEXT NOT NULL DEFAULT 'local',
  parser_version_at_annotation TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_annotation_session ON annotation(session_id);
CREATE INDEX IF NOT EXISTS idx_annotation_history_session ON annotation_history(session_id);
"""


def init_db(path: str | Path) -> sqlite3.Connection:
    db_path = Path(path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        db_path,
        timeout=15,
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=15000;")
    conn.executescript(SCHEMA)
    conn.commit()
    return conn
