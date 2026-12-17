"""Shared metrics store for the chunking demo and dashboard."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

_LOCK = threading.Lock()
_DEFAULT: Dict[str, Any] = {
    "status": "idle",
    "documents_loaded": 0,
    "total_chars": 0,
    "total_chunks": 0,
    "avg_chunk_size": 0,
    "chunk_size": 220,
    "overlap": 40,
    "chunking_runs": 0,
    "demo_cycles": 0,
    "last_run_at": None,
    "last_error": None,
    "uptime_seconds": 0,
    "started_at": None,
    "passages": [],
    "documents": [],
    "history": [],
}


class MetricsStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self._write(dict(_DEFAULT))

    def _read(self) -> Dict[str, Any]:
        with _LOCK:
            return json.loads(self.path.read_text(encoding="utf-8"))

    def _write(self, data: Dict[str, Any]) -> None:
        with _LOCK:
            self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def snapshot(self) -> Dict[str, Any]:
        data = self._read()
        started = data.get("started_at")
        if started:
            data["uptime_seconds"] = int(time.time() - started)
        return data

    def mark_started(self) -> None:
        data = self._read()
        if not data.get("started_at"):
            data["started_at"] = time.time()
        data["status"] = "running"
        data["last_error"] = None
        self._write(data)

    def record_chunking(
        self,
        documents: List[dict],
        passages: List[dict],
        *,
        chunk_size: int,
        overlap: int,
        demo: bool = False,
        error: str | None = None,
    ) -> Dict[str, Any]:
        data = self._read()
        now = time.time()
        if not data.get("started_at"):
            data["started_at"] = now

        data["chunk_size"] = chunk_size
        data["overlap"] = overlap

        if error:
            data["status"] = "error"
            data["last_error"] = error
            data["last_run_at"] = now
            self._write(data)
            return data

        total_chars = sum(int(d.get("chars", 0)) for d in documents)
        chunk_count = len(passages)
        avg_chunk = (
            int(sum(len(p.get("text", "")) for p in passages) / chunk_count)
            if chunk_count
            else 0
        )

        data["status"] = "running"
        data["documents_loaded"] = len(documents)
        data["total_chars"] = total_chars
        data["total_chunks"] = chunk_count
        data["avg_chunk_size"] = avg_chunk
        data["chunking_runs"] = int(data.get("chunking_runs", 0)) + 1
        if demo:
            data["demo_cycles"] = int(data.get("demo_cycles", 0)) + 1
        data["last_run_at"] = now
        data["last_error"] = None
        data["documents"] = documents
        data["passages"] = passages[:40]
        history = list(data.get("history") or [])
        history.append(
            {
                "ts": now,
                "documents_loaded": len(documents),
                "total_chunks": chunk_count,
                "avg_chunk_size": avg_chunk,
                "demo": demo,
            }
        )
        data["history"] = history[-40:]
        self._write(data)
        return data

    def reset(self) -> None:
        self._write(dict(_DEFAULT))
