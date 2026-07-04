"""The brain: one tool-calling loop per user turn (ARCHITECTURE.md §2).

Pipeline per turn: build context -> stream the chat model -> execute any tool
calls and feed results back -> repeat until the model answers in text (or the
iteration cap forces a final tools-disabled call so a runaway loop still ends
in an answer). Text deltas are yielded to the caller *and* published on the
bus, so the terminal today and voice/GUI later consume the same stream.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING
from uuid import uuid4

from loguru import logger

from assistant.brain.context import ContextBuilder
from assistant.brain.conversation import Conversation
from assistant.brain.events import (
    ResponseChunkEvent,
    ResponseCompletedEvent,
    TurnStartedEvent,
)
from assistant.brain.tool_executor import ToolExecutor
from assistant.config.settings import AppSettings
from assistant.core.errors import LLMError
from assistant.core.events.bus import EventBus
from assistant.llm.base import LLMRequest, LLMResponse
from assistant.llm.router import ModelRouter
from assistant.models.memory import MemoryRecord
from assistant.models.messages import ChatMessage, Role
from assistant.tools.registry import ToolRegistry

if TYPE_CHECKING:
    from assistant.memory.manager import MemoryManager
    from assistant.security.service import SecurityService


class Orchestrator:
    def __init__(
        self,
        settings: AppSettings,
        router: ModelRouter,
        tools: ToolRegistry,
        bus: EventBus,
        memory: MemoryManager | None = None,
        security: SecurityService | None = None,
    ) -> None:
        self._settings = settings
        self._router = router
        self._tools = tools
        self._bus = bus
        self._memory = memory
        self._context = ContextBuilder(settings)
        self._executor = ToolExecutor(
            tools, bus, timeout_s=settings.brain.tool_timeout_s, security=security
        )
        self.conversation = Conversation()
        # Terminal and voice can both drive the brain; serialize turns so they
        # never interleave writes to the shared conversation.
        self._turn_lock = asyncio.Lock()

    async def run_turn(self, user_text: str) -> str:
        """Convenience wrapper: run a full turn and return the complete reply."""
        parts = [delta async for delta in self.stream_turn(user_text)]
        return "".join(parts)

    async def stream_turn(self, user_text: str) -> AsyncIterator[str]:
        async with self._turn_lock:
            async for delta in self._run_locked_turn(user_text):
                yield delta

    async def _run_locked_turn(self, user_text: str) -> AsyncIterator[str]:
        turn_id = uuid4()
        await self._bus.publish(
            TurnStartedEvent(source="brain", correlation_id=turn_id, text=user_text)
        )
        memories: list[MemoryRecord] = []
        if self._memory is not None:
            try:
                memories = await self._memory.retrieve(user_text)
            except Exception:
                # A broken memory system degrades the answer; it must not kill it.
                logger.exception("Memory retrieval failed; continuing without")
        base = self._context.build(
            self.conversation.window(self._settings.brain.max_history_messages),
            user_text,
            memories=memories,
        )
        turn_messages: list[ChatMessage] = []
        text_parts: list[str] = []
        max_iterations = self._settings.brain.max_tool_iterations

        for iteration in range(max_iterations + 1):
            # The extra final iteration runs with tools disabled: a runaway
            # tool loop must still end in a text answer for the user.
            allow_tools = iteration < max_iterations and bool(self._tools.specs())
            request = LLMRequest(
                messages=[*base, *turn_messages],
                tools=self._tools.specs() if allow_tools else [],
            )
            final: LLMResponse | None = None
            async for chunk in self._router.stream("chat", request):
                if chunk.delta:
                    text_parts.append(chunk.delta)
                    await self._bus.publish(
                        ResponseChunkEvent(
                            source="brain", correlation_id=turn_id, delta=chunk.delta
                        )
                    )
                    yield chunk.delta
                if chunk.response is not None:
                    final = chunk.response
            if final is None:
                raise LLMError("provider stream ended without a final response")

            turn_messages.append(final.message)
            if not final.message.tool_calls:
                break
            if iteration == max_iterations - 1:
                logger.warning(
                    "Turn hit the {}-iteration tool limit; forcing a final answer",
                    max_iterations,
                )
            for call in final.message.tool_calls:
                result = await self._executor.run(call, turn_id)
                turn_messages.append(
                    ChatMessage(
                        role=Role.TOOL, content=result.content, tool_call_id=call.id
                    )
                )

        self.conversation.extend(
            [ChatMessage(role=Role.USER, content=user_text), *turn_messages]
        )
        full_text = "".join(text_parts)
        if self._memory is not None:
            self._memory.schedule_post_turn(user_text, full_text, turn_messages)
        await self._bus.publish(
            ResponseCompletedEvent(
                source="brain", correlation_id=turn_id, text=full_text
            )
        )
