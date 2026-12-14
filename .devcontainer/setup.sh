#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

echo "==> Creating Python virtual environment"
python -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/pip install -e ".[dev,desktop]"

echo "==> Installing dashboard dependencies"
if [ -f apps/dashboard/package-lock.json ]; then
  (cd apps/dashboard && npm ci)
else
  (cd apps/dashboard && npm install)
fi

echo "==> Preparing local configuration"
if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from .env.example. Add an AI provider key before chatting."
fi

echo "==> Running the test suite (no network or AI keys needed)"
.venv/bin/python -m pytest -q

cat <<'EOF'

QUADTON NOVA development environment is ready.

  source .venv/bin/activate
  nova serve                     # API at http://127.0.0.1:8765
  cd apps/dashboard && npm run dev   # dashboard at http://127.0.0.1:3000

Notes:
  - Codespaces is a Linux container, not a desktop Windows/Linux session.
    GUI automation and PySide6 windows need a real desktop machine.
  - Provider keys belong in .env (or Codespaces secrets), never in git.
EOF
