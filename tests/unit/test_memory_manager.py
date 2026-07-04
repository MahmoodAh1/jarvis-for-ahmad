"""Memory manager: store/dedupe/retrieve/decay/consolidation with a fake
embedder and an ephemeral Chroma index (no model downloads, no network)."""

from __future__ import annotations

import asyncio
import random
import zlib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from assistant.config.loader import load_settings
from assistant.config.settings import AppSettings
from assistant.database.engine import Database
from assistant.database.repositories.conversations import ConversationRepository
from assistant.database.repositories.memories import MemoryRepository
from assistant.llm.base import FinishReason, LLMRequest, LLMResponse
from assistant.memory.consolidation import Consolidator
from assistant.memory.extractor import CandidateMemory
from assistant.memory.manager import MemoryManager
from assistant.memory.stores.vector import VectorStore
from assistant.models.memory import MemoryType
from assistant.models.messages import ChatMessage, Role, TokenUsage

REPO_CONFIG = Path(__file__).resolve().parents[2] / "config"


class FakeEmbedder:
    """Deterministic vectors; a table pins chosen texts to chosen vectors."""

    def __init__(self, table: dict[str, list[float]] | None = None) -> None:
        self._table = table or {}

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._table.get(text, self._hashed(text)) for text in texts]

    @staticmethod
    def _hashed(text: str) -> list[float]:
        rng = random.Random(zlib.crc32(text.encode()))
        vector = [rng.uniform(-1, 1) for _ in range(8)]
        norm = sum(x * x for x in vector) ** 0.5
        return [x / norm for x in vector]


class FakeRouter:
    def __init__(self, replies: list[str]) -> None:
        self._replies = replies
        self.calls = 0

    async def complete(self, role: str, request: LLMRequest) -> LLMResponse:
        reply = self._replies[min(self.calls, len(self._replies) - 1)]
        self.calls += 1
        return LLMResponse(
            message=ChatMessage(role=Role.ASSISTANT, content=reply),
            usage=TokenUsage(),
            model="m",
            provider="fake",
            finish_reason=FinishReason.STOP,
        )


class StubExtractor:
    def __init__(self, candidates: list[CandidateMemory]) -> None:
        self._candidates = candidates
        self.calls: list[tuple[str, str]] = []

    async def extract(
        self, user_text: str, assistant_text: str
    ) -> list[CandidateMemory]:
        self.calls.append((user_text, assistant_text))
        return self._candidates


def _settings() -> AppSettings:
    return load_settings(config_dir=REPO_CONFIG)


async def _make_manager(
    tmp_path: Path,
    embedder: FakeEmbedder,
    extractor: StubExtractor | None = None,
    consolidator: Consolidator | None = None,
) -> tuple[MemoryManager, Database, VectorStore]:
    db = Database(tmp_path / f"{uuid4().hex[:8]}.db")
    vector = VectorStore(None, collection=f"test_{uuid4().hex[:8]}")
    manager = MemoryManager(_settings(), db, vector, embedder, extractor, consolidator)
    await manager.start()
    return manager, db, vector


def _candidate(
    content: str, importance: int = 5, memory_type: MemoryType = MemoryType.SEMANTIC
):
    return CandidateMemory(content=content, type=memory_type, importance=importance)


async def test_remember_stores_and_retrieve_finds(tmp_path: Path) -> None:
    manager, _db, _vector = await _make_manager(tmp_path, FakeEmbedder())
    try:
        record, merged = await manager.remember(
            _candidate("user's favorite editor is VS Code")
        )
        assert record is not None and merged is False
        found = await manager.retrieve("user's favorite editor is VS Code")
        assert found and found[0].content == "user's favorite editor is VS Code"
        assert found[0].access_count == 0  # bump lands after this read snapshot
    finally:
        await manager.stop()


