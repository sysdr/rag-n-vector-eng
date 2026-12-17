from pathlib import Path

from src.ingestor import DocumentIngestor
from src.metrics import MetricsStore


def test_load_documents(tmp_path: Path):
    d = tmp_path / "docs"
    d.mkdir()
    (d / "doc1.txt").write_text("Hello World", encoding="utf-8")

    ingestor = DocumentIngestor(str(d))
    docs = ingestor.load_documents()

    assert len(docs) == 1
    assert docs[0] == "Hello World"


def test_load_with_meta(tmp_path: Path):
    d = tmp_path / "docs"
    d.mkdir()
    (d / "a.txt").write_text("alpha", encoding="utf-8")
    (d / "b.txt").write_text("beta-beta", encoding="utf-8")

    items = DocumentIngestor(str(d)).load_with_meta()
    assert len(items) == 2
    assert items[0]["name"] == "a.txt"
    assert items[1]["chars"] == len("beta-beta")


def test_metrics_store_updates(tmp_path: Path):
    store = MetricsStore(tmp_path / "metrics.json")
    docs = [{"name": "x.txt", "chars": 10, "preview": "hello", "path": "x.txt"}]
    snap = store.record_ingestion(docs, demo=True)
    assert snap["documents_loaded"] == 1
    assert snap["total_chars"] == 10
    assert snap["demo_cycles"] == 1
    assert snap["ingestion_runs"] >= 1
