"""Fixed-size text chunking with overlap for RAG pipelines."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import List

from src.ingestor import Document, DocumentIngestor


@dataclass
class Passage:
    passage_id: str
    doc_id: str
    text: str
    char_start: int
    char_end: int
    chunk_index: int

    def to_dict(self) -> dict:
        return asdict(self)


class TextChunker:
    """Split documents into fixed-size overlapping passages."""

    def __init__(self, chunk_size: int = 220, overlap: int = 40):
        if chunk_size <= 0:
            raise ValueError("chunk_size must be > 0")
        if overlap < 0:
            raise ValueError("overlap must be >= 0")
        if overlap >= chunk_size:
            raise ValueError("overlap must be smaller than chunk_size")
        self.chunk_size = chunk_size
        self.overlap = overlap

    def chunk_document(self, document: Document) -> List[Passage]:
        text = document.raw_text or ""
        if not text:
            return []

        step = self.chunk_size - self.overlap
        passages: List[Passage] = []
        start = 0
        index = 0
        length = len(text)

        while start < length:
            end = min(start + self.chunk_size, length)
            chunk_text = text[start:end]
            passages.append(
                Passage(
                    passage_id=f"{document.doc_id}::chunk-{index}",
                    doc_id=document.doc_id,
                    text=chunk_text,
                    char_start=start,
                    char_end=end,
                    chunk_index=index,
                )
            )
            if end >= length:
                break
            start += step
            index += 1

        return passages

    def chunk_all(self, documents: List[Document]) -> List[Passage]:
        passages: List[Passage] = []
        for document in documents:
            passages.extend(self.chunk_document(document))
        return passages


def ingest_and_chunk(
    data_dir: str,
    *,
    chunk_size: int = 220,
    overlap: int = 40,
) -> tuple[List[Document], List[Passage]]:
    documents = DocumentIngestor(data_dir).load_documents()
    passages = TextChunker(chunk_size=chunk_size, overlap=overlap).chunk_all(documents)
    return documents, passages
