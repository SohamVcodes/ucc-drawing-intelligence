#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
echo "=== UCC Drawing Intelligence - First Time Setup (Linux/macOS) ==="

command -v python3 >/dev/null 2>&1 || { echo "Error: python3 (3.11+) is required."; exit 1; }
command -v node >/dev/null 2>&1 || { echo "Error: Node.js (18+) is required."; exit 1; }
command -v npm >/dev/null 2>&1 || { echo "Error: npm is required."; exit 1; }

if [ ! -d ".venv" ]; then
  echo "Creating Python virtual environment in .venv ..."
  python3 -m venv .venv
fi

.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt

echo "Installing frontend npm dependencies and building UI bundle ..."
(cd frontend && npm install && npm run build)

if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "Created .env from .env.example."
  echo "IMPORTANT: Add your GEMINI_API_KEY in .env (or inside the Settings page after launch)."
fi

echo ""
echo "Setup complete! Run ./run.sh to start the application."