async def test_near_duplicates_merge_and_reinforce(tmp_path: Path) -> None:
    same = [1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
    embedder = FakeEmbedder(
        {"user loves VS Code": same, "the user loves VS Code": same}
    )
    manager, db, _ = await _make_manager(tmp_path, embedder)
    try:
        first, merged_first = await manager.remember(
            _candidate("user loves VS Code", 5)
        )
        second, merged_second = await manager.remember(
            _candidate("the user loves VS Code", 8)
        )
        assert merged_first is False and merged_second is True
        assert second is not None and second.id == first.id  # type: ignore[union-attr]
        repo = MemoryRepository(db)
        active = await repo.active()
        assert len(active) == 1
        assert active[0].importance == 8  # reinforced upward, never down
    finally:
        await manager.stop()


async def test_retrieve_ranks_relevant_first_and_bumps_access(tmp_path: Path) -> None:
    vec_a = [1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
    vec_b = [0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
    embedder = FakeEmbedder({"fact A": vec_a, "fact B": vec_b, "query near A": vec_a})
    manager, db, _ = await _make_manager(tmp_path, embedder)
    try:
        await manager.remember(_candidate("fact A"))
        await manager.remember(_candidate("fact B"))
        results = await manager.retrieve("query near A", top_k=2)
        assert results[0].content == "fact A"
        repo = MemoryRepository(db)
        reloaded = await repo.active()
        assert all(r.access_count >= 1 for r in reloaded if r.content == "fact A")
    finally:
        await manager.stop()


async def test_maintenance_archives_stale_low_importance(tmp_path: Path) -> None:
    manager, db, vector = await _make_manager(tmp_path, FakeEmbedder())
    try:
        stale, _ = await manager.remember(
            _candidate("mentioned rain once", 1, MemoryType.EPISODIC)
        )
        keep, _ = await manager.remember(
            _candidate("user's company is their livelihood", 9, MemoryType.SEMANTIC)
        )
        assert stale is not None and keep is not None
        repo = MemoryRepository(db)
        long_ago = datetime.now(UTC) - timedelta(days=100)
        await repo.merge_bump(str(stale.id), importance=1, now=long_ago)

        report = await manager.run_maintenance()
        assert report.archived == 1
        active = await repo.active()
        assert [r.id for r in active] == [keep.id]
        assert await vector.count() == 1  # archived vector removed from the index
    finally:
        await manager.stop()


def _norm(vector: list[float]) -> list[float]:
    magnitude = sum(x * x for x in vector) ** 0.5
    return [x / magnitude for x in vector]


async def test_consolidation_compresses_episodic_cluster(tmp_path: Path) -> None:
    # Similar enough to cluster (cos ~0.876 >= 0.82) but NOT enough to dedupe
    # on insert (< 0.9) — identical vectors would merge in remember() and
    # leave nothing to consolidate.
    embedder = FakeEmbedder(
        {
            "picked dark theme": _norm([1.0, 0.0, 0, 0, 0, 0, 0, 0]),
            "chose dark mode again": _norm([1.0, 0.55, 0, 0, 0, 0, 0, 0]),
            "asked for dark UI": _norm([1.0, -0.55, 0, 0, 0, 0, 0, 0]),
        }
    )
    contents = ["picked dark theme", "chose dark mode again", "asked for dark UI"]
    consolidator = Consolidator(
        FakeRouter(
            ['{"summary": "user consistently prefers dark themes", "importance": 7}']
        )
    )
    manager, db, _ = await _make_manager(tmp_path, embedder, consolidator=consolidator)
    try:
        for content in contents:
            await manager.remember(_candidate(content, 5, MemoryType.EPISODIC))

        report = await manager.run_maintenance()
        assert report.consolidated_clusters == 1
        repo = MemoryRepository(db)
        active = await repo.active()
        assert len(active) == 1
        assert active[0].type is MemoryType.SEMANTIC
        assert "dark themes" in active[0].content
    finally:
        await manager.stop()


async def test_post_turn_persists_messages_and_extracts(tmp_path: Path) -> None:
    extractor = StubExtractor([_candidate("user prefers concise answers", 6)])
    manager, db, vector = await _make_manager(
        tmp_path, FakeEmbedder(), extractor=extractor
    )
    try:
        manager.schedule_post_turn(
            "keep it short",
            "Understood.",
            [ChatMessage(role=Role.ASSISTANT, content="Understood.")],
        )
        for _ in range(200):
            if await vector.count() > 0:
                break
            await asyncio.sleep(0.01)
        assert await vector.count() == 1
        assert extractor.calls == [("keep it short", "Understood.")]
        conversations = ConversationRepository(db)
        assert manager.conversation_id is not None
        assert await conversations.message_count(manager.conversation_id) == 2
    finally:
        await manager.stop()
