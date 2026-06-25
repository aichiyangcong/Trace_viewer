# Local Trace Viewer V1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` (recommended) or `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local-first Trace Viewer under `Trace_viewer/` that scans multiple Langfuse projects from `APIkey.md`, stores traces in SQLite, shows sessions/steps locally, and supports lightweight annotation.

**Architecture:** This is an independent local tool, not a cowork module. A FastAPI backend owns SQLite storage, Langfuse scanning, parsing, and local APIs; a Vue 3 frontend provides browser UI. V1 uses Langfuse as the only data source, no SSO, no cowork dependency, and no MySQL.

**Tech Stack:** Python 3, FastAPI, SQLAlchemy, SQLite, APScheduler or simple local scheduler, httpx, Vue 3, Vite, Element Plus, Vitest, Pytest.

---

## 0. Product Direction

### V1 Must Build

- Independent codebase under `Trace_viewer/`.
- SQLite is the primary database.
- Langfuse is the only V1 data source.
- Read about 22 Langfuse project keys from local `APIkey.md`.
- Support manual scan and daily scheduled scan across all enabled projects.
- Incrementally import sessions/traces into local SQLite.
- Run SQLite in WAL mode with busy timeout to avoid local read/write lock failures.
- Provide local retention cleanup to prevent unbounded raw data growth.
- Preserve raw trace data and structured parsed steps.
- Provide local web UI for:
  - Project scan status.
  - Session list.
  - Session detail with step timeline.
  - Raw input/output lazy expansion.
  - Local annotation: pass/fail/pending, tags, note, annotator name.
- Support local re-parse from stored raw data.
- Prepare 5.0 extension points for Talk to Agent and AI Report, but do not implement them in V1.

### V1 Will Not Build

- cowork integration.
- MySQL production deployment.
- SSO or enterprise auth.
- deerflow source.
- Dataset/experiment workflow unless later needed.
- OSS/S3 raw storage.
- LLM judge, AI report, or Talk to Agent.
- Multi-user permission system.

---

## 1. Proposed Folder Structure

```text
Trace_viewer/
├── plans/
│   └── local-trace-viewer-v1-plan.md
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── db.py
│   │   ├── models.py
│   │   ├── schemas.py
│   │   ├── repositories.py
│   │   ├── langfuse_client.py
│   │   ├── api_key_loader.py
│   │   ├── scanner.py
│   │   ├── parser.py
│   │   ├── reparse.py
│   │   ├── annotations.py
│   │   └── routers/
│   │       ├── __init__.py
│   │       ├── projects.py
│   │       ├── scan_jobs.py
│   │       ├── sessions.py
│   │       └── annotations.py
│   ├── tests/
│   │   ├── test_api_key_loader.py
│   │   ├── test_parser.py
│   │   ├── test_repositories.py
│   │   ├── test_scanner.py
│   │   └── test_api.py
│   ├── requirements.txt
│   └── README.md
├── frontend/
│   ├── src/
│   │   ├── api/
│   │   │   └── traceViewerApi.js
│   │   ├── views/
│   │   │   ├── ProjectsView.vue
│   │   │   ├── SessionsView.vue
│   │   │   └── SessionDetailView.vue
│   │   ├── components/
│   │   │   ├── StepTimeline.vue
│   │   │   ├── RawJsonViewer.vue
│   │   │   └── AnnotationPanel.vue
│   │   ├── router/
│   │   │   └── index.js
│   │   ├── App.vue
│   │   └── main.js
│   ├── package.json
│   └── README.md
├── data/
│   └── .gitkeep
├── .gitignore
├── APIkey.example.md
├── config.example.yaml
├── run_backend.sh
├── run_frontend.sh
└── README.md
```

---

## 2. Local Configuration

### `APIkey.md` Format

V1 should support a simple markdown format that is easy to edit manually.

Recommended format:

```markdown
# Langfuse API Keys

## project-a
host: https://cloud.langfuse.com
public_key: pk-lf-xxx
secret_key: <your-langfuse-secret-key>
enabled: true

## project-b
host: https://cloud.langfuse.com
public_key: pk-lf-yyy
secret_key: <another-langfuse-secret-key>
enabled: true
```

Implementation requirement:

- Do not commit real `APIkey.md`.
- Commit only `APIkey.example.md`.
- Loader validates required fields: `host`, `public_key`, `secret_key`.
- Loader skips `enabled: false` projects.
- Loader returns structured `ProjectConfig` objects.

### `config.yaml`

Recommended local config:

