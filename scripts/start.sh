#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN="$ROOT/.run"
LOG="$ROOT/logs"
mkdir -p "$RUN" "$LOG"
cd "$ROOT"
export PYTHONPATH="$(pwd)${PYTHONPATH:+:$PYTHONPATH}"

if [ -f .env ]; then set -a; source .env; set +a; fi
BACKEND_PORT="${BACKEND_PORT:-8000}"

if lsof -ti tcp:$BACKEND_PORT >/dev/null 2>&1; then
  PID=$(lsof -ti tcp:$BACKEND_PORT | head -n1)
  echo "Port $BACKEND_PORT is already in use by PID $PID. Refusing to kill unrelated process." >&2
  exit 1
fi

if [ -f .venv/bin/activate ]; then source .venv/bin/activate; fi

nohup python -m uvicorn app.main:app --app-dir backend --host ${BACKEND_HOST:-0.0.0.0} --port $BACKEND_PORT > "$LOG/backend.log" 2>&1 & echo $! > "$RUN/backend.pid"
nohup python -m backend.app.agents.voice_agent dev > "$LOG/agent.log" 2>&1 & echo $! > "$RUN/agent.pid"
(cd frontend && nohup npm run dev -- --host 0.0.0.0 --port 5173 > "$LOG/frontend.log" 2>&1 & echo $! > "$RUN/frontend.pid")

echo "Started. Backend:$BACKEND_PORT Frontend:5173"
echo "Logs: $LOG"
