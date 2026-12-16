#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "Created .env from .env.example. Add your GEMINI_API_KEY in Settings or .env."
fi

PY_EXE="python3"
if [ -x ".venv/bin/python" ]; then
  PY_EXE=".venv/bin/python"
fi

if [ ! -f "frontend/dist/index.html" ]; then
  echo "frontend/dist not found. Building frontend UI..."
  (cd frontend && npm install && npm run build)
fi

echo "Starting UCC Drawing Intelligence at http://127.0.0.1:8000 ..."
"$PY_EXE" -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
