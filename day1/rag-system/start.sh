#!/usr/bin/env bash
set -euo pipefail
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

PORT="${PORT:-8080}"
HOST="${HOST:-127.0.0.1}"
PID_FILE="runtime/dashboard.pid"
METRICS_FILE="runtime/metrics.json"
LOG_FILE="runtime/dashboard.log"

mkdir -p runtime demo_data

echo "=== RAG Day 1 — start ==="

# Stop duplicate listeners on the dashboard port / previous PID
if [ -f "$PID_FILE" ]; then
  old_pid="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [ -n "${old_pid}" ] && kill -0 "$old_pid" 2>/dev/null; then
    echo "Stopping previous dashboard (pid $old_pid)..."
    kill "$old_pid" 2>/dev/null || true
    sleep 0.5
  fi
  rm -f "$PID_FILE"
fi

if command -v ss >/dev/null 2>&1; then
  if ss -ltnp 2>/dev/null | grep -q ":${PORT} "; then
    echo "Port ${PORT} busy — attempting to free it..."
    if command -v fuser >/dev/null 2>&1; then
      fuser -k "${PORT}/tcp" 2>/dev/null || true
    else
      pids="$(ss -ltnp 2>/dev/null | awk -v p=":${PORT}" '$4 ~ p {print $NF}' | grep -oE '[0-9]+' | sort -u || true)"
      for p in $pids; do kill "$p" 2>/dev/null || true; done
    fi
    sleep 0.5
  fi
fi

# Seed demo documents (non-empty so metrics are never all zeros)
cat > demo_data/intro.txt <<'EOF'
RAG systems retrieve relevant context before generation.
EOF
cat > demo_data/chunking.txt <<'EOF'
Document ingestion is the first stage of a RAG pipeline.
EOF
cat > demo_data/vectors.txt <<'EOF'
Later days will cover embeddings and vector databases.
EOF

if [ ! -d ".venv" ]; then
  echo "Creating virtualenv..."
  python3 -m venv .venv
  ./.venv/bin/pip install --upgrade pip
  ./.venv/bin/pip install .
fi

echo "=== Tests ==="
./.venv/bin/python -m pytest tests/ -q

echo "=== One-shot ingestion demo ==="
./.venv/bin/python - <<'PY'
from src.ingestor import DocumentIngestor
from src.metrics import MetricsStore

store = MetricsStore("runtime/metrics.json")
docs = DocumentIngestor("demo_data").load_with_meta()
snap = store.record_ingestion(docs, demo=False)
print(f"Loaded {snap['documents_loaded']} docs / {snap['total_chars']} chars")
print([d["name"] for d in docs])
PY

echo "=== Starting dashboard on http://${HOST}:${PORT}/ ==="
nohup ./.venv/bin/python -m src.dashboard_server \
  --host "$HOST" \
  --port "$PORT" \
  --data-dir demo_data \
  --metrics-file "$METRICS_FILE" \
  --demo-interval 3 \
  >"$LOG_FILE" 2>&1 &
echo $! > "$PID_FILE"

# Wait for health
for i in 1 2 3 4 5 6 7 8 9 10; do
  if curl -sf "http://${HOST}:${PORT}/health" >/dev/null 2>&1; then
    break
  fi
  sleep 0.4
done

if ! curl -sf "http://${HOST}:${PORT}/health" >/dev/null 2>&1; then
  echo "FAIL: dashboard did not become healthy. See $LOG_FILE"
  exit 1
fi

echo "PID $(cat "$PID_FILE") — dashboard ready"
echo "Open: http://${HOST}:${PORT}/"
curl -s "http://${HOST}:${PORT}/api/metrics" | ./.venv/bin/python -m json.tool | head -40
echo "=== Done ==="
