#!/usr/bin/env bash
# Starts the accelerator in dev mode (macOS/Linux). Backend :8000, UI :5173
set -e
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT/backend"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements-dev.txt
.venv/bin/python -m uvicorn app.main:app --reload --port 8000 &
API_PID=$!
trap "kill $API_PID" EXIT
cd "$ROOT/frontend"
[ -d node_modules ] || npm install
npm run dev
