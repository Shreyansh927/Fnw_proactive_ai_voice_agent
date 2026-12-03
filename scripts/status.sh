#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN="$ROOT/.run"
for name in backend agent frontend; do
  pidf="$RUN/$name.pid"
  if [ -f "$pidf" ] && kill -0 "$(cat "$pidf")" 2>/dev/null; then
    echo "$name: running ($(cat "$pidf"))"
  else
    echo "$name: stopped"
  fi
done
echo "ports:"
( lsof -nP -iTCP:8000 -sTCP:LISTEN || true )
( lsof -nP -iTCP:5173 -sTCP:LISTEN || true )
