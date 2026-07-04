"""User confirmation flow, channel-agnostic.

Whatever surface is active (terminal today; voice and GUI later) registers a
prompt callback. Requests are published on the bus for observability either
way. Fail-safe defaults: no prompt registered, a timeout, or a prompt crash
all resolve to *denied*.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from uuid import UUID

from loguru import logger

from assistant.core.events.bus import EventBus
from assistant.security.events import (
    ConfirmationRequiredEvent,
    ConfirmationResolvedEvent,
)

ConfirmationPrompt = Callable[[str], Awaitable[bool]]


class ConfirmationService:
    def __init__(self, bus: EventBus, *, timeout_s: float = 60.0) -> None:
        self._bus = bus
        self._timeout_s = timeout_s
        self._prompt: ConfirmationPrompt | None = None

    def register_prompt(self, prompt: ConfirmationPrompt) -> None:
        self._prompt = prompt

    async def confirm(
        self, description: str, correlation_id: UUID | None = None
    ) -> bool:
        await self._bus.publish(
            ConfirmationRequiredEvent(
                source="security",
                correlation_id=correlation_id,
                description=description,
            )
        )
        approved = False
        if self._prompt is None:
            logger.warning(
                "Confirmation required but no prompt surface registered — denying: {}",
                description,
            )
        else:
            try:
                approved = await asyncio.wait_for(
                    self._prompt(description), self._timeout_s
                )
            except TimeoutError:
                logger.warning(
                    "Confirmation timed out after {}s — denied", self._timeout_s
                )
            except Exception:
                logger.exception("Confirmation prompt failed — denying")
        await self._bus.publish(
            ConfirmationResolvedEvent(
                source="security",
                correlation_id=correlation_id,
                description=description,
                approved=approved,
            )
        )
        return approved
