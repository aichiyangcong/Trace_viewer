# Local Trace Viewer

Local-first Trace Viewer for validating Langfuse traces without cowork, SSO, or MySQL.

## V0

V0 validates the minimum end-to-end path:

1. Load 1-2 Langfuse projects from `APIkey.md`.
2. Manually run a bounded scan.
3. Store sessions, raw observations, and parsed steps in SQLite.
4. Expose local HTTP APIs.
5. Show sessions and session detail in a minimal Vue frontend.
6. Expand raw JSON lazily.

## Setup

```bash
cp APIkey.example.md APIkey.md
cp config.example.yaml config.yaml
```

Edit `APIkey.md` with real Langfuse keys. This file is ignored by git.

## Backend

```bash
./run_backend.sh
```

Backend API: `http://127.0.0.1:8000/api`

## Frontend

```bash
cd frontend
npm install
../run_frontend.sh
```

Frontend defaults to `http://127.0.0.1:5173`.

## Tests

```bash
cd backend
PYTHONPATH=. python3 -m unittest discover -v
```
