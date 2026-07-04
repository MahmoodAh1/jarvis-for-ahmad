"""Voice pipeline bus events (state changes live in state.py)."""

from __future__ import annotations

from assistant.models.events import Event

WAKE_DETECTED = "voice.wake.detected"
TRANSCRIPT_FINAL = "voice.transcript.final"
BARGE_IN = "voice.barge_in"


class WakeDetectedEvent(Event):
    topic: str = WAKE_DETECTED


class TranscriptFinalEvent(Event):
    topic: str = TRANSCRIPT_FINAL
    text: str


class BargeInEvent(Event):
    topic: str = BARGE_IN