```yaml
database:
  path: data/trace_viewer.sqlite

scan:
  default_lookback_hours: 24
  page_limit: 100
  max_sessions_per_project: 1000
  max_observations_per_session: 5000
  max_raw_bytes_per_session: 52428800
  retention_days: 30
  vacuum_after_cleanup: true

scheduler:
  enabled: true
  daily_scan_time: "03:00"
  cleanup_time: "04:00"

parser:
  version: v1
  error_markers:
    - Traceback
    - Error:
    - Exception
    - command not found
    - Permission denied

local_user:
  default_annotator: local
```

---

## 3. SQLite Schema

V1 uses SQLite as the primary database.

### `project_config`

Stores imported project metadata without relying on cowork or SSO.

```sql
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
```

### `scan_job`

```sql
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
```

### `session`

```sql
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
  parser_version TEXT NOT NULL DEFAULT 'v1',
  session_started_at TEXT,
  imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(project_id, langfuse_session_id)
);
```

### `trace_raw`

```sql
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
```

### `step`

```sql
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
```

### `annotation`

```sql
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
```

### `annotation_history`

```sql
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
```

---

## 4. Backend API

Base URL: `http://127.0.0.1:8000/api`

### Projects

```http
POST /projects/reload-keys
GET /projects
PUT /projects/{project_id}/enabled
```

### Scan Jobs

```http
POST /scan/run-all
POST /scan/projects/{project_id}/run
GET /scan/jobs
GET /scan/jobs/{job_id}
```

### Maintenance

```http
POST /maintenance/cleanup
```

Cleanup deletes sessions older than `scan.retention_days` and their related raw/step/annotation rows. If `vacuum_after_cleanup` is enabled, VACUUM runs only when no scan job is running.

### Sessions

```http
GET /sessions?project_id=&keyword=&status=&label=&from=&to=&page=1&size=50
GET /sessions/{session_id}
GET /sessions/{session_id}/steps?status=&category=&tool_name=
GET /sessions/{session_id}/steps/{step_id}/raw
POST /sessions/{session_id}/reparse
```

### Annotations

```http
PUT /sessions/{session_id}/annotation
Body: { "label": "pass|fail|pending", "tags": ["..."], "note": "...", "annotator_name": "..." }

GET /sessions/{session_id}/annotation-history
GET /tags?keyword=&limit=20
```

---

## 5. Implementation Tasks

### Task 1: Scaffold Local Project

**Files:**
- Create all folders from section 1.
- Create `Trace_viewer/README.md`
- Create `Trace_viewer/backend/requirements.txt`
- Create `Trace_viewer/config.example.yaml`
- Create `Trace_viewer/APIkey.example.md`
- Create `Trace_viewer/run_backend.sh`
- Create `Trace_viewer/run_frontend.sh`
- Create `Trace_viewer/.gitignore`

- [ ] Create backend and frontend folders.
- [ ] Add backend dependency list: `fastapi`, `uvicorn`, `sqlalchemy`, `pydantic`, `httpx`, `pyyaml`, `apscheduler`, `pytest`.
- [ ] Add example config and API key file.
- [ ] Add `.gitignore` that ignores `APIkey.md`, `config.yaml`, `data/*.sqlite`, `data/*.sqlite-*`, `.env`, `__pycache__/`, `node_modules/`, and build outputs.
- [ ] Add root README explaining local-only architecture.
- [ ] Add run scripts.

**Verification:**

```bash
ls Trace_viewer/backend Trace_viewer/frontend Trace_viewer/data Trace_viewer/plans Trace_viewer/.gitignore
```

Expected: folders exist.

---

### Task 2: SQLite Database and Models

**Files:**
- Create: `Trace_viewer/backend/app/db.py`
- Create: `Trace_viewer/backend/app/models.py`
- Create: `Trace_viewer/backend/app/repositories.py`
- Test: `Trace_viewer/backend/tests/test_repositories.py`

- [ ] Initialize SQLite engine from `config.yaml` or default `data/trace_viewer.sqlite`.
- [ ] Configure SQLAlchemy with `connect_args={"check_same_thread": False, "timeout": 15}`.
- [ ] On database initialization, execute `PRAGMA journal_mode=WAL;` and `PRAGMA busy_timeout=15000;`.
- [ ] Keep write transactions short; scanner should commit per session or bounded chunk, not per entire multi-project scan.
- [ ] Create all tables from section 3.
- [ ] Implement repository methods for projects, scan jobs, sessions, raw rows, steps, annotations.
- [ ] Ensure session upsert is idempotent by `(project_id, langfuse_session_id)`.
- [ ] Ensure session list query does not select `trace_raw.raw_payload`.
- [ ] Implement `get_raw_payload(raw_id)`.
- [ ] Implement `cleanup_old_data(retention_days, vacuum_after_cleanup)` that deletes old sessions and related raw/step/annotation rows; run `VACUUM` only when no scan is active.

