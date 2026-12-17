from pathlib import Path

import numpy as np

from src.chunker import TextChunker
from src.embedder import (
    HashingEmbedder,
    TfidfEmbedder,
    VectorIndex,
    avg_vector_norm,
    ingest_chunk_embed,
)
from src.ingestor import Document, DocumentIngestor
from src.metrics import MetricsStore


def test_load_documents(tmp_path: Path):
    d = tmp_path / "docs"
    d.mkdir()
    (d / "doc1.txt").write_text("Hello World", encoding="utf-8")

    docs = DocumentIngestor(str(d)).load_documents()
    assert len(docs) == 1
    assert docs[0].doc_id == "doc1"


def test_hashing_embed_is_normalized_and_deterministic():
    emb = HashingEmbedder(dimensions=64)
    a = emb.embed("refund policy for digital goods")
    b = emb.embed("refund policy for digital goods")
    assert a.shape == (64,)
    assert np.allclose(a, b)
    assert abs(float(np.linalg.norm(a)) - 1.0) < 1e-6


def test_similarity_search_ranks_related_passage():
    passages = TextChunker(chunk_size=120, overlap=20).chunk_all(
        [
            Document(
                "refund",
                "r.txt",
                "Customers may request a refund within 30 days of purchase for defective digital goods.",
            ),
            Document(
                "pricing",
                "p.txt",
                "Starter plan is nineteen dollars. Pro plan includes higher RAG ingestion quotas.",
            ),
        ]
    )
    index = VectorIndex(TfidfEmbedder())
    index.build(passages)
    hits = index.search("How do refunds work for digital goods?", top_k=2)
    assert hits
    assert hits[0].score > 0
    assert "refund" in hits[0].passage_id or "refund" in hits[0].text.lower()


def test_ingest_chunk_embed(tmp_path: Path):
    d = tmp_path / "docs"
    d.mkdir()
    (d / "a.txt").write_text("alpha refund policy " * 40, encoding="utf-8")
    (d / "b.txt").write_text("beta pricing plan " * 40, encoding="utf-8")

    documents, passages, embedded, hits, index = ingest_chunk_embed(
        str(d),
        chunk_size=100,
        overlap=20,
        query="refund policy",
        top_k=3,
    )
    assert len(documents) == 2
    assert len(passages) >= 2
    assert len(embedded) == len(passages)
    assert index.size == len(embedded)
    assert index.dimensions > 0
    assert hits
    assert avg_vector_norm(embedded) > 0
    assert "refund" in hits[0].passage_id or "refund" in hits[0].text.lower()


def test_metrics_store_updates(tmp_path: Path):
    store = MetricsStore(tmp_path / "metrics.json")
    docs = [{"doc_id": "x", "chars": 10, "preview": "hello", "source": "x.txt"}]
    passages = [
        {
            "passage_id": "x::chunk-0",
            "doc_id": "x",
            "text": "hello",
            "char_start": 0,
            "char_end": 5,
            "chunk_index": 0,
        }
    ]
    hits = [{"passage_id": "x::chunk-0", "doc_id": "x", "text": "hello", "score": 0.91}]
    snap = store.record_embedding(
        docs,
        passages,
        vectors_indexed=1,
        embedding_dim=64,
        avg_vector_norm=1.0,
        hits=hits,
        query="hello",
        chunk_size=220,
        overlap=40,
        demo=True,
    )
    assert snap["documents_loaded"] == 1
    assert snap["vectors_indexed"] == 1
    assert snap["demo_cycles"] == 1
    assert snap["similarity_searches"] == 1
    assert snap["top_similarity"] == 0.91
