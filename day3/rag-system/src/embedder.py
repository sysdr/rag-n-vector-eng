"""Text embeddings + in-memory cosine vector index for RAG Day 3."""
from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from dataclasses import asdict, dataclass
from typing import Iterable, List, Sequence

import numpy as np

from src.chunker import Passage, ingest_and_chunk
from src.ingestor import Document

_TOKEN_RE = re.compile(r"[a-z0-9]+", re.IGNORECASE)


@dataclass
class EmbeddedPassage:
    passage_id: str
    doc_id: str
    text: str
    vector: List[float]
    norm: float

    def to_dict(self, *, include_vector: bool = False) -> dict:
        data = {
            "passage_id": self.passage_id,
            "doc_id": self.doc_id,
            "text": self.text,
            "norm": self.norm,
            "dims": len(self.vector),
        }
        if include_vector:
            data["vector"] = self.vector
        return data


@dataclass
class SearchHit:
    passage_id: str
    doc_id: str
    text: str
    score: float

    def to_dict(self) -> dict:
        return asdict(self)


def tokenize(text: str) -> List[str]:
    tokens = _TOKEN_RE.findall((text or "").lower())
    return tokens or ["empty"]


class HashingEmbedder:
    """Offline, deterministic feature hashing embedder (fixed dimensions)."""

    def __init__(self, dimensions: int = 64, ngram_range: tuple[int, int] = (1, 2)):
        if dimensions < 8:
            raise ValueError("dimensions must be >= 8")
        self.dimensions = dimensions
        self.ngram_range = ngram_range

    def _ngrams(self, tokens: Sequence[str]) -> Iterable[str]:
        lo, hi = self.ngram_range
        for n in range(lo, hi + 1):
            for i in range(len(tokens) - n + 1):
                yield " ".join(tokens[i : i + n])

    def embed(self, text: str) -> np.ndarray:
        vec = np.zeros(self.dimensions, dtype=np.float64)
        for gram in self._ngrams(tokenize(text)):
            digest = hashlib.sha256(gram.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dimensions
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            weight = 1.0 + (digest[5] / 255.0)
            vec[idx] += sign * weight
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec /= norm
        return vec

    def embed_passage(self, passage: Passage) -> EmbeddedPassage:
        vector = self.embed(passage.text)
        return EmbeddedPassage(
            passage_id=passage.passage_id,
            doc_id=passage.doc_id,
            text=passage.text,
            vector=vector.tolist(),
            norm=float(np.linalg.norm(vector)),
        )

    def embed_passages(self, passages: List[Passage]) -> List[EmbeddedPassage]:
        return [self.embed_passage(p) for p in passages]


class TfidfEmbedder:
    """Corpus-fitted TF-IDF embedder for meaningful cosine similarity demos."""

    def __init__(self) -> None:
        self.vocab: dict[str, int] = {}
        self.idf: np.ndarray | None = None
        self.dimensions = 0

    def fit(self, texts: Sequence[str]) -> "TfidfEmbedder":
        docs = [tokenize(t) for t in texts]
        df: Counter[str] = Counter()
        for toks in docs:
            df.update(set(toks))
        terms = sorted(df)
        self.vocab = {term: idx for idx, term in enumerate(terms)}
        n_docs = max(len(docs), 1)
        self.idf = np.zeros(len(terms), dtype=np.float64)
        for term, idx in self.vocab.items():
            self.idf[idx] = math.log((1 + n_docs) / (1 + df[term])) + 1.0
        self.dimensions = len(terms)
        return self

    def embed(self, text: str) -> np.ndarray:
        if self.dimensions == 0 or self.idf is None:
            raise RuntimeError("TfidfEmbedder.fit() must be called before embed()")
        vec = np.zeros(self.dimensions, dtype=np.float64)
        counts = Counter(tokenize(text))
        for term, count in counts.items():
            idx = self.vocab.get(term)
            if idx is not None:
                vec[idx] = float(count) * float(self.idf[idx])
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec /= norm
        return vec

    def embed_passage(self, passage: Passage) -> EmbeddedPassage:
        vector = self.embed(passage.text)
        return EmbeddedPassage(
            passage_id=passage.passage_id,
            doc_id=passage.doc_id,
            text=passage.text,
            vector=vector.tolist(),
            norm=float(np.linalg.norm(vector)),
        )

    def embed_passages(self, passages: List[Passage]) -> List[EmbeddedPassage]:
        return [self.embed_passage(p) for p in passages]


class VectorIndex:
    """In-memory cosine similarity index (TF-IDF by default)."""

    def __init__(self, embedder: TfidfEmbedder | HashingEmbedder | None = None):
        self.embedder = embedder or TfidfEmbedder()
        self._items: List[EmbeddedPassage] = []
        self._matrix: np.ndarray | None = None

    def clear(self) -> None:
        self._items = []
        self._matrix = None

    def build(self, passages: List[Passage]) -> List[EmbeddedPassage]:
        """Fit embedder on passages (when TF-IDF) and index them."""
        self.clear()
        if isinstance(self.embedder, TfidfEmbedder):
            self.embedder.fit([p.text for p in passages])
        embedded = self.embedder.embed_passages(passages)
        self.add(embedded)
        return embedded

    def add(self, embedded: Iterable[EmbeddedPassage]) -> int:
        batch = list(embedded)
        if not batch:
            return 0
        self._items.extend(batch)
        self._matrix = np.vstack(
            [np.asarray(item.vector, dtype=np.float64) for item in self._items]
        )
        return len(batch)

    @property
    def size(self) -> int:
        return len(self._items)

    @property
    def dimensions(self) -> int:
        return int(getattr(self.embedder, "dimensions", 0))

    def search(self, query: str, *, top_k: int = 5) -> List[SearchHit]:
        if not self._items or self._matrix is None:
            return []
        q = self.embedder.embed(query)
        scores = self._matrix @ q
        k = max(1, min(top_k, len(self._items)))
        top_idx = np.argsort(scores)[::-1][:k]
        hits: List[SearchHit] = []
        for idx in top_idx:
            item = self._items[int(idx)]
            hits.append(
                SearchHit(
                    passage_id=item.passage_id,
                    doc_id=item.doc_id,
                    text=item.text,
                    score=float(scores[int(idx)]),
                )
            )
        return hits


def ingest_chunk_embed(
    data_dir: str,
    *,
    chunk_size: int = 220,
    overlap: int = 40,
    dimensions: int = 64,
    query: str | None = None,
    top_k: int = 5,
    use_hashing: bool = False,
) -> tuple[List[Document], List[Passage], List[EmbeddedPassage], List[SearchHit], VectorIndex]:
    documents, passages = ingest_and_chunk(
        data_dir, chunk_size=chunk_size, overlap=overlap
    )
    if use_hashing:
        embedder: TfidfEmbedder | HashingEmbedder = HashingEmbedder(dimensions=dimensions)
        index = VectorIndex(embedder)
        embedded = index.build(passages)
    else:
        index = VectorIndex(TfidfEmbedder())
        embedded = index.build(passages)
    hits: List[SearchHit] = []
    if query:
        hits = index.search(query, top_k=top_k)
    return documents, passages, embedded, hits, index


def avg_vector_norm(embedded: Sequence[EmbeddedPassage]) -> float:
    if not embedded:
        return 0.0
    return float(sum(e.norm for e in embedded) / len(embedded))
