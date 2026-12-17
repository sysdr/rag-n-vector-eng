#!/usr/bin/env bash
set -euo pipefail
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

PORT="${PORT:-8081}"
HOST="${HOST:-127.0.0.1}"
PID_FILE="runtime/dashboard.pid"
METRICS_FILE="runtime/metrics.json"
LOG_FILE="runtime/dashboard.log"
CHUNK_SIZE="${CHUNK_SIZE:-220}"
OVERLAP="${OVERLAP:-40}"

mkdir -p runtime demo_data

echo "=== RAG Day 2 — start ==="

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

# Also stop any leftover Day-2 dashboard processes for this project path
pkill -f "${PWD}/.*src.dashboard_server" 2>/dev/null || true
pkill -f "src.dashboard_server --port ${PORT}" 2>/dev/null || true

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

# Seed longer demo documents so chunking produces multiple overlapping passages
cat > demo_data/refund_policy.txt <<'EOF'
Customers may request a refund within 30 days of purchase.
Refunds are processed within 5 business days after approval.
Digital goods that have been downloaded are only eligible if defective.
Contact support with your order ID to start the refund workflow.
Keep your receipt and describe the issue clearly for faster review.
EOF
cat > demo_data/cancellation.txt <<'EOF'
Subscriptions can be cancelled any time from the billing portal.
Cancellation stops future renewals but does not issue a prorated refund
unless required by local consumer law. Access continues until the end of
the current billing period after cancellation is confirmed.
EOF
cat > demo_data/pricing.txt <<'EOF'
Starter plan is $19 per month for small teams.
Pro plan is $49 per month and includes priority support plus higher
ingestion quotas for RAG workloads. Enterprise pricing is available
for multi-region deployments and dedicated vector capacity.
EOF

if [ ! -d ".venv" ]; then
  echo "Creating virtualenv..."
  python3 -m venv .venv
  ./.venv/bin/pip install --upgrade pip
  ./.venv/bin/pip install .
fi

echo "=== Tests ==="
./.venv/bin/python -m pytest tests/ -q

echo "=== One-shot chunking demo ==="
./.venv/bin/python - <<PY
from src.chunker import ingest_and_chunk
from src.metrics import MetricsStore

docs, passages = ingest_and_chunk(
    "demo_data", chunk_size=${CHUNK_SIZE}, overlap=${OVERLAP}
)
store = MetricsStore("runtime/metrics.json")
snap = store.record_chunking(
    [{"doc_id": d.doc_id, "source": d.source, "chars": len(d.raw_text), "preview": d.raw_text[:80]} for d in docs],
    [p.to_dict() for p in passages],
    chunk_size=${CHUNK_SIZE},
    overlap=${OVERLAP},
    demo=False,
)
print(f"Loaded {snap['documents_loaded']} docs -> {snap['total_chunks']} chunks")
print(f"avg_chunk_size={snap['avg_chunk_size']} chunk_size={snap['chunk_size']} overlap={snap['overlap']}")
for d in docs:
    count = sum(1 for p in passages if p.doc_id == d.doc_id)
    print(f"  {d.doc_id}: {count} passages / {len(d.raw_text)} chars")
PY

echo "=== Starting dashboard on http://${HOST}:${PORT}/ ==="
export PYTHONUNBUFFERED=1
: > "$LOG_FILE"
nohup env PYTHONUNBUFFERED=1 ./.venv/bin/python -u -m src.dashboard_server \
  --host "$HOST" \
  --port "$PORT" \
  --data-dir demo_data \
  --metrics-file "$METRICS_FILE" \
  --chunk-size "$CHUNK_SIZE" \
  --overlap "$OVERLAP" \
  --demo-interval 3 \
  >>"$LOG_FILE" 2>&1 &
echo $! > "$PID_FILE"
disown "$(cat "$PID_FILE")" 2>/dev/null || true

# Wait for health + listening socket
for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
  if curl -sf "http://${HOST}:${PORT}/health" >/dev/null 2>&1; then
    break
  fi
  # Fail fast if process died
  if ! kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
    echo "FAIL: dashboard process exited. See $LOG_FILE"
    cat "$LOG_FILE" || true
    exit 1
  fi
  sleep 0.4
done

if ! curl -sf "http://${HOST}:${PORT}/health" >/dev/null 2>&1; then
  echo "FAIL: dashboard did not become healthy. See $LOG_FILE"
  cat "$LOG_FILE" || true
  exit 1
fi

echo "PID $(cat "$PID_FILE") — dashboard ready"
echo "Open: http://${HOST}:${PORT}/"
curl -s "http://${HOST}:${PORT}/api/metrics" | ./.venv/bin/python -m json.tool | head -50
echo "=== Done ==="
