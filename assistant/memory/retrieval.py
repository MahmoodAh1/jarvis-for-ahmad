"""Retrieval scoring (the generative-agents formula) and decay math.

score = w_sim * similarity + w_imp * importance/10 + w_rec * 0.5^(age/half_life)

Decay never mutates stored importance: maintenance computes an *effective*
importance from age-since-access and archives memories that fall below the
threshold. Accessing a memory refreshes it (last_accessed_at moves forward).
Profile memories never decay.
"""

from __future__ import annotations

from datetime import datetime

from assistant.config.settings import DecayHalfLives, RetrievalWeights
from assistant.models.memory import MemoryRecord, MemoryType


def half_life_days(memory_type: MemoryType, half_lives: DecayHalfLives) -> float | None:
    return {
        MemoryType.EPISODIC: float(half_lives.episodic_days),
        MemoryType.SEMANTIC: float(half_lives.semantic_days),
        MemoryType.PROCEDURAL: float(half_lives.procedural_days),
        MemoryType.PROFILE: None,  # never decays
    }[memory_type]


def recency_score(
    record: MemoryRecord, now: datetime, half_lives: DecayHalfLives
) -> float:
    half_life = half_life_days(record.type, half_lives)
    if half_life is None:
        return 1.0
    age_days = max((now - record.last_accessed_at).total_seconds() / 86_400, 0.0)
    return 0.5 ** (age_days / half_life)


def effective_importance(
    record: MemoryRecord, now: datetime, half_lives: DecayHalfLives
) -> float:
    """Importance discounted by staleness; drives archival, not retrieval."""
    return record.importance * recency_score(record, now, half_lives)


def combined_score(
    similarity: float,
    record: MemoryRecord,
    now: datetime,
    weights: RetrievalWeights,
    half_lives: DecayHalfLives,
) -> float:
    return (
        weights.similarity * similarity
        + weights.importance * (record.importance / 10)
        + weights.recency * recency_score(record, now, half_lives)
    )
