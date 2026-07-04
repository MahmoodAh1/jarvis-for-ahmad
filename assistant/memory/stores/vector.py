"""ChromaDB vector index (embedded, cosine space).

SQLite remains the source of truth; this store only indexes active memories
for similarity search. Chroma's client is synchronous, so every call runs in
a worker thread. ``persist_dir=None`` gives an in-process ephemeral store,
used by tests.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from loguru import logger


@dataclass(frozen=True)
class VectorHit:
    id: str
    similarity: float  # cosine similarity in [-1, 1]


class VectorStore:
    def __init__(self, persist_dir: Path | None, collection: str = "memories") -> None:
        self._persist_dir = persist_dir
        self._collection_name = collection
        self._collection: Any = None

    async def start(self) -> None:
        self._collection = await asyncio.to_thread(self._connect_sync)
        logger.debug(
            "Vector store ready ({} items)",
            await asyncio.to_thread(self._collection.count),
        )

    def _connect_sync(self) -> Any:
        import chromadb  # heavy import deferred

        settings = chromadb.Settings(anonymized_telemetry=False, allow_reset=False)
        if self._persist_dir is None:
            client = chromadb.EphemeralClient(settings=settings)
        else:
            self._persist_dir.mkdir(parents=True, exist_ok=True)
            client = chromadb.PersistentClient(
                path=str(self._persist_dir), settings=settings
            )
        return client.get_or_create_collection(
            self._collection_name, metadata={"hnsw:space": "cosine"}
        )

    async def add(
        self,
        item_id: str,
        embedding: list[float],
        document: str,
        metadata: dict[str, Any],
    ) -> None:
        await asyncio.to_thread(
            self._collection.add,
            ids=[item_id],
            embeddings=[embedding],
            documents=[document],
            metadatas=[metadata],
        )

    async def query(
        self,
        embedding: list[float],
        top_k: int,
        where: dict[str, Any] | None = None,
    ) -> list[VectorHit]:
        count = await asyncio.to_thread(self._collection.count)
        if count == 0:
            return []
        result = await asyncio.to_thread(
            self._collection.query,
            query_embeddings=[embedding],
            n_results=min(top_k, count),
            where=where,
        )
        ids = result["ids"][0]
        distances = result["distances"][0]
        return [
            VectorHit(id=item_id, similarity=1.0 - distance)
            for item_id, distance in zip(ids, distances, strict=True)
        ]

    async def get_all(
        self, where: dict[str, Any] | None = None
    ) -> list[tuple[str, list[float]]]:
        """All (id, embedding) pairs, optionally filtered — used by consolidation."""
        result = await asyncio.to_thread(
            self._collection.get, where=where, include=["embeddings"]
        )
        embeddings = result["embeddings"]
        if embeddings is None:
            return []
        return [
            (item_id, list(vector))
            for item_id, vector in zip(result["ids"], embeddings, strict=True)
        ]

    async def delete(self, ids: list[str]) -> None:
        if ids:
            await asyncio.to_thread(self._collection.delete, ids=ids)

    async def count(self) -> int:
        return int(await asyncio.to_thread(self._collection.count))
