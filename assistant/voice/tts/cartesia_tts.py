"""Cartesia Sonic streaming text-to-speech."""

from __future__ import annotations

from collections.abc import AsyncIterator

from loguru import logger

from assistant.config.settings import TTSSettings
from assistant.core.errors import JarvisError
from assistant.voice.audio import SAMPLE_RATE


class CartesiaTTS:
    def __init__(self, settings: TTSSettings, api_key: str) -> None:
        if not settings.voice_id:
            raise JarvisError(
                "voice.tts.voice_id is not set — pick a voice at play.cartesia.ai"
            )
        from cartesia import AsyncCartesia

        self._client = AsyncCartesia(api_key=api_key)
        self._model = settings.model
        self._voice_id = settings.voice_id
        self._speed = settings.speed

    async def synthesize(self, text: str) -> AsyncIterator[bytes]:
        try:
            stream = await self._client.tts.bytes(
                model_id=self._model,
                transcript=text,
                voice={"mode": "id", "id": self._voice_id},
                output_format={
                    "container": "raw",
                    "encoding": "pcm_s16le",
                    "sample_rate": SAMPLE_RATE,
                },
                speed=self._speed,
            )
            async for chunk in stream:
                yield chunk
        except Exception as exc:  # SDK raises assorted network/API errors
            logger.error("Cartesia TTS failed: {}", exc)
            raise JarvisError(f"text-to-speech failed: {exc}") from exc

    async def close(self) -> None:
        await self._client.close()
