"""Voice: state machine, sentence chunking, WAV, and the pipeline flow.

The mic/wake/VAD backends can't be exercised without hardware and a human
voice, so the pipeline is driven by a scripted synthetic source and fake
detectors — this covers the full IDLE->LISTENING->THINKING->SPEAKING cycle,
barge-in, and empty-transcript handling deterministically.
"""

from __future__ import annotations

import asyncio
import wave
from collections.abc import AsyncIterator

import numpy as np
import pytest

from assistant.core.events.bus import EventBus
from assistant.models.events import Event
from assistant.voice.audio import FRAME_SAMPLES
from assistant.voice.chunking import SentenceAccumulator
from assistant.voice.pipeline import VoicePipeline
from assistant.voice.state import VoiceState, VoiceStateMachine
from assistant.voice.stt.cartesia_ink import pcm_to_wav

# --- state machine ------------------------------------------------------------


@pytest.fixture
async def bus() -> AsyncIterator[EventBus]:
    bus = EventBus()
    yield bus
    await bus.stop()


async def test_state_machine_allows_valid_and_rejects_invalid(bus: EventBus) -> None:
    machine = VoiceStateMachine(bus)
    assert machine.state is VoiceState.IDLE
    assert await machine.transition(VoiceState.LISTENING)
    assert await machine.transition(VoiceState.THINKING)
    # THINKING -> LISTENING is not a legal edge.
    assert not await machine.transition(VoiceState.LISTENING)
    assert machine.state is VoiceState.THINKING
    assert await machine.transition(VoiceState.SPEAKING)
    assert await machine.transition(VoiceState.LISTENING)  # barge-in edge


async def test_state_changes_publish_events(bus: EventBus) -> None:
    seen: list[str] = []

    async def listen(event: Event) -> None:
        seen.append(f"{event.old_state}->{event.new_state}")  # type: ignore[attr-defined]

    bus.subscribe("voice.state.changed", listen)
    machine = VoiceStateMachine(bus)
    await machine.transition(VoiceState.LISTENING)
    await machine.transition(VoiceState.THINKING)
    for _ in range(20):
        await asyncio.sleep(0)
    assert seen == ["idle->listening", "listening->thinking"]


# --- sentence chunking --------------------------------------------------------


def test_accumulator_emits_complete_sentences() -> None:
    acc = SentenceAccumulator()
    assert acc.feed("Hello there") == []
    assert acc.feed(". How are ") == ["Hello there."]
    assert acc.feed("you today? I am") == ["How are you today?"]
    assert acc.flush() == "I am"


def test_accumulator_handles_multiple_in_one_delta() -> None:
    acc = SentenceAccumulator()
    out = acc.feed("One sentence here. Two sentence here! Three? ")
    assert out == ["One sentence here.", "Two sentence here!", "Three?"]
    assert acc.flush() is None


def test_accumulator_flush_returns_remainder() -> None:
    acc = SentenceAccumulator()
    acc.feed("No terminator yet")
    assert acc.flush() == "No terminator yet"


# --- WAV encoding -------------------------------------------------------------


def test_pcm_to_wav_is_valid_16k_mono() -> None:
    pcm = (np.zeros(16_000, dtype=np.int16)).tobytes()
    wav_bytes = pcm_to_wav(pcm)
    with wave.open(__import__("io").BytesIO(wav_bytes), "rb") as wav:
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        assert wav.getframerate() == 16_000
        assert wav.getnframes() == 16_000


# --- pipeline flow with synthetic audio ---------------------------------------


def _frame(marker: int) -> np.ndarray:
    """A frame whose first sample encodes what the fake detectors should see."""
    frame = np.zeros(FRAME_SAMPLES, dtype=np.int16)
    frame[0] = marker
    return frame


WAKE, SPEECH, SILENCE = 1, 2, 3


class ScriptedSource:
    def __init__(self, markers: list[int]) -> None:
        self._markers = markers
        self._done = asyncio.Event()

    async def frames(self) -> AsyncIterator[np.ndarray]:
        for marker in self._markers:
            yield _frame(marker)
            await asyncio.sleep(0)  # let handler tasks run between frames
        self._done.set()
        # Keep the source alive so the capture loop doesn't end mid-handling.
        await self._done_forever()

    async def _done_forever(self) -> None:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            raise

    async def stop(self) -> None:
        pass


class FakeWake:
    def process(self, frame: np.ndarray) -> bool:
        return int(frame[0]) == WAKE

    def reset(self) -> None:
        pass


