#!/usr/bin/env python3
"""HTTP dashboard + JSON metrics API for Day 2 text chunking."""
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

from src.chunker import TextChunker, ingest_and_chunk
from src.metrics import MetricsStore

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>RAG Day 2 — Chunking Dashboard</title>
  <style>
    :root {
      --bg: #0b1220;
      --panel: #121a2b;
      --line: #243049;
      --text: #e8eefc;
      --muted: #93a4c3;
      --accent: #5b9dff;
      --warn: #f6c945;
      --bad: #ff6b6b;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: "IBM Plex Sans", "Segoe UI", sans-serif;
      background:
        radial-gradient(1200px 600px at 10% -10%, #1a2744 0%, transparent 55%),
        radial-gradient(900px 500px at 100% 0%, #0f2f4a 0%, transparent 50%),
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
      grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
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
    .card .value { font-size: 1.7rem; font-weight: 700; color: var(--accent); }
    .status-running { color: #3dd6c6; }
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
      font-size: 0.9rem;
      vertical-align: top;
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
      background: linear-gradient(90deg, #3b82f6, #60a5fa);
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
    <h1>RAG System — Day 2 Chunking</h1>
    <p>Fixed-size overlapping passages with live metrics (demo + real runs)</p>
  </header>
  <div class="wrap">
    <div class="metrics" id="metrics"></div>
    <div class="grid">
      <div class="card">
        <div class="label">Recent passages</div>
        <table>
          <thead><tr><th>ID</th><th>Chars</th><th>Preview</th></tr></thead>
          <tbody id="passages"></tbody>
        </table>
        <div class="bar"><span id="loadbar"></span></div>
      </div>
      <div class="card">
        <div class="label">Recent chunking history</div>
        <table>
          <thead><tr><th>Time</th><th>Docs</th><th>Chunks</th><th>Avg</th><th>Mode</th></tr></thead>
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
          <div class="card"><div class="label">Documents</div><div class="value">${fmt(m.documents_loaded)}</div></div>
          <div class="card"><div class="label">Total chunks</div><div class="value">${fmt(m.total_chunks)}</div></div>
          <div class="card"><div class="label">Avg chunk size</div><div class="value">${fmt(m.avg_chunk_size)}</div></div>
          <div class="card"><div class="label">Chunk size</div><div class="value">${fmt(m.chunk_size)}</div></div>
          <div class="card"><div class="label">Overlap</div><div class="value">${fmt(m.overlap)}</div></div>
          <div class="card"><div class="label">Chunking runs</div><div class="value">${fmt(m.chunking_runs)}</div></div>
          <div class="card"><div class="label">Demo cycles</div><div class="value">${fmt(m.demo_cycles)}</div></div>
          <div class="card"><div class="label">Last run</div><div class="value" style="font-size:1.1rem">${ago(m.last_run_at)}</div></div>
        `;
        const passages = m.passages || [];
        document.getElementById("passages").innerHTML = passages.length
          ? passages.slice(0, 10).map(p => `<tr><td>${p.passage_id}</td><td>${fmt((p.text||"").length)}</td><td>${(p.text||"").replace(/</g,"&lt;").slice(0,70)}</td></tr>`).join("")
          : `<tr><td colspan="3">Waiting for chunking…</td></tr>`;
        const hist = (m.history || []).slice().reverse().slice(0, 12);
        document.getElementById("history").innerHTML = hist.length
          ? hist.map(h => `<tr><td>${ago(h.ts)}</td><td>${fmt(h.documents_loaded)}</td><td>${fmt(h.total_chunks)}</td><td>${fmt(h.avg_chunk_size)}</td><td>${h.demo ? "demo" : "run"}</td></tr>`).join("")
          : `<tr><td colspan="5">No history yet</td></tr>`;
        const width = Math.min(100, (m.total_chunks || 0) * 8);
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


def _doc_meta(documents) -> list[dict]:
    return [
        {
            "doc_id": d.doc_id,
            "source": d.source,
            "chars": len(d.raw_text),
            "preview": d.raw_text[:120].replace("\n", " "),
        }
        for d in documents
    ]


def _passage_meta(passages) -> list[dict]:
    return [p.to_dict() for p in passages]


def run_demo_loop(
    store: MetricsStore,
    data_dir: Path,
    chunk_size: int,
    overlap: int,
    interval: float,
) -> None:
    while True:
        try:
            store.mark_started()
            documents, passages = ingest_and_chunk(
                str(data_dir), chunk_size=chunk_size, overlap=overlap
            )
            store.record_chunking(
                _doc_meta(documents),
                _passage_meta(passages),
                chunk_size=chunk_size,
                overlap=overlap,
                demo=True,
            )
        except Exception as exc:  # noqa: BLE001
            store.record_chunking(
                [],
                [],
                chunk_size=chunk_size,
                overlap=overlap,
                demo=True,
                error=str(exc),
            )
        time.sleep(interval)


class Handler(BaseHTTPRequestHandler):
    store: MetricsStore

    def log_message(self, fmt: str, *args) -> None:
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


def main() -> None:
    parser = argparse.ArgumentParser(description="RAG Day 2 chunking dashboard")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8081)
    parser.add_argument("--data-dir", default=str(ROOT / "demo_data"))
    parser.add_argument("--metrics-file", default=str(ROOT / "runtime" / "metrics.json"))
    parser.add_argument("--chunk-size", type=int, default=220)
    parser.add_argument("--overlap", type=int, default=40)
    parser.add_argument("--demo-interval", type=float, default=3.0)
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    if not any(data_dir.glob("*.txt")):
        (data_dir / "refund_policy.txt").write_text(
            (
                "Customers may request a refund within 30 days of purchase. "
                "Refunds are processed within 5 business days after approval. "
                "Digital goods that have been downloaded are only eligible if defective. "
                "Contact support with your order ID to start the refund workflow."
            ),
            encoding="utf-8",
        )
        (data_dir / "cancellation.txt").write_text(
            (
                "Subscriptions can be cancelled any time from the billing portal. "
                "Cancellation stops future renewals but does not issue a prorated refund "
                "unless required by local consumer law."
            ),
            encoding="utf-8",
        )
        (data_dir / "pricing.txt").write_text(
            (
                "Starter plan is $19 per month. Pro plan is $49 per month and includes "
                "priority support plus higher ingestion quotas for RAG workloads."
            ),
            encoding="utf-8",
        )

    store = MetricsStore(args.metrics_file)
    store.mark_started()
    # Seed metrics immediately so the dashboard is never stuck at zeros.
    try:
        documents, passages = ingest_and_chunk(
            str(data_dir), chunk_size=args.chunk_size, overlap=args.overlap
        )
        store.record_chunking(
            _doc_meta(documents),
            _passage_meta(passages),
            chunk_size=args.chunk_size,
            overlap=args.overlap,
            demo=True,
        )
    except Exception as exc:  # noqa: BLE001
        store.record_chunking(
            [],
            [],
            chunk_size=args.chunk_size,
            overlap=args.overlap,
            demo=True,
            error=str(exc),
        )

    demo = threading.Thread(
        target=run_demo_loop,
        args=(store, data_dir, args.chunk_size, args.overlap, args.demo_interval),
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
