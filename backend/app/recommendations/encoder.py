import hashlib
from abc import ABC, abstractmethod
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

from app.core.config import get_settings
from app.core.text import normalize_search_text
from app.models.catalog import Perfume


def build_olfactory_document(perfume: Perfume, brand_name: str | None = None) -> str:
    """Build a weighted textual representation favoring accords and base/heart notes."""
    notes: dict[str, Any] = perfume.notes or {}
    top = ", ".join(str(n).strip() for n in notes.get("top", []) if str(n).strip())
    heart = ", ".join(str(n).strip() for n in notes.get("heart", []) if str(n).strip())
    base = ", ".join(str(n).strip() for n in notes.get("base", []) if str(n).strip())
    accords = ", ".join(str(a).strip() for a in (perfume.accords or []) if str(a).strip())

    resolved_brand = brand_name or (
        perfume.brand.name if "brand" in perfume.__dict__ and perfume.brand is not None else ""
    )

    parts: list[str] = []
    if resolved_brand or perfume.name:
        header = f"Perfume {resolved_brand} {perfume.name}".strip()
        if perfume.concentration:
            header += f" {perfume.concentration}"
        parts.append(header)
    if perfume.gender:
        parts.append(f"Gênero: {perfume.gender}")
    if accords:
        # Repeat accords to emphasize overall olfactory family.
        parts.append(f"Acordes principais: {accords}. Família: {accords}")
    if base:
        # Base notes stay longest on skin and carry higher weight.
        parts.append(f"Notas de fundo: {base}. Fixação: {base}")
    if heart:
        parts.append(f"Notas de coração: {heart}")
    if top:
        parts.append(f"Notas de topo: {top}")

    return ". ".join(parts)


def _l2_normalize(vector: np.ndarray) -> list[float]:
    norm = float(np.linalg.norm(vector))
    if norm <= 1e-12:
        return [0.0] * int(vector.shape[0])
    return (vector / norm).astype(np.float32).tolist()


class EmbeddingProvider(ABC):
    dimensions: int = 384

    @abstractmethod
    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        """Embed catalog documents/passages into unit-length vectors."""

    @abstractmethod
    def embed_query(self, query: str) -> list[float]:
        """Embed a user search query into a unit-length vector."""


class FastEmbedProvider(EmbeddingProvider):
    """Lightweight ONNX CPU multilingual embedder via fastembed."""

    def __init__(
        self,
        model_name: str | None = None,
        cache_dir: str | None = None,
    ) -> None:
        settings = get_settings()
        self.model_name = model_name or settings.embedding_model_name
        self.dimensions = settings.embedding_dimensions
        self.cache_dir = cache_dir or settings.fastembed_cache_path
        self._is_e5 = "e5" in self.model_name.lower()
        self._model: Any = None

    def _get_model(self) -> Any:
        if self._model is None:
            from fastembed import TextEmbedding

            cache_path = Path(self.cache_dir)
            cache_path.mkdir(parents=True, exist_ok=True)
            self._model = TextEmbedding(
                model_name=self.model_name,
                cache_dir=str(cache_path),
            )
        return self._model

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        prepared = [f"passage: {t}" for t in texts] if self._is_e5 else texts
        model = self._get_model()
        raw_vectors = list(model.embed(prepared))
        return [_l2_normalize(np.asarray(vec, dtype=np.float32)) for vec in raw_vectors]

    def embed_query(self, query: str) -> list[float]:
        prepared = f"query: {query}" if self._is_e5 else query
        model = self._get_model()
        raw_vec = next(iter(model.embed([prepared])))
        return _l2_normalize(np.asarray(raw_vec, dtype=np.float32))


class DeterministicTokenEmbedder(EmbeddingProvider):
    """Offline deterministic hashed-token embedder for fast, reproducible tests."""

    def __init__(self, dimensions: int = 384) -> None:
        self.dimensions = dimensions

    def _encode_single(self, text: str) -> list[float]:
        normalized = normalize_search_text(text)
        tokens = [tok for tok in normalized.split() if len(tok) >= 2]
        vec = np.zeros(self.dimensions, dtype=np.float32)
        if not tokens:
            return vec.tolist()
        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dimensions
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign
        return _l2_normalize(vec)

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [self._encode_single(t) for t in texts]

    def embed_query(self, query: str) -> list[float]:
        return self._encode_single(query)


@lru_cache
def get_default_embedder() -> FastEmbedProvider:
    return FastEmbedProvider()
