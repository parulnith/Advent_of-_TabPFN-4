#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ ! -f data/india_ev/historical.csv ]; then
  uv run python fetch_data.py
fi

echo "Starting VoltYatra backend on http://127.0.0.1:8000 ..."
uv run uvicorn app.server:app --host 127.0.0.1 --port 8000 &
BACK_PID=$!

trap "kill $BACK_PID 2>/dev/null || true" EXIT

echo "Starting VoltYatra UI on http://localhost:5173 ..."
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
