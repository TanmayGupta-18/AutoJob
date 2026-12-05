"""Vector math and a small in-process embedding cache (no numpy dependency)."""

from __future__ import annotations

import hashlib
import math
from collections import OrderedDict
from collections.abc import Sequence


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return max(-1.0, min(1.0, dot / (na * nb)))


class EmbeddingService:
    """Embeds text through a provider with an LRU cache keyed by (model, text)."""

    def __init__(self, provider, *, cache_size: int = 4000) -> None:
        self.provider = provider
        self._cache: OrderedDict[str, list[float]] = OrderedDict()
        self._cache_size = cache_size

    @property
    def is_configured(self) -> bool:
        return bool(self.provider and self.provider.is_configured)

    @property
    def model(self) -> str | None:
        return getattr(self.provider, "model", None) if self.provider else None

    def _key(self, text: str) -> str:
        return hashlib.sha256(f"{self.model}\x00{text}".encode()).hexdigest()

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        keys = [self._key(t) for t in texts]
        missing: dict[str, str] = {}
        for key, text in zip(keys, texts):
            if key in self._cache:
                self._cache.move_to_end(key)
            else:
                missing[key] = text
        if missing:
            fresh = self.provider.embed(list(missing.values()))
            for key, vector in zip(missing.keys(), fresh):
                self._cache[key] = vector
            while len(self._cache) > self._cache_size:
                self._cache.popitem(last=False)
        return [self._cache[k] for k in keys]