class FakeVAD:
    def is_speech(self, frame: np.ndarray) -> bool:
        return int(frame[0]) == SPEECH

    def reset(self) -> None:
        pass


class RecordingSink:
    def __init__(self) -> None:
        self.played: list[bytes] = []
        self.flushed = 0
        self._interrupt = False

    def begin_utterance(self) -> None:
        self._interrupt = False

    async def play(self, pcm: bytes) -> None:
        if not self._interrupt:
            self.played.append(pcm)

    async def flush(self) -> None:
        self.flushed += 1
        self._interrupt = True

    async def stop(self) -> None:
        pass


class FakeSTT:
    def __init__(self, text: str) -> None:
        self._text = text
        self.calls = 0

    async def transcribe(self, pcm: bytes) -> str:
        self.calls += 1
        return self._text

    async def close(self) -> None:
        pass


class FakeTTS:
    def __init__(self) -> None:
        self.spoken: list[str] = []

    async def synthesize(self, text: str) -> AsyncIterator[bytes]:
        self.spoken.append(text)
        yield b"\x00\x00" * 100

    async def close(self) -> None:
        pass


class FakeOrchestrator:
    def __init__(self, reply: str) -> None:
        self._reply = reply
        self.turns: list[str] = []

    async def stream_turn(self, text: str) -> AsyncIterator[str]:
        self.turns.append(text)
        for word in self._reply.split(" "):
            yield word + " "


def _voice_settings():
    from pathlib import Path

    from assistant.config.loader import load_settings

    settings = load_settings(config_dir=Path(__file__).resolve().parents[2] / "config")
    settings.voice.stt.endpoint_silence_ms = 160  # 2 silent 80ms frames
    return settings.voice


async def _drain(pipeline: VoicePipeline, source: ScriptedSource) -> None:
    await pipeline.start()
    await asyncio.wait_for(source._done.wait(), timeout=2)
    for _ in range(50):  # let spawned utterance tasks finish
        await asyncio.sleep(0)


async def test_full_cycle_wake_to_speak(bus: EventBus) -> None:
    # wake, speech, then trailing silence -> endpoint -> transcribe -> speak
    source = ScriptedSource([WAKE, SPEECH, SPEECH, SILENCE, SILENCE])
    sink = RecordingSink()
    stt = FakeSTT("turn on the lights")
    tts = FakeTTS()
    orchestrator = FakeOrchestrator("Done. Lights are on.")
    transcripts: list[str] = []

    async def listen(event: Event) -> None:
        transcripts.append(event.text)  # type: ignore[attr-defined]

    bus.subscribe("voice.transcript.final", listen)
    pipeline = VoicePipeline(
        _voice_settings(),
        bus,
        orchestrator,  # type: ignore[arg-type]
        source=source,
        sink=sink,
        wake=FakeWake(),
        vad=FakeVAD(),
        stt=stt,
        tts=tts,
    )
    await _drain(pipeline, source)

    assert stt.calls == 1
    assert orchestrator.turns == ["turn on the lights"]
    assert tts.spoken == ["Done.", "Lights are on."]  # sentence-chunked
    assert sink.played  # audio reached the speaker
    for _ in range(20):
        await asyncio.sleep(0)
    assert transcripts == ["turn on the lights"]
    await pipeline.stop()


async def test_empty_transcript_returns_to_idle(bus: EventBus) -> None:
    source = ScriptedSource([WAKE, SPEECH, SILENCE, SILENCE])
    tts = FakeTTS()
    orchestrator = FakeOrchestrator("should not speak")
    pipeline = VoicePipeline(
        _voice_settings(),
        bus,
        orchestrator,  # type: ignore[arg-type]
        source=source,
        sink=RecordingSink(),
        wake=FakeWake(),
        vad=FakeVAD(),
        stt=FakeSTT(""),
        tts=tts,
    )
    await _drain(pipeline, source)
    assert orchestrator.turns == []  # nothing sent to the brain
    assert tts.spoken == []
    await pipeline.stop()


async def test_no_wake_no_action(bus: EventBus) -> None:
    source = ScriptedSource([SPEECH, SPEECH, SILENCE])  # speech but never woke
    stt = FakeSTT("ignored")
    pipeline = VoicePipeline(
        _voice_settings(),
        bus,
        FakeOrchestrator("x"),  # type: ignore[arg-type]
        source=source,
        sink=RecordingSink(),
        wake=FakeWake(),
        vad=FakeVAD(),
        stt=stt,
        tts=FakeTTS(),
    )
    await _drain(pipeline, source)
    assert stt.calls == 0
    await pipeline.stop()
