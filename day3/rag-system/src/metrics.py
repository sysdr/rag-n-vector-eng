"""Shared metrics store for the embedding demo and dashboard."""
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
    "vectors_indexed": 0,
    "embedding_dim": 64,
    "avg_vector_norm": 0.0,
    "top_similarity": 0.0,
    "similarity_searches": 0,
    "embedding_runs": 0,
    "demo_cycles": 0,
    "chunk_size": 220,
    "overlap": 40,
    "last_query": None,
    "last_run_at": None,
    "last_error": None,
    "uptime_seconds": 0,
    "started_at": None,
    "documents": [],
    "passages": [],
    "hits": [],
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

    def record_embedding(
        self,
        documents: List[dict],
        passages: List[dict],
        *,
        vectors_indexed: int,
        embedding_dim: int,
        avg_vector_norm: float,
        hits: List[dict],
        query: str | None,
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
        data["embedding_dim"] = embedding_dim

        if error:
            data["status"] = "error"
            data["last_error"] = error
            data["last_run_at"] = now
            self._write(data)
            return data

        total_chars = sum(int(d.get("chars", 0)) for d in documents)
        top_sim = float(hits[0]["score"]) if hits else 0.0

        data["status"] = "running"
        data["documents_loaded"] = len(documents)
        data["total_chars"] = total_chars
        data["total_chunks"] = len(passages)
        data["vectors_indexed"] = vectors_indexed
        data["avg_vector_norm"] = round(float(avg_vector_norm), 4)
        data["top_similarity"] = round(top_sim, 4)
        data["embedding_runs"] = int(data.get("embedding_runs", 0)) + 1
        data["similarity_searches"] = int(data.get("similarity_searches", 0)) + (1 if query else 0)
        if demo:
            data["demo_cycles"] = int(data.get("demo_cycles", 0)) + 1
        data["last_query"] = query
        data["last_run_at"] = now
        data["last_error"] = None
        data["documents"] = documents
        data["passages"] = passages[:40]
        data["hits"] = hits[:10]
        history = list(data.get("history") or [])
        history.append(
            {
                "ts": now,
                "documents_loaded": len(documents),
                "vectors_indexed": vectors_indexed,
                "top_similarity": round(top_sim, 4),
                "demo": demo,
            }
        )
        data["history"] = history[-40:]
        self._write(data)
        return data

    def reset(self) -> None:
        self._write(dict(_DEFAULT))
