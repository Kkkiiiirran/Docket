"""Pinned bge-m3 query encoder. Missing weights are an error, not a fake vector."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np


def pack_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = (
            parent
            / "VAIDH_Agentic_AI_Assignment"
            / "VAIDH_Agentic_AI_Data_230"
        )
        if candidate.is_dir():
            return candidate
    raise FileNotFoundError("assignment data pack was not found")


class Encoder:
    """Wraps bge-m3 at the revision recorded in rag/encoder.json."""

    def __init__(self, root: Path | None = None, local_files_only: bool = False) -> None:
        self.root = root or pack_root()
        settings_path = self.root / "rag" / "encoder.json"
        if not settings_path.is_file():
            raise FileNotFoundError(f"encoder settings missing: {settings_path}")
        self.settings = json.loads(settings_path.read_text(encoding="utf-8"))
        self.model_id = str(self.settings["model_id"])
        self.revision = str(self.settings["compatible_query_encoder_revision"])
        self.dimension = int(self.settings.get("dimension") or 1024)
        self.local_files_only = local_files_only
        self._model = None

    def encode(self, text: str) -> np.ndarray:
        model = self._load()
        vector = model.encode(
            text,
            normalize_embeddings=True,
            convert_to_numpy=True,
        )
        array = np.asarray(vector, dtype=np.float32)
        if array.shape[-1] != self.dimension:
            raise RuntimeError(
                f"encoder returned dimension {array.shape[-1]}, expected {self.dimension}"
            )
        return array

    def _load(self):
        if self._model is not None:
            return self._model
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise RuntimeError(
                "sentence-transformers is required to encode a new query"
            ) from exc
        try:
            self._model = SentenceTransformer(
                self.model_id,
                revision=self.revision,
                device="cpu",
                local_files_only=self.local_files_only,
            )
        except Exception as exc:
            raise RuntimeError(
                "bge-m3 weights are unavailable at the pinned revision. "
                "Download is required before encoding a new query."
            ) from exc
        return self._model
