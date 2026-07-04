"""Voice pipeline state machine (ARCHITECTURE.md §11).

IDLE -> LISTENING -> THINKING -> SPEAKING -> IDLE, with barge-in able to jump
from SPEAKING back to LISTENING. Every transition publishes a bus event so the
UI (and logs) always reflect true state.
"""

from __future__ import annotations

from enum import StrEnum

from loguru import logger

from assistant.core.events.bus import EventBus
from assistant.models.events import Event

STATE_CHANGED = "voice.state.changed"


class VoiceState(StrEnum):
    IDLE = "idle"  # waiting for the wake word
    LISTENING = "listening"  # capturing the user's utterance
    THINKING = "thinking"  # brain is producing a response
    SPEAKING = "speaking"  # TTS is playing


class VoiceStateChanged(Event):
    topic: str = STATE_CHANGED
    old_state: VoiceState
    new_state: VoiceState


# Allowed transitions; anything else is a bug and is logged + rejected.
_ALLOWED: dict[VoiceState, set[VoiceState]] = {
    VoiceState.IDLE: {VoiceState.LISTENING},
    VoiceState.LISTENING: {VoiceState.THINKING, VoiceState.IDLE},
    VoiceState.THINKING: {VoiceState.SPEAKING, VoiceState.IDLE},
    VoiceState.SPEAKING: {VoiceState.IDLE, VoiceState.LISTENING},
}


class VoiceStateMachine:
    def __init__(self, bus: EventBus) -> None:
        self._bus = bus
        self._state = VoiceState.IDLE

    @property
    def state(self) -> VoiceState:
        return self._state

    async def transition(self, new_state: VoiceState) -> bool:
        if new_state == self._state:
            return True
        if new_state not in _ALLOWED[self._state]:
            logger.warning("Rejected voice transition {} -> {}", self._state, new_state)
            return False
        old = self._state
        self._state = new_state
        logger.debug("Voice state {} -> {}", old, new_state)
        await self._bus.publish(
            VoiceStateChanged(source="voice", old_state=old, new_state=new_state)
        )
        return True
