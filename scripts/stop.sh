#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN="$ROOT/.run"
cd "$ROOT"

for name in frontend agent backend; do
  pidf="$RUN/$name.pid"
  if [ -f "$pidf" ]; then
    pid=$(cat "$pidf")
    if kill -0 "$pid" >/dev/null 2>&1; then
      kill "$pid" || true
      sleep 1
      kill -9 "$pid" >/dev/null 2>&1 || true
      echo "Stopped $name ($pid)"
    else
      echo "$name not running ($pid)"
    fi
    rm -f "$pidf"
  fi
done
