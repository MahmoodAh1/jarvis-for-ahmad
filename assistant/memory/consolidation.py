"""Consolidation: clusters of similar episodic memories compress into one
semantic memory ("user consistently prefers dark themes" replaces N episodes).

Greedy cosine clustering over the active episodic embeddings, then one fast-
model summarization per cluster. Sources are archived (recoverable), and the
new semantic memory is indexed like any other.
"""

from __future__ import annotations

from loguru import logger
from pydantic import BaseModel, Field

from assistant.core.errors import LLMError
from assistant.llm.router import ModelRouter
from assistant.llm.structured import generate_structured
from assistant.models.messages import ChatMessage, Role

_MAX_CLUSTERS_PER_RUN = 5

_INSTRUCTIONS = """\
Merge these related memories about the same user into ONE self-contained
sentence that preserves every durable fact. Importance: 1-10."""


class ConsolidatedMemory(BaseModel):
    summary: str = Field(min_length=1, max_length=500)
    importance: int = Field(ge=1, le=10)


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = sum(x * x for x in a) ** 0.5
    norm_b = sum(y * y for y in b) ** 0.5
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def cluster_by_similarity(
    items: list[tuple[str, list[float]]], threshold: float, min_size: int
) -> list[list[str]]:
    """Greedy single-pass clustering; adequate for the few hundred memories
    a personal assistant accumulates (guarded upstream)."""
    clusters: list[list[str]] = []
    assigned: set[str] = set()
    for anchor_id, anchor_vec in items:
        if anchor_id in assigned:
            continue
        members = [anchor_id]
        for other_id, other_vec in items:
            if other_id == anchor_id or other_id in assigned:
                continue
            if _cosine(anchor_vec, other_vec) >= threshold:
                members.append(other_id)
        if len(members) >= min_size:
            clusters.append(members)
            assigned.update(members)
    return clusters


class Consolidator:
    def __init__(self, router: ModelRouter) -> None:
        self._router = router

    async def summarize(self, contents: list[str]) -> ConsolidatedMemory | None:
        messages = [
            ChatMessage(role=Role.SYSTEM, content=_INSTRUCTIONS),
            ChatMessage(role=Role.USER, content="\n".join(f"- {c}" for c in contents)),
        ]
        try:
            return await generate_structured(
                self._router, "fast", messages, ConsolidatedMemory
            )
        except LLMError as exc:
            logger.warning("Consolidation summarize failed: {}", exc)
            return None

    @property
    def max_clusters_per_run(self) -> int:
        return _MAX_CLUSTERS_PER_RUN
