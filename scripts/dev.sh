#!/usr/bin/env bash
# Start the API and the dashboard together for local development.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -d .venv ]; then
  python3 -m venv .venv
  .venv/bin/pip install -e ".[dev,desktop]"
fi

if [ ! -d apps/dashboard/node_modules ]; then
  (cd apps/dashboard && npm install)
fi

.venv/bin/nova serve &
API_PID=$!
trap 'kill $API_PID 2>/dev/null || true' EXIT

(cd apps/dashboard && NOVA_API_URL=http://127.0.0.1:8765 npm run dev)
