#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
. .venv/bin/activate
cd backend
PYTHONPATH=. python -m app.main --host 127.0.0.1 --port 8000 --db ../data/trace_viewer.sqlite --api-key ../APIkey.md --frontend-dist ../frontend/dist
