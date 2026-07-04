"""Voice-activity detection via Silero VAD (local ONNX).

Silero requires exactly 512-sample windows at 16 kHz, but the pipeline feeds
80 ms (1280-sample) frames; this wrapper buffers and processes the 512-sample
sub-windows, reporting the frame as speech if any sub-window is speech.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from assistant.voice.audio import SAMPLE_RATE

_WINDOW = 512  # Silero's required chunk size at 16 kHz


@runtime_checkable
class VoiceActivityDetector(Protocol):
    def is_speech(self, frame: Any) -> bool:
        """Return True if the int16 frame contains speech."""
        ...

    def reset(self) -> None: ...


class SileroVAD:
    def __init__(self, threshold: float = 0.5) -> None:
        import numpy as np
        from silero_vad import load_silero_vad

        self._np = np
        self._threshold = threshold
        self._model = load_silero_vad(onnx=True)
        self._tail = np.zeros(0, dtype=np.float32)

    def is_speech(self, frame: Any) -> bool:
        import torch

        samples = self._tail
        incoming = frame.astype(self._np.float32) / 32768.0
        samples = self._np.concatenate([samples, incoming])

        speech = False
        offset = 0
        while offset + _WINDOW <= len(samples):
            window = samples[offset : offset + _WINDOW]
            prob = self._model(torch.from_numpy(window), SAMPLE_RATE).item()
            if prob >= self._threshold:
                speech = True
            offset += _WINDOW
        self._tail = samples[offset:]
        return speech

    def reset(self) -> None:
        self._tail = self._np.zeros(0, dtype=self._np.float32)
        self._model.reset_states()
