"""Hybrid retrieval over one saved profile. Metadata context is not a citation."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from docket.tools.encoder import Encoder, pack_root

TOKEN = re.compile(r"[a-z0-9]+")


@dataclass
class Passage:
    document_id: str
    source_version: str
    text: str
    source_start: int
    source_end: int
    chunk_id: str
    score: float
    profile: str


class Retriever:
    def __init__(
        self,
        profile: str,
        encoder: Encoder | None = None,
        root: Path | None = None,
    ) -> None:
        if profile not in {"plain", "metadata"}:
            raise ValueError(f"unknown retrieval profile: {profile}")
        self.profile = profile
        self.encoder = encoder
        self.root = root or pack_root()
        folder = self.root / "rag" / profile
        self.chunks = _read_jsonl(folder / "chunks.jsonl")
        vectors = np.load(folder / "embeddings.npy", allow_pickle=False)
        if len(self.chunks) != len(vectors):
            raise ValueError("chunk rows and embedding rows do not match")
        self.vectors = np.asarray(vectors, dtype=np.float32)
        self._norms = np.linalg.norm(self.vectors, axis=1)
        self._norms[self._norms == 0] = 1.0

    def search(
        self,
        query: str,
        k: int = 5,
        query_vector: np.ndarray | None = None,
    ) -> list[Passage]:
        if not query.strip() and query_vector is None:
            return []
        vector = query_vector
        if vector is None and self.encoder is not None:
            vector = self.encoder.encode(query)
        keyword_ranks = self._keyword_ranks(query)
        if vector is None:
            # Keyword search stays available for offline tests. Live runs pass an encoder.
            fused = [(index, 1.0 / rank) for index, rank in keyword_ranks.items()]
        else:
            vector_ranks = self._vector_ranks(np.asarray(vector, dtype=np.float32))
            fused = _rrf(vector_ranks, keyword_ranks)
        ranked = sorted(fused, key=lambda item: item[1], reverse=True)[: max(k * 3, k)]
        reranked = self._rerank(query, ranked)
        passages: list[Passage] = []
        for index, score in reranked[:k]:
            chunk = self.chunks[index]
            # Cite the source chunk text, never the generated metadata prefix.
            passages.append(
                Passage(
                    document_id=str(chunk["document_id"]),
                    source_version=str(chunk.get("source_version") or self.profile),
                    text=str(chunk.get("text") or ""),
                    source_start=int(chunk.get("source_start") or 0),
                    source_end=int(chunk.get("source_end") or 0),
                    chunk_id=str(chunk.get("chunk_id") or index),
                    score=float(score),
                    profile=self.profile,
                )
            )
        return passages

    def _vector_ranks(self, query: np.ndarray) -> dict[int, int]:
        query_norm = float(np.linalg.norm(query)) or 1.0
        scores = (self.vectors @ query) / (self._norms * query_norm)
        order = np.argsort(-scores)
        return {int(index): rank for rank, index in enumerate(order, start=1)}

    def _keyword_ranks(self, query: str) -> dict[int, int]:
        terms = set(TOKEN.findall(query.lower()))
        scored: list[tuple[int, int]] = []
        for index, chunk in enumerate(self.chunks):
            text = str(chunk.get("text") or "").lower()
            overlap = sum(1 for term in terms if term in text)
            if overlap:
                scored.append((overlap, index))
        scored.sort(reverse=True)
        return {index: rank for rank, (_overlap, index) in enumerate(scored, start=1)}

    def _rerank(self, query: str, ranked: list[tuple[int, float]]) -> list[tuple[int, float]]:
        terms = set(TOKEN.findall(query.lower()))
        rescored: list[tuple[int, float]] = []
        for index, score in ranked:
            text = str(self.chunks[index].get("text") or "").lower()
            overlap = sum(1 for term in terms if term in text)
            rescored.append((index, score + 0.01 * overlap))
        rescored.sort(key=lambda item: item[1], reverse=True)
        return rescored


def load_example_query_vector(row: int, root: Path | None = None) -> np.ndarray:
    pack = root or pack_root()
    vectors = np.load(pack / "rag" / "query_embeddings.npy", allow_pickle=False)
    if row < 0 or row >= len(vectors):
        raise IndexError("example query vector row is out of range")
    return np.asarray(vectors[row], dtype=np.float32)


def _rrf(*rank_maps: dict[int, int], k: int = 60) -> list[tuple[int, float]]:
    scores: dict[int, float] = {}
    for ranks in rank_maps:
        for index, rank in ranks.items():
            scores[index] = scores.get(index, 0.0) + 1.0 / (k + rank)
    return list(scores.items())


def _read_jsonl(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows
