"""Shared metrics store for the ingestion demo and dashboard."""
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
    "files_scanned": 0,
    "total_chars": 0,
    "avg_doc_length": 0,
    "ingestion_runs": 0,
    "demo_cycles": 0,
    "last_run_at": None,
    "last_error": None,
    "uptime_seconds": 0,
    "started_at": None,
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

    def record_ingestion(
        self,
        documents: List[dict],
        *,
        demo: bool = False,
        error: str | None = None,
    ) -> Dict[str, Any]:
        data = self._read()
        now = time.time()
        if not data.get("started_at"):
            data["started_at"] = now

        if error:
            data["status"] = "error"
            data["last_error"] = error
            data["last_run_at"] = now
            self._write(data)
            return data

        total_chars = sum(int(d.get("chars", 0)) for d in documents)
        count = len(documents)
        data["status"] = "running"
        data["documents_loaded"] = count
        data["files_scanned"] = count
        data["total_chars"] = total_chars
        data["avg_doc_length"] = int(total_chars / count) if count else 0
        data["ingestion_runs"] = int(data.get("ingestion_runs", 0)) + 1
        if demo:
            data["demo_cycles"] = int(data.get("demo_cycles", 0)) + 1
        data["last_run_at"] = now
        data["last_error"] = None
        data["documents"] = documents
        history = list(data.get("history") or [])
        history.append(
            {
                "ts": now,
                "documents_loaded": count,
                "total_chars": total_chars,
                "demo": demo,
            }
        )
        data["history"] = history[-40:]
        self._write(data)
        return data

    def reset(self) -> None:
        self._write(dict(_DEFAULT))
