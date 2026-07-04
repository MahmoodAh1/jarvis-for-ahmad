"""Speech-to-text interface."""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class SpeechToText(Protocol):
    async def transcribe(self, pcm: bytes) -> str:
        """Transcribe 16 kHz mono int16 PCM to text (empty string if silence)."""
        ...

    async def close(self) -> None: ...
