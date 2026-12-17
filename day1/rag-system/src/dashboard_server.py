#!/usr/bin/env python3
"""HTTP dashboard + JSON metrics API for Day 1 document ingestion."""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.ingestor import DocumentIngestor
from src.metrics import MetricsStore

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>RAG Day 1 — Ingestion Dashboard</title>
  <style>
    :root {
      --bg: #0b1220;
      --panel: #121a2b;
      --line: #243049;
      --text: #e8eefc;
      --muted: #93a4c3;
      --accent: #3dd6c6;
      --warn: #f6c945;
      --bad: #ff6b6b;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: "IBM Plex Sans", "Segoe UI", sans-serif;
      background:
        radial-gradient(1200px 600px at 10% -10%, #1a2744 0%, transparent 55%),
        radial-gradient(900px 500px at 100% 0%, #12353a 0%, transparent 50%),
        var(--bg);
      color: var(--text);
      min-height: 100vh;
    }
    header {
      padding: 28px 32px 8px;
      border-bottom: 1px solid var(--line);
    }
    header h1 { margin: 0 0 6px; font-size: 1.7rem; letter-spacing: 0.02em; }
    header p { margin: 0; color: var(--muted); }
    .wrap { padding: 24px 32px 40px; max-width: 1200px; margin: 0 auto; }
    .metrics {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      gap: 14px;
      margin-bottom: 22px;
    }
    .card {
      background: linear-gradient(180deg, #152038, var(--panel));
      border: 1px solid var(--line);
      border-radius: 14px;
      padding: 16px 18px;
    }
    .card .label { color: var(--muted); font-size: 0.85rem; margin-bottom: 8px; }
    .card .value { font-size: 1.8rem; font-weight: 700; color: var(--accent); }
    .status-running { color: var(--accent); }
    .status-idle { color: var(--warn); }
    .status-error { color: var(--bad); }
    .grid {
      display: grid;
      grid-template-columns: 1.2fr 1fr;
      gap: 16px;
    }
    @media (max-width: 900px) { .grid { grid-template-columns: 1fr; } }
    table { width: 100%; border-collapse: collapse; }
    th, td {
      text-align: left;
      padding: 10px 8px;
      border-bottom: 1px solid var(--line);
      font-size: 0.92rem;
    }
    th { color: var(--muted); font-weight: 600; }
    .bar {
      height: 10px;
      background: #1c2942;
      border-radius: 999px;
      overflow: hidden;
      margin-top: 10px;
    }
    .bar > span {
      display: block;
      height: 100%;
      background: linear-gradient(90deg, #2bbbad, #6ee7b7);
      width: 0%;
      transition: width 0.4s ease;
    }
    .footer {
      margin-top: 18px;
      color: var(--muted);
      font-size: 0.85rem;
    }
    code { color: var(--accent); }
  </style>
</head>
<body>
  <header>
    <h1>RAG System — Day 1 Ingestion</h1>
    <p>Live document ingestion metrics (demo + real runs)</p>
  </header>
  <div class="wrap">
    <div class="metrics" id="metrics"></div>
    <div class="grid">
      <div class="card">
        <div class="label">Ingested documents</div>
        <table>
          <thead><tr><th>File</th><th>Chars</th><th>Preview</th></tr></thead>
          <tbody id="docs"></tbody>
        </table>
        <div class="bar"><span id="loadbar"></span></div>
      </div>
      <div class="card">
        <div class="label">Recent ingestion history</div>
        <table>
          <thead><tr><th>Time</th><th>Docs</th><th>Chars</th><th>Mode</th></tr></thead>
          <tbody id="history"></tbody>
        </table>
      </div>
    </div>
    <p class="footer">Auto-refresh every 2s · API <code>/api/metrics</code></p>
  </div>
  <script>
    const fmt = (n) => Number(n || 0).toLocaleString();
    const ago = (ts) => {
      if (!ts) return "—";
      const s = Math.max(0, Math.floor(Date.now()/1000 - ts));
      if (s < 60) return s + "s ago";
      return Math.floor(s/60) + "m " + (s%60) + "s ago";
    };
    async function refresh() {
      try {
        const res = await fetch("/api/metrics");
        const m = await res.json();
        const statusClass = "status-" + (m.status || "idle");
        document.getElementById("metrics").innerHTML = `
          <div class="card"><div class="label">Status</div><div class="value ${statusClass}">${m.status || "idle"}</div></div>
          <div class="card"><div class="label">Documents loaded</div><div class="value">${fmt(m.documents_loaded)}</div></div>
          <div class="card"><div class="label">Files scanned</div><div class="value">${fmt(m.files_scanned)}</div></div>
          <div class="card"><div class="label">Total characters</div><div class="value">${fmt(m.total_chars)}</div></div>
          <div class="card"><div class="label">Avg doc length</div><div class="value">${fmt(m.avg_doc_length)}</div></div>
          <div class="card"><div class="label">Ingestion runs</div><div class="value">${fmt(m.ingestion_runs)}</div></div>
          <div class="card"><div class="label">Demo cycles</div><div class="value">${fmt(m.demo_cycles)}</div></div>
          <div class="card"><div class="label">Last run</div><div class="value" style="font-size:1.1rem">${ago(m.last_run_at)}</div></div>
        `;
        const docs = m.documents || [];
        document.getElementById("docs").innerHTML = docs.length
          ? docs.map(d => `<tr><td>${d.name}</td><td>${fmt(d.chars)}</td><td>${(d.preview||"").slice(0,80)}</td></tr>`).join("")
          : `<tr><td colspan="3">Waiting for ingestion…</td></tr>`;
        const hist = (m.history || []).slice().reverse().slice(0, 12);
        document.getElementById("history").innerHTML = hist.length
          ? hist.map(h => `<tr><td>${ago(h.ts)}</td><td>${fmt(h.documents_loaded)}</td><td>${fmt(h.total_chars)}</td><td>${h.demo ? "demo" : "run"}</td></tr>`).join("")
          : `<tr><td colspan="4">No history yet</td></tr>`;
        const width = Math.min(100, (m.documents_loaded || 0) * 20);
        document.getElementById("loadbar").style.width = width + "%";
      } catch (e) {
        document.getElementById("metrics").innerHTML =
          `<div class="card"><div class="label">Error</div><div class="value status-error">API unreachable</div></div>`;
      }
    }
    refresh();
    setInterval(refresh, 2000);
  </script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    store: MetricsStore

    def log_message(self, fmt: str, *args) -> None:  # quieter access log
        return

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path in ("/", "/index.html", "/dashboard"):
            body = DASHBOARD_HTML.encode("utf-8")
            self._send(200, body, "text/html; charset=utf-8")
            return
        if path == "/api/metrics":
            payload = json.dumps(self.store.snapshot()).encode("utf-8")
            self._send(200, payload, "application/json")
            return
        if path == "/health":
            payload = json.dumps({"status": "ok"}).encode("utf-8")
            self._send(200, payload, "application/json")
            return
        self._send(404, b'{"error":"not found"}', "application/json")


def run_demo_loop(store: MetricsStore, data_dir: Path, interval: float) -> None:
    while True:
        try:
            store.mark_started()
            ingestor = DocumentIngestor(str(data_dir))
            docs = ingestor.load_with_meta()
            store.record_ingestion(docs, demo=True)
        except Exception as exc:  # noqa: BLE001
            store.record_ingestion([], demo=True, error=str(exc))
        time.sleep(interval)


def main() -> None:
    parser = argparse.ArgumentParser(description="RAG Day 1 dashboard")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--data-dir", default=str(ROOT / "demo_data"))
    parser.add_argument("--metrics-file", default=str(ROOT / "runtime" / "metrics.json"))
    parser.add_argument("--demo-interval", type=float, default=3.0)
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    if not any(data_dir.glob("*.txt")):
        (data_dir / "intro.txt").write_text(
            "RAG systems retrieve relevant context before generation.\n",
            encoding="utf-8",
        )
        (data_dir / "chunking.txt").write_text(
            "Document ingestion is the first stage of a RAG pipeline.\n",
            encoding="utf-8",
        )
        (data_dir / "vectors.txt").write_text(
            "Later days will cover embeddings and vector databases.\n",
            encoding="utf-8",
        )

    store = MetricsStore(args.metrics_file)
    store.mark_started()
    # Seed metrics immediately so the dashboard is never stuck at zeros.
    try:
        store.record_ingestion(DocumentIngestor(str(data_dir)).load_with_meta(), demo=True)
    except Exception as exc:  # noqa: BLE001
        store.record_ingestion([], demo=True, error=str(exc))

    demo = threading.Thread(
        target=run_demo_loop,
        args=(store, data_dir, args.demo_interval),
        daemon=True,
    )
    demo.start()

    Handler.store = store
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Dashboard: http://{args.host}:{args.port}/")
    print(f"Metrics:   http://{args.host}:{args.port}/api/metrics")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down dashboard...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
