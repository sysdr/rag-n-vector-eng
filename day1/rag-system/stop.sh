#!/usr/bin/env bash
set -euo pipefail
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

PORT="${PORT:-8080}"
PID_FILE="runtime/dashboard.pid"

echo "=== RAG Day 1 — stop ==="

if [ -f "$PID_FILE" ]; then
  pid="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [ -n "${pid}" ] && kill -0 "$pid" 2>/dev/null; then
    echo "Stopping dashboard pid $pid"
    kill "$pid" 2>/dev/null || true
    sleep 0.3
    kill -9 "$pid" 2>/dev/null || true
  fi
  rm -f "$PID_FILE"
fi

# Sweep any leftover dashboard processes for this project
pkill -f "src.dashboard_server" 2>/dev/null || true

if command -v ss >/dev/null 2>&1; then
  leftovers="$(ss -ltnp 2>/dev/null | grep ":${PORT} " || true)"
  if [ -n "$leftovers" ]; then
    echo "Warning: something still listening on :${PORT}"
    echo "$leftovers"
  else
    echo "Port ${PORT} is free."
  fi
fi

echo "Cleanup complete."