**Verification:**

```bash
cd Trace_viewer/backend
pytest tests/test_repositories.py -q
```

Expected: repository tests pass.

---

### Task 3: API Key Loader

**Files:**
- Create: `Trace_viewer/backend/app/api_key_loader.py`
- Create: `Trace_viewer/backend/app/config.py`
- Test: `Trace_viewer/backend/tests/test_api_key_loader.py`

- [ ] Parse `APIkey.md` markdown sections.
- [ ] Validate `host`, `public_key`, `secret_key`.
- [ ] Support `enabled: true/false`.
- [ ] Sync loaded projects into `project_config` table.
- [ ] Never log `secret_key`.

**Verification:**

```bash
cd Trace_viewer/backend
pytest tests/test_api_key_loader.py -q
```

Expected: loader tests pass.

---

### Task 4: Langfuse Client and Scanner

**Files:**
- Create: `Trace_viewer/backend/app/langfuse_client.py`
- Create: `Trace_viewer/backend/app/scanner.py`
- Test: `Trace_viewer/backend/tests/test_scanner.py`

- [ ] Implement Langfuse Basic Auth client.
- [ ] Support paginated session/trace/observation fetching.
- [ ] Use config limits: page limit, max sessions, max observations, max raw bytes.
- [ ] Implement manual scan for one project.
- [ ] Implement scan all enabled projects.
- [ ] Update `scan_job` status and counters.
- [ ] Update `project_config.last_scan_at` after successful project scan.
- [ ] Store raw rows chunk by chunk.
- [ ] Commit writes per session or chunk to reduce SQLite lock duration.
- [ ] Mark oversized sessions failed/partial without crashing process.

**Verification:**

```bash
cd Trace_viewer/backend
pytest tests/test_scanner.py -q
```

Expected: scanner tests pass with mocked Langfuse responses.

---

### Task 5: Parser and Re-parse

**Files:**
- Create: `Trace_viewer/backend/app/parser.py`
- Create: `Trace_viewer/backend/app/reparse.py`
- Test: `Trace_viewer/backend/tests/test_parser.py`

- [ ] Parse Langfuse raw payload into structured steps.
- [ ] Support text, tool call, tool result, error, observation usage.
- [ ] Classify categories: init/explore/execute/analyze/retry/output/error/unknown.
- [ ] Classify status with configurable error markers.
- [ ] Extract prompt/completion/total tokens when available.
- [ ] Generate summaries for input/output without truncating raw data.
- [ ] Implement reparse from existing `trace_raw` without calling Langfuse.
- [ ] Reparse must be idempotent: in one transaction, delete existing `step` rows for the session, insert newly parsed steps, then update `session.parser_version`, `total_steps`, `error_steps`, and token totals.
- [ ] If reparse fails, roll back so the session never contains half-old/half-new steps.

**Verification:**

```bash
cd Trace_viewer/backend
pytest tests/test_parser.py -q
```

Expected: parser and reparse tests pass.

---

### Task 6: FastAPI Backend

**Files:**
- Create: `Trace_viewer/backend/app/main.py`
- Create: `Trace_viewer/backend/app/schemas.py`
- Create: `Trace_viewer/backend/app/routers/projects.py`
- Create: `Trace_viewer/backend/app/routers/scan_jobs.py`
- Create: `Trace_viewer/backend/app/routers/sessions.py`
- Create: `Trace_viewer/backend/app/routers/annotations.py`
- Test: `Trace_viewer/backend/tests/test_api.py`

- [ ] Implement project APIs.
- [ ] Implement scan job APIs.
- [ ] Implement session list/detail/steps/raw/reparse APIs.
- [ ] Implement annotation save/history/tag APIs.
- [ ] No SSO or auth in V1.
- [ ] Allow local CORS for frontend dev server.
- [ ] Add health endpoint.
- [ ] Initialize APScheduler in FastAPI lifespan/startup, not at module import time.
- [ ] Register daily scan job and cleanup job when `scheduler.enabled` is true.
- [ ] On FastAPI shutdown, call `scheduler.shutdown(wait=False)` for graceful cleanup.
- [ ] Avoid duplicate scheduler startup in development reload mode.

**Verification:**

