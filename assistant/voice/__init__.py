"""Voice system: wake word, VAD, streaming STT/TTS, and the pipeline.

``build_voice_pipeline`` constructs the real (hardware-backed) pipeline and
returns None — with a clear log line — if voice can't run on this machine
(missing key, no ``voice_id``, missing mic/models). Voice is always optional;
the assistant runs in text mode without it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from loguru import logger

from assistant.config.settings import AppSettings
from assistant.core.events.bus import EventBus
from assistant.security.vault import SecretVault
from assistant.voice.pipeline import VoicePipeline

if TYPE_CHECKING:
    from assistant.brain.orchestrator import Orchestrator

__all__ = ["VoicePipeline", "build_voice_pipeline"]


def build_voice_pipeline(
    settings: AppSettings,
    bus: EventBus,
    orchestrator: Orchestrator,
    vault: SecretVault,
) -> VoicePipeline | None:
    voice = settings.voice
    if not voice.enabled:
        logger.info("Voice disabled by config")
        return None

    api_key = vault.get(voice.tts.api_key_env)
    if not api_key:
        logger.warning(
            "Voice needs {} (Cartesia) — running in text mode", voice.tts.api_key_env
        )
        return None
    if not voice.tts.voice_id:
        logger.warning("voice.tts.voice_id is not set — running in text mode")
        return None

    try:
        from assistant.voice.audio import MicrophoneSource, SpeakerSink
        from assistant.voice.stt.cartesia_ink import CartesiaInkSTT
        from assistant.voice.tts.cartesia_tts import CartesiaTTS
        from assistant.voice.vad import SileroVAD
        from assistant.voice.wakeword import OpenWakeWordDetector

        stt_key = vault.get(voice.stt.api_key_env) or api_key
        pipeline = VoicePipeline(
            voice,
            bus,
            orchestrator,
            source=MicrophoneSource(),
            sink=SpeakerSink(),
            wake=OpenWakeWordDetector(voice.wake.words, voice.wake.sensitivity),
            vad=SileroVAD(),
            stt=CartesiaInkSTT(voice.stt, stt_key),
            tts=CartesiaTTS(voice.tts, api_key),
        )
    except Exception as exc:
        logger.warning("Could not initialize voice ({}) — running in text mode", exc)
        return None
    return pipeline
