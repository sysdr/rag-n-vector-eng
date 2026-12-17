from pathlib import Path
from typing import List


class DocumentIngestor:
    """Reads raw text files from a directory."""

    def __init__(self, data_dir: str):
        self.data_dir = Path(data_dir)

    def load_documents(self) -> List[str]:
        if not self.data_dir.exists():
            raise FileNotFoundError(f"Directory {self.data_dir} not found.")

        documents = []
        for file_path in sorted(self.data_dir.glob("*.txt")):
            documents.append(file_path.read_text(encoding="utf-8"))
        return documents

    def load_with_meta(self) -> List[dict]:
        if not self.data_dir.exists():
            raise FileNotFoundError(f"Directory {self.data_dir} not found.")

        items = []
        for file_path in sorted(self.data_dir.glob("*.txt")):
            text = file_path.read_text(encoding="utf-8")
            items.append(
                {
                    "name": file_path.name,
                    "path": str(file_path),
                    "chars": len(text),
                    "preview": text[:120].replace("\n", " "),
                }
            )
        return items
