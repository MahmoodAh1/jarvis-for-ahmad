"""Cartesia Ink-Whisper speech-to-text.

The captured utterance is wrapped as an in-memory WAV and transcribed in one
batch call after endpointing. (True streaming STT is a later optimization;
utterances are short, so batch latency is dominated by the model, not upload.)
"""

from __future__ import annotations

import io
import wave

from loguru import logger

from assistant.config.settings import STTSettings
from assistant.core.errors import JarvisError
from assistant.voice.audio import SAMPLE_RATE


def pcm_to_wav(pcm: bytes, sample_rate: int = SAMPLE_RATE) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)  # int16
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)
    return buffer.getvalue()


class CartesiaInkSTT:
    def __init__(self, settings: STTSettings, api_key: str) -> None:
        from cartesia import AsyncCartesia

        self._client = AsyncCartesia(api_key=api_key)
        self._model = settings.model
        self._language = settings.language

    async def transcribe(self, pcm: bytes) -> str:
        if not pcm:
            return ""
        wav = pcm_to_wav(pcm)
        try:
            response = await self._client.stt.transcribe(
                file=("utterance.wav", wav, "audio/wav"),
                model=self._model,
                language=self._language,
            )
        except Exception as exc:
            logger.error("Cartesia STT failed: {}", exc)
            raise JarvisError(f"speech-to-text failed: {exc}") from exc
        return (response.text or "").strip()

    async def close(self) -> None:
        await self._client.close()
