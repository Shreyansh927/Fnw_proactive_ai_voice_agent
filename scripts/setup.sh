#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [ ! -d .venv ]; then
  python3 -m venv .venv
fi
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r backend/requirements.txt

if [ -f frontend/package.json ]; then
  (cd frontend && npm install)
fi

if [ -f desktop/package.json ]; then
  (cd desktop && npm install)
fi

echo "Setup complete."
