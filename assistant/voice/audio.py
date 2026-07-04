"""Microphone capture and speaker playback via sounddevice.

Audio is 16 kHz mono int16 throughout (what the wake word, VAD, and Cartesia
all expect). The sounddevice callbacks run on a PortAudio thread, so frames
cross into asyncio through a thread-safe queue. Both the source and the sink
are Protocols so the pipeline can be driven by synthetic audio in tests.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from loguru import logger

if TYPE_CHECKING:
    import numpy as np

SAMPLE_RATE = 16_000
FRAME_SAMPLES = 1280  # 80 ms at 16 kHz — openWakeWord's recommended chunk


@runtime_checkable
class AudioSource(Protocol):
    def frames(self) -> AsyncIterator[np.ndarray]:
        """Yield mono int16 frames of FRAME_SAMPLES until stopped."""
        ...

    async def stop(self) -> None: ...


@runtime_checkable
class AudioSink(Protocol):
    async def play(self, pcm: bytes) -> None:
        """Queue 16 kHz mono int16 PCM for playback."""
        ...

    async def flush(self) -> None:
        """Drop anything still playing/queued (barge-in)."""
        ...

    async def stop(self) -> None: ...


class MicrophoneSource:
    """Live microphone input. Raises at start() if no input device exists."""

    def __init__(
        self, sample_rate: int = SAMPLE_RATE, frame_samples: int = FRAME_SAMPLES
    ):
        # Constructed at composition time — before the event loop is running —
        # so the queue and loop are bound lazily in frames().
        self._sample_rate = sample_rate
        self._frame_samples = frame_samples
        self._queue: asyncio.Queue[np.ndarray | None] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stream: Any = None

    def _callback(
        self, indata: np.ndarray, _frames: int, _time: Any, status: Any
    ) -> None:
        if status:
            logger.debug("Audio input status: {}", status)
        # Copy: PortAudio reuses the buffer after the callback returns.
        frame = indata[:, 0].copy()
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._enqueue, frame)

    def _enqueue(self, frame: np.ndarray) -> None:
        if self._queue is None:
            return
        try:
            self._queue.put_nowait(frame)
        except asyncio.QueueFull:
            logger.debug("Mic queue full — dropping a frame")

    async def frames(self) -> AsyncIterator[np.ndarray]:
        import sounddevice as sd

        self._loop = asyncio.get_running_loop()
        self._queue = asyncio.Queue(maxsize=64)
        self._stream = sd.InputStream(
            samplerate=self._sample_rate,
            channels=1,
            dtype="int16",
            blocksize=self._frame_samples,
            callback=self._callback,
        )
        self._stream.start()
        logger.info("Microphone capture started ({} Hz)", self._sample_rate)
        try:
            while True:
                frame = await self._queue.get()
                if frame is None:
                    return
                yield frame
        finally:
            if self._stream is not None:
                self._stream.stop()
                self._stream.close()
                self._stream = None

    async def stop(self) -> None:
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._enqueue_sentinel)

    def _enqueue_sentinel(self) -> None:
        with contextlib.suppress(asyncio.QueueFull):
            self._queue.put_nowait(None)


class SpeakerSink:
    """Streaming playback with immediate flush for barge-in."""

    def __init__(self, sample_rate: int = SAMPLE_RATE):
        self._sample_rate = sample_rate
        self._stream: Any = None
        self._interrupt = asyncio.Event()

    async def _ensure_stream(self) -> None:
        if self._stream is None:
            import sounddevice as sd

            self._stream = sd.RawOutputStream(
                samplerate=self._sample_rate, channels=1, dtype="int16"
            )
            self._stream.start()

    async def play(self, pcm: bytes) -> None:
        if self._interrupt.is_set():
            return
        await self._ensure_stream()
        # Write in small blocks so an interrupt takes effect within ~20 ms.
        block = self._sample_rate // 25 * 2  # 40 ms of int16 mono
        for start in range(0, len(pcm), block):
            if self._interrupt.is_set():
                return
            await asyncio.to_thread(self._stream.write, pcm[start : start + block])

    async def flush(self) -> None:
        self._interrupt.set()
        if self._stream is not None:
            await asyncio.to_thread(self._stream.abort)
            self._stream.start()

    def begin_utterance(self) -> None:
        self._interrupt.clear()

    async def stop(self) -> None:
        if self._stream is not None:
            await asyncio.to_thread(self._stream.stop)
            self._stream.close()
            self._stream = None