```bash
cd Trace_viewer/backend
pytest tests/test_api.py -q
uvicorn app.main:app --reload
```

Expected: API tests pass and backend starts locally.

---

### Task 7: Frontend Scaffold and API Client

**Files:**
- Create: `Trace_viewer/frontend/package.json`
- Create: `Trace_viewer/frontend/src/main.js`
- Create: `Trace_viewer/frontend/src/App.vue`
- Create: `Trace_viewer/frontend/src/router/index.js`
- Create: `Trace_viewer/frontend/src/api/traceViewerApi.js`

- [ ] Create Vite Vue app structure.
- [ ] Add Element Plus.
- [ ] Add routes: `/projects`, `/sessions`, `/sessions/:id`.
- [ ] Implement API client for all backend APIs.
- [ ] Add simple layout sidebar.

**Verification:**

```bash
cd Trace_viewer/frontend
npm install
npm run dev
```

Expected: frontend starts locally.

---

### Task 8: Projects and Scan UI

**Files:**
- Create: `Trace_viewer/frontend/src/views/ProjectsView.vue`

- [ ] Show loaded projects.
- [ ] Show enabled/disabled status.
- [ ] Reload keys from `APIkey.md`.
- [ ] Trigger scan all.
- [ ] Trigger scan one project.
- [ ] Show recent scan jobs and errors.

**Verification:**

Manual check:

```bash
open http://127.0.0.1:5173/projects
```

Expected: projects and scan controls render.

---

### Task 9: Sessions List UI

**Files:**
- Create: `Trace_viewer/frontend/src/views/SessionsView.vue`

- [ ] Show sessions with project, query, output, status, label, step count, error count, time.
- [ ] Filters: project, keyword, status, label, date range.
- [ ] Add Element Plus `el-pagination` linked to API `page`, `size`, and `total`.
- [ ] Link to session detail.
- [ ] Avoid loading raw payload in list.

**Verification:**

Manual check:

```bash
open http://127.0.0.1:5173/sessions
```

Expected: session table renders and filters work.

---

### Task 10: Session Detail, Steps, Raw, Annotation

**Files:**
- Create: `Trace_viewer/frontend/src/views/SessionDetailView.vue`
- Create: `Trace_viewer/frontend/src/components/StepTimeline.vue`
- Create: `Trace_viewer/frontend/src/components/RawJsonViewer.vue`
- Create: `Trace_viewer/frontend/src/components/AnnotationPanel.vue`

- [ ] Show session metadata.
- [ ] Show step timeline.
- [ ] Support step filters.
- [ ] Lazy load raw input/output only on expand.
- [ ] Use `shallowRef` or `markRaw` for raw JSON.
- [ ] Show annotation panel.
- [ ] Save annotation with local annotator name.
- [ ] Show annotation history.
- [ ] Trigger reparse.
- [ ] Show parser-version stale annotation warning.

**Verification:**

Manual check:

```bash
open http://127.0.0.1:5173/sessions/<session_id>
```

Expected: detail page loads, raw expands, annotations save, reparse works.

---

## 6. V1 Acceptance Checklist

- [ ] `APIkey.md` with multiple projects can be parsed and loaded.
- [ ] `.gitignore` prevents `APIkey.md`, `config.yaml`, and SQLite files from being committed.
- [ ] SQLite runs with WAL and busy timeout; concurrent scan + list query does not raise `database is locked`.
- [ ] Scan all enabled projects imports sessions incrementally.
- [ ] Langfuse API calls are paginated and bounded by config limits.
- [ ] SQLite stores project, scan job, session, raw, step, annotation, history.
- [ ] Session list never loads raw payload.
- [ ] Session detail can expand raw input/output lazily.
- [ ] Reparse rebuilds steps from SQLite raw data without calling Langfuse.
- [ ] Reparse deletes old steps and inserts new steps transactionally without duplicates.
- [ ] Annotation records parser version and shows stale warning after reparse.
- [ ] Raw JSON does not enter deep Vue reactivity.
- [ ] Backend tests pass.
- [ ] Frontend sessions list includes working pagination controls.
- [ ] Cleanup removes old data according to `retention_days` without interrupting active scans.
- [ ] Frontend starts locally.

---

## 7. 5.0 Extension Notes

V1 should leave clean extension points for later:

- `backend/app/report_service.py`: AI report generation over sessions and annotations.
- `backend/app/agent_chat.py`: Talk to Agent over a selected session or filtered result set.
- Frontend future pages:
  - `/reports`
  - `/sessions/:id/chat`

Do not implement these in V1.
