#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../backend"
if [ ! -d .venv ]; then
  echo "Creating virtualenv (needs Python 3.11+)..."
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements-dev.txt
fi
if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created backend/.env. Add your ANTHROPIC_API_KEY, then re-run."
  exit 1
fi
exec .venv/bin/uvicorn app.api.main:app --reload --port 8000
