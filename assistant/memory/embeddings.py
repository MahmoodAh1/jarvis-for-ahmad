"""Local embeddings via fastembed (ONNX, CPU).

Model init downloads ~130MB once and takes a few seconds to load after that,
so it happens lazily in a worker thread behind a lock — boot stays fast and
the first retrieval simply waits for readiness.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from loguru import logger


@runtime_checkable
class Embedder(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class FastEmbedEmbedder:
    def __init__(self, model_name: str, cache_dir: Path | None = None) -> None:
        self._model_name = model_name
        # fastembed's default cache is the system TEMP dir, which Windows
        # cleans — pin it somewhere durable or the 130MB download recurs.
        self._cache_dir = cache_dir
        self._model: Any = None
        self._lock = asyncio.Lock()

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        await self._ensure_model()
        vectors = await asyncio.to_thread(self._embed_sync, texts)
        return vectors

    async def _ensure_model(self) -> None:
        if self._model is not None:
            return
        async with self._lock:
            if self._model is not None:
                return
            logger.info(
                "Loading embedding model {!r} (one-time download on first run)",
                self._model_name,
            )
            self._model = await asyncio.to_thread(self._load_sync)
            logger.debug("Embedding model ready")

    def _load_sync(self) -> Any:
        from fastembed import TextEmbedding  # heavy import deferred

        kwargs: dict[str, Any] = {"model_name": self._model_name}
        if self._cache_dir is not None:
            self._cache_dir.mkdir(parents=True, exist_ok=True)
            kwargs["cache_dir"] = str(self._cache_dir)
        return TextEmbedding(**kwargs)

    def _embed_sync(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._model.embed(texts)]
