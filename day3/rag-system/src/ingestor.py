"""Load raw text documents from a directory."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List


@dataclass
class Document:
    doc_id: str
    source: str
    raw_text: str


class DocumentIngestor:
    """Reads raw text files from a directory into Document objects."""

    def __init__(self, data_dir: str | Path):
        self.data_dir = Path(data_dir)

    def load_documents(self) -> List[Document]:
        if not self.data_dir.exists():
            raise FileNotFoundError(f"Directory {self.data_dir} not found.")

        documents: List[Document] = []
        for file_path in sorted(self.data_dir.glob("*.txt")):
            text = file_path.read_text(encoding="utf-8")
            documents.append(
                Document(
                    doc_id=file_path.stem,
                    source=str(file_path),
                    raw_text=text,
                )
            )
        return documents
