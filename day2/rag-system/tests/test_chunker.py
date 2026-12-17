from pathlib import Path

from src.chunker import TextChunker, ingest_and_chunk
from src.ingestor import Document, DocumentIngestor
from src.metrics import MetricsStore


def test_load_documents(tmp_path: Path):
    d = tmp_path / "docs"
    d.mkdir()
    (d / "doc1.txt").write_text("Hello World", encoding="utf-8")

    docs = DocumentIngestor(str(d)).load_documents()
    assert len(docs) == 1
    assert docs[0].doc_id == "doc1"
    assert docs[0].raw_text == "Hello World"


def test_chunk_document_with_overlap():
    doc = Document(doc_id="alpha", source="alpha.txt", raw_text="A" * 500)
    chunker = TextChunker(chunk_size=220, overlap=40)
    passages = chunker.chunk_document(doc)

    assert len(passages) >= 2
    assert passages[0].char_start == 0
    assert passages[0].char_end == 220
    # Next chunk starts 180 chars in (220 - 40 overlap)
    assert passages[1].char_start == 180
    assert passages[0].text[-40:] == passages[1].text[:40]


def test_ingest_and_chunk(tmp_path: Path):
    d = tmp_path / "docs"
    d.mkdir()
    (d / "a.txt").write_text("alpha " * 80, encoding="utf-8")
    (d / "b.txt").write_text("beta " * 40, encoding="utf-8")

    documents, passages = ingest_and_chunk(str(d), chunk_size=100, overlap=20)
    assert len(documents) == 2
    assert len(passages) >= 2
    assert all(p.passage_id for p in passages)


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
    snap = store.record_chunking(docs, passages, chunk_size=220, overlap=40, demo=True)
    assert snap["documents_loaded"] == 1
    assert snap["total_chunks"] == 1
    assert snap["demo_cycles"] == 1
    assert snap["chunking_runs"] >= 1
    assert snap["avg_chunk_size"] == 5
