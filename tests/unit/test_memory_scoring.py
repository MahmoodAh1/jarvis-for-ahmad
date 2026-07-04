"""Retrieval scoring and decay math (pure functions)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from assistant.config.settings import DecayHalfLives, RetrievalWeights
from assistant.memory.retrieval import (
    combined_score,
    effective_importance,
    recency_score,
)
from assistant.models.memory import MemoryRecord, MemoryType

NOW = datetime(2026, 7, 4, 12, 0, tzinfo=UTC)
HALF_LIVES = DecayHalfLives()  # episodic 14d, semantic 90d, procedural 180d
WEIGHTS = RetrievalWeights()  # 0.5 / 0.3 / 0.2


def _record(
    memory_type: MemoryType = MemoryType.EPISODIC,
    importance: int = 5,
    days_since_access: float = 0,
) -> MemoryRecord:
    accessed = NOW - timedelta(days=days_since_access)
    return MemoryRecord(
        type=memory_type,
        content="x",
        importance=importance,
        created_at=accessed,
        last_accessed_at=accessed,
    )


def test_recency_is_one_when_fresh() -> None:
    assert recency_score(_record(), NOW, HALF_LIVES) == pytest.approx(1.0)


def test_recency_halves_at_half_life() -> None:
    record = _record(days_since_access=14)  # one episodic half-life
    assert recency_score(record, NOW, HALF_LIVES) == pytest.approx(0.5)


def test_semantic_decays_slower_than_episodic() -> None:
    episodic = _record(MemoryType.EPISODIC, days_since_access=30)
    semantic = _record(MemoryType.SEMANTIC, days_since_access=30)
    assert recency_score(semantic, NOW, HALF_LIVES) > recency_score(
        episodic, NOW, HALF_LIVES
    )


def test_profile_never_decays() -> None:
    record = _record(MemoryType.PROFILE, days_since_access=1000)
    assert recency_score(record, NOW, HALF_LIVES) == 1.0
    assert effective_importance(record, NOW, HALF_LIVES) == record.importance


def test_effective_importance_drives_archival_decisions() -> None:
    stale_trivia = _record(importance=2, days_since_access=56)  # 4 half-lives
    assert effective_importance(stale_trivia, NOW, HALF_LIVES) == pytest.approx(0.125)
    fresh_core = _record(importance=9, days_since_access=1)
    assert effective_importance(fresh_core, NOW, HALF_LIVES) > 8


def test_combined_score_prefers_similar_important_recent() -> None:
    strong = combined_score(0.9, _record(importance=8), NOW, WEIGHTS, HALF_LIVES)
    weak = combined_score(
        0.3, _record(importance=2, days_since_access=28), NOW, WEIGHTS, HALF_LIVES
    )
    assert strong > weak
    assert 0 <= weak < strong <= 1.0


def test_similarity_dominates_per_weights() -> None:
    similar_trivial = combined_score(
        0.95, _record(importance=1), NOW, WEIGHTS, HALF_LIVES
    )
    dissimilar_vital = combined_score(
        0.1, _record(importance=10), NOW, WEIGHTS, HALF_LIVES
    )
    assert similar_trivial > dissimilar_vital
