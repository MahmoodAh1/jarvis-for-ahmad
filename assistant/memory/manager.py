"""Memory manager: the single façade the rest of the system talks to.

Kernel component owning the database, the vector index, and the embedder.
Write path (post-turn, background): extract -> dedupe -> store.
Read path (per turn): embed query -> vector candidates -> rescore -> top-k.
Maintenance: decay-archive + consolidation, exposed for the scheduler
milestone and the ``/memory maintain`` command.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime

from loguru import logger

from assistant.config.settings import AppSettings
from assistant.database.engine import Database
from assistant.database.repositories.conversations import ConversationRepository
from assistant.database.repositories.memories import MemoryRepository
from assistant.memory.consolidation import Consolidator, cluster_by_similarity
from assistant.memory.embeddings import Embedder
from assistant.memory.extractor import CandidateMemory, MemoryExtractor
from assistant.memory.retrieval import combined_score, effective_importance
from assistant.memory.stores.vector import VectorStore
from assistant.models.memory import MemoryRecord, MemoryStatus, MemoryType
from assistant.models.messages import ChatMessage, Role
from assistant.utils.aio import spawn


@dataclass(frozen=True)
class MaintenanceReport:
    archived: int
    consolidated_clusters: int


class MemoryManager:
    name = "memory"
    stop_grace_s = 15.0  # shutdown may flush one final extraction (fast-model call)

    def __init__(
        self,
        settings: AppSettings,
        db: Database,
        vector: VectorStore,
        embedder: Embedder,
        extractor: MemoryExtractor | None,
        consolidator: Consolidator | None,
    ) -> None:
        self._settings = settings.memory
        self._profile = settings.app.profile
        self._db = db
        self._vector = vector
        self._embedder = embedder
        self._extractor = extractor
        self._consolidator = consolidator
        self._memories = MemoryRepository(db)
        self._conversations = ConversationRepository(db)
        self._conversation_id: str | None = None
        self._background: set[asyncio.Task[None]] = set()

    # -- lifecycle -----------------------------------------------------------

    async def start(self) -> None:
        await self._db.init()
        await self._vector.start()
        self._conversation_id = await self._conversations.create(self._profile)
        # Warm the embedding model off the boot path; first retrieve awaits it.
        self._track(spawn(self._warmup(), name="memory-warmup"))
        logger.info("Memory ready ({} active memories)", await self._vector.count())

    async def stop(self) -> None:
        if self._background:
            # Let in-flight extraction finish so the last exchange isn't lost.
            _done, pending = await asyncio.wait(self._background, timeout=10)
            for task in pending:
                task.cancel()
            if pending:
                logger.warning("{} memory task(s) cancelled at shutdown", len(pending))
        await self._db.dispose()

    async def _warmup(self) -> None:
        await self._embedder.embed(["warmup"])

    @property
    def conversation_id(self) -> str | None:
        return self._conversation_id

    # -- read path ------------------------------------------------------------

    async def retrieve(
        self, query: str, top_k: int | None = None
    ) -> list[MemoryRecord]:
        top_k = top_k or self._settings.retrieval_top_k
        if await self._vector.count() == 0:
            return []
        [query_vector] = await self._embedder.embed([query])
        hits = await self._vector.query(query_vector, top_k * 4)
        records = {
            str(r.id): r for r in await self._memories.get_many([h.id for h in hits])
        }
        now = datetime.now(UTC)
        scored = [
            (
                combined_score(
                    hit.similarity,
                    records[hit.id],
                    now,
                    self._settings.weights,
                    self._settings.half_lives,
                ),
                records[hit.id],
            )
            for hit in hits
            if hit.id in records
        ]
        scored.sort(key=lambda pair: pair[0], reverse=True)
        top = [record for _, record in scored[:top_k]]
        await self._memories.bump_access([str(r.id) for r in top], now)
        return top

    async def list_recent(self, limit: int = 15) -> list[MemoryRecord]:
        return await self._memories.recent(limit)

    # -- write path -----------------------------------------------------------

    async def remember(
        self, candidate: CandidateMemory
    ) -> tuple[MemoryRecord | None, bool]:
        """Store a candidate; returns (record, merged). Near-duplicates merge."""
        [vector] = await self._embedder.embed([candidate.content])
        near = await self._vector.query(vector, 1, where={"type": candidate.type.value})
        if near and near[0].similarity >= self._settings.dedupe_similarity:
            existing = await self._memories.get(near[0].id)
            if existing is not None and existing.status is MemoryStatus.ACTIVE:
                await self._memories.merge_bump(
                    near[0].id,
                    max(existing.importance, candidate.importance),
                    datetime.now(UTC),
                )
                logger.debug("Memory merged into existing: {}", existing.content[:80])
                return existing, True
        record = MemoryRecord(
            type=candidate.type,
            content=candidate.content,
            importance=candidate.importance,
            entities=candidate.entities,
        )
        await self._memories.add(record)
        await self._vector.add(
            str(record.id), vector, record.content, {"type": record.type.value}
        )
        logger.info(
            "Memory stored [{} {}]: {}",
            record.type.value,
            record.importance,
            record.content[:100],
        )
        return record, False

    def schedule_post_turn(
        self, user_text: str, assistant_text: str, turn_messages: list[ChatMessage]
    ) -> None:
        """Fire-and-forget persistence + extraction; never blocks the reply."""
        self._track(
            spawn(
                self._post_turn(user_text, assistant_text, turn_messages),
                name="memory-post-turn",
            )
        )

    async def _post_turn(
        self, user_text: str, assistant_text: str, turn_messages: list[ChatMessage]
    ) -> None:
        try:
            if self._conversation_id is not None:
                await self._conversations.add_messages(
                    self._conversation_id,
                    [ChatMessage(role=Role.USER, content=user_text), *turn_messages],
                )
            if self._extractor is None:
                return
            candidates = await self._extractor.extract(user_text, assistant_text)
            for candidate in candidates:
                await self.remember(candidate)
        except Exception:
            logger.exception("Post-turn memory processing failed")

    # -- maintenance ----------------------------------------------------------

    async def run_maintenance(self) -> MaintenanceReport:
        archived = await self._decay_archive()
        consolidated = await self._consolidate()
        logger.info(
            "Memory maintenance: {} archived, {} clusters consolidated",
            archived,
            consolidated,
        )
        return MaintenanceReport(archived=archived, consolidated_clusters=consolidated)

    async def _decay_archive(self) -> int:
        now = datetime.now(UTC)
        stale = [
            record
            for record in await self._memories.active()
            if effective_importance(record, now, self._settings.half_lives)
            < self._settings.archive_threshold
        ]
        if stale:
            ids = [str(r.id) for r in stale]
            await self._memories.set_status(ids, MemoryStatus.ARCHIVED)
            await self._vector.delete(ids)
        return len(stale)

    async def _consolidate(self) -> int:
        if self._consolidator is None:
            return 0
        items = await self._vector.get_all(where={"type": MemoryType.EPISODIC.value})
        if len(items) < self._settings.consolidation_min_cluster:
            return 0
        clusters = cluster_by_similarity(
            items,
            self._settings.consolidation_similarity,
            self._settings.consolidation_min_cluster,
        )[: self._consolidator.max_clusters_per_run]
        consolidated = 0
        for member_ids in clusters:
            records = await self._memories.get_many(member_ids)
            summary = await self._consolidator.summarize([r.content for r in records])
            if summary is None:
                continue
            await self.remember(
                CandidateMemory(
                    content=summary.summary,
                    type=MemoryType.SEMANTIC,
                    importance=summary.importance,
                )
            )
            await self._memories.set_status(member_ids, MemoryStatus.ARCHIVED)
            await self._vector.delete(member_ids)
            consolidated += 1
        return consolidated

    def _track(self, task: asyncio.Task[None]) -> None:
        self._background.add(task)
        task.add_done_callback(self._background.discard)
