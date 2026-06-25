# Local Trace Viewer V0 Validation Slice Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` or TDD task execution. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Validate the riskiest end-to-end path with real Langfuse data: load 1-2 projects from `APIkey.md`, manually scan a small number of sessions, store raw + basic steps in SQLite, expose `/sessions` and `/sessions/{id}`, and show them in a minimal frontend with raw JSON expansion.

**Architecture:** V0 is a minimal local slice inside `Trace_viewer/`. It uses FastAPI + SQLite + httpx on the backend and a tiny Vue/Vite frontend. It intentionally skips scheduler, annotation, reparse, cleanup, project management UI, and full parser sophistication.

**Tech Stack:** Python 3, FastAPI, SQLAlchemy, SQLite WAL, httpx, Pytest, Vue 3, Vite.

---

## V0 Scope

### Build

- [ ] Read `APIkey.md` and load the first 1-2 enabled Langfuse projects.
- [ ] Provide manual scan endpoint.
- [ ] Pull a small bounded number of Langfuse sessions/traces/observations.
- [ ] Write project/session/raw/step rows to SQLite.
- [ ] Parse basic steps from raw observations/messages.
- [ ] Provide backend APIs:
  - `POST /api/scan/run-once`
  - `GET /api/sessions`
  - `GET /api/sessions/{session_id}`
  - `GET /api/sessions/{session_id}/steps/{step_id}/raw`
- [ ] Provide frontend pages:
  - Sessions list.
  - Session detail.
  - Raw JSON expand.

### Skip

- [ ] Daily scheduler.
- [ ] Annotation.
- [ ] Reparse.
- [ ] Cleanup/retention.
- [ ] Full V1 UI polish.
- [ ] deerflow.
- [ ] cowork integration.

---

## V0 File Set

### Backend

- `Trace_viewer/backend/app/main.py`
- `Trace_viewer/backend/app/config.py`
- `Trace_viewer/backend/app/db.py`
- `Trace_viewer/backend/app/api_key_loader.py`
- `Trace_viewer/backend/app/repositories.py`
- `Trace_viewer/backend/app/langfuse_client.py`
- `Trace_viewer/backend/app/parser.py`
- `Trace_viewer/backend/app/scanner.py`
- `Trace_viewer/backend/tests/test_api_key_loader.py`
- `Trace_viewer/backend/tests/test_parser.py`
- `Trace_viewer/backend/tests/test_repositories.py`

### Frontend

- `Trace_viewer/frontend/package.json`
- `Trace_viewer/frontend/index.html`
- `Trace_viewer/frontend/src/main.js`
- `Trace_viewer/frontend/src/App.vue`
- `Trace_viewer/frontend/src/api.js`

### Root

- `Trace_viewer/.gitignore`
- `Trace_viewer/APIkey.example.md`
- `Trace_viewer/config.example.yaml`
- `Trace_viewer/backend/requirements.txt`

---

## V0 Tasks

### Task 1: Scaffold and config

- [ ] Create backend/frontend folders.
- [ ] Create `.gitignore` protecting `APIkey.md`, `config.yaml`, SQLite files, `.env`, `node_modules`.
- [ ] Create example config and API key files.
- [ ] Create backend requirements.

### Task 2: SQLite and repositories

- [ ] Initialize SQLite with WAL and busy timeout.
- [ ] Create minimal tables: `project_config`, `session`, `trace_raw`, `step`.
- [ ] Implement repository upsert/list/detail/raw methods.
- [ ] Test repository idempotent session upsert and raw fetch.

### Task 3: API key loader

- [ ] Parse markdown `APIkey.md`.
- [ ] Load first 1-2 enabled projects.
- [ ] Test parser skips disabled project and validates required fields.

### Task 4: Parser

- [ ] Parse basic Langfuse observation/message payloads into steps.
- [ ] Extract tool name, input/output summary, status, token usage when available.
- [ ] Test basic text/tool/error cases with fixtures.

### Task 5: Langfuse scan

- [ ] Implement bounded Langfuse client.
- [ ] Implement `run_once(max_projects=2, max_sessions_per_project=5)`.
- [ ] Store raw and parsed steps.
- [ ] Handle API failures per project without crashing all scan.

### Task 6: Backend API

- [ ] `POST /api/scan/run-once`.
- [ ] `GET /api/sessions`.
- [ ] `GET /api/sessions/{session_id}`.
- [ ] `GET /api/sessions/{session_id}/steps/{step_id}/raw`.

### Task 7: Minimal frontend

- [ ] Show sessions list.
- [ ] Click session to show detail.
- [ ] Show steps.
- [ ] Expand raw JSON.

---

## V0 Acceptance

- [ ] Backend tests pass.
- [ ] `POST /api/scan/run-once` imports at least one real Langfuse session when valid keys exist.
- [ ] `GET /api/sessions` returns imported sessions.
- [ ] `GET /api/sessions/{id}` returns steps.
- [ ] Raw JSON expansion works.
- [ ] Frontend displays sessions and detail locally.
