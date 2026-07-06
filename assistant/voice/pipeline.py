"""The voice pipeline (ARCHITECTURE.md §11) — a kernel component.

One capture loop reads mic frames and dispatches by state:

- IDLE: run the wake-word detector; on a hit, start listening.
- LISTENING: run VAD, accumulate audio; end the utterance after enough
  trailing silence (or a max-duration guard), then handle it.
- THINKING/SPEAKING: keep running the wake-word detector so the user can say
  the wake word to barge in — which flushes playback and starts a new capture.

Utterance handling (STT -> brain -> sentence-chunked TTS -> speaker) runs in a
separate task so the capture loop stays responsive for barge-in. Any failure
in setup (no mic, model download, missing key) disables voice and logs it;
the assistant keeps working in text mode.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from loguru import logger

from assistant.config.settings import VoiceSettings
from assistant.core.events.bus import EventBus
from assistant.voice.audio import FRAME_SAMPLES, SAMPLE_RATE, AudioSink, AudioSource
from assistant.voice.chunking import SentenceAccumulator
from assistant.voice.events import (
    BargeInEvent,
    TranscriptFinalEvent,
    WakeDetectedEvent,
)
from assistant.voice.state import VoiceState, VoiceStateMachine
from assistant.voice.stt.base import SpeechToText
from assistant.voice.tts.base import TextToSpeech
from assistant.voice.vad import VoiceActivityDetector
from assistant.voice.wakeword import WakeWordDetector

if TYPE_CHECKING:
    from assistant.brain.orchestrator import Orchestrator

_FRAME_MS = FRAME_SAMPLES / SAMPLE_RATE * 1000
_MAX_UTTERANCE_S = 20.0


class VoicePipeline:
    name = "voice"
    stop_grace_s = 8.0

    def __init__(
        self,
        settings: VoiceSettings,
        bus: EventBus,
        orchestrator: Orchestrator,
        *,
        source: AudioSource,
        sink: AudioSink,
        wake: WakeWordDetector,
        vad: VoiceActivityDetector,
        stt: SpeechToText,
        tts: TextToSpeech,
    ) -> None:
        self._settings = settings
        self._bus = bus
        self._orchestrator = orchestrator
        self._source = source
        self._sink = sink
        self._wake = wake
        self._vad = vad
        self._stt = stt
        self._tts = tts
        self._machine = VoiceStateMachine(bus)

        self._utterance = bytearray()
        self._had_speech = False
        self._silence_ms = 0.0
        self._endpoint_ms = settings.stt.endpoint_silence_ms
        self._handle_task: asyncio.Task[None] | None = None
        self._loop_task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self._loop_task = asyncio.create_task(
            self._capture_loop(), name="voice-capture"
        )
        logger.info("Voice pipeline listening for the wake word")

    async def stop(self) -> None:
        for task in (self._loop_task, self._handle_task):
            if task is not None:
                task.cancel()
        await self._source.stop()
        await self._sink.stop()
        for closable in (self._stt, self._tts):
            try:
                await closable.close()
            except Exception:  # pragma: no cover - best-effort cleanup
                logger.debug("Error closing voice backend", exc_info=True)

    async def _capture_loop(self) -> None:
        try:
            async for frame in self._source.frames():
                await self._dispatch(frame)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Voice capture loop crashed — voice is now offline")

    async def _dispatch(self, frame) -> None:
        state = self._machine.state
        if state is VoiceState.IDLE:
            if await self._detect_wake(frame):
                await self._on_wake()
        elif state is VoiceState.LISTENING:
            await self._on_listening_frame(frame)
        elif state is VoiceState.SPEAKING and await self._detect_wake(frame):
            # Only while the assistant is actually speaking can the user barge
            # in by saying the wake word. During THINKING the response is being
            # produced — interrupting it there would just cancel the reply, so
            # frames are consumed and ignored.
            await self._barge_in()

    async def _detect_wake(self, frame) -> bool:
        # Wake/VAD inference is CPU-bound; run it off the event loop so audio
        # capture keeps draining (otherwise the mic queue overflows).
        return await asyncio.to_thread(self._wake.process, frame)

    async def _on_wake(self) -> None:
        await self._bus.publish(WakeDetectedEvent(source="voice"))
        # Clear the detector's rolling buffer so the just-heard wake word
        # doesn't immediately re-trigger during the following turn.
        self._wake.reset()
        self._reset_capture()
        await self._machine.transition(VoiceState.LISTENING)

    def _reset_capture(self) -> None:
        self._utterance = bytearray()
        self._had_speech = False
        self._silence_ms = 0.0
        self._vad.reset()

    async def _on_listening_frame(self, frame) -> None:
        self._utterance += frame.tobytes()
        if await asyncio.to_thread(self._vad.is_speech, frame):
            self._had_speech = True
            self._silence_ms = 0.0
        else:
            self._silence_ms += _FRAME_MS

        too_long = len(self._utterance) / 2 / SAMPLE_RATE >= _MAX_UTTERANCE_S
        ended = self._had_speech and self._silence_ms >= self._endpoint_ms
        if ended or (too_long and self._had_speech):
            pcm = bytes(self._utterance)
            self._utterance = bytearray()
            await self._machine.transition(VoiceState.THINKING)
            self._handle_task = asyncio.create_task(
                self._handle_utterance(pcm), name="voice-utterance"
            )

    async def _handle_utterance(self, pcm: bytes) -> None:
        try:
            transcript = await self._stt.transcribe(pcm)
            if not transcript:
                logger.debug("Empty transcript; returning to idle")
                await self._machine.transition(VoiceState.IDLE)
                return
            logger.info("Heard: {!r}", transcript)
            await self._bus.publish(
                TranscriptFinalEvent(source="voice", text=transcript)
            )
            await self._speak_response(transcript)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Utterance handling failed")
        finally:
            if self._machine.state in (VoiceState.THINKING, VoiceState.SPEAKING):
                await self._machine.transition(VoiceState.IDLE)

    async def _speak_response(self, transcript: str) -> None:
        accumulator = SentenceAccumulator()
        spoke = False
        async for delta in self._orchestrator.stream_turn(transcript):
            for sentence in accumulator.feed(delta):
                spoke = await self._say(sentence, first=not spoke) or spoke
        remainder = accumulator.flush()
        if remainder:
            await self._say(remainder, first=not spoke)

    async def _say(self, text: str, *, first: bool) -> bool:
        if self._machine.state is VoiceState.THINKING:
            await self._machine.transition(VoiceState.SPEAKING)
        if first and hasattr(self._sink, "begin_utterance"):
            self._sink.begin_utterance()
        async for chunk in self._tts.synthesize(text):
            await self._sink.play(chunk)
        return True

    async def _barge_in(self) -> None:
        logger.info("Barge-in — interrupting playback")
        await self._bus.publish(BargeInEvent(source="voice"))
        await self._sink.flush()
        if self._handle_task is not None:
            self._handle_task.cancel()
            self._handle_task = None
        self._wake.reset()
        await self._machine.transition(VoiceState.LISTENING)
        self._reset_capture()
