"""Memory extractor: candidate parsing, capping, graceful failure."""

from __future__ import annotations

from assistant.llm.base import FinishReason, LLMRequest, LLMResponse
from assistant.memory.extractor import MemoryExtractor
from assistant.models.memory import MemoryType
from assistant.models.messages import ChatMessage, Role, TokenUsage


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


async def test_extracts_candidates() -> None:
    router = FakeRouter(
        [
            '{"memories": [{"content": "User prefers uv over Poetry", '
            '"type": "procedural", "importance": 6, "entities": ["uv"]}]}'
        ]
    )
    extractor = MemoryExtractor(router, max_per_exchange=5)  # type: ignore[arg-type]
    candidates = await extractor.extract("always use uv", "Noted.")
    assert len(candidates) == 1
    assert candidates[0].type is MemoryType.PROCEDURAL
    assert candidates[0].importance == 6


async def test_caps_candidates_per_exchange() -> None:
    many = ", ".join(
        f'{{"content": "fact {i}", "type": "semantic", "importance": 5}}'
        for i in range(6)
    )
    router = FakeRouter([f'{{"memories": [{many}]}}'])
    extractor = MemoryExtractor(router, max_per_exchange=3)  # type: ignore[arg-type]
    candidates = await extractor.extract("...", "...")
    assert len(candidates) == 3


async def test_llm_failure_returns_empty_not_raise() -> None:
    router = FakeRouter(["not json at all", "still not json"])
    extractor = MemoryExtractor(router, max_per_exchange=5)  # type: ignore[arg-type]
    assert await extractor.extract("hi", "hello") == []


async def test_disabled_extractor_skips_llm() -> None:
    router = FakeRouter(["should never be called"])
    extractor = MemoryExtractor(router, max_per_exchange=0)  # type: ignore[arg-type]
    assert await extractor.extract("hi", "hello") == []
    assert router.calls == 0
