"""Text-to-speech interface."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable


@runtime_checkable
class TextToSpeech(Protocol):
    def synthesize(self, text: str) -> AsyncIterator[bytes]:
        """Yield 16 kHz mono int16 PCM chunks for ``text``."""
        ...

    async def close(self) -> None: ...
