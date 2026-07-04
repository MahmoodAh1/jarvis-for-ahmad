"""Wake-word detection via openWakeWord (local ONNX, ~1% CPU).

openWakeWord ships pretrained models; "hey_jarvis" is one of them and maps to
the "jarvis" wake word. Words without a pretrained model (e.g. "computer",
"assistant") need a custom-trained ``.onnx`` placed in the models directory —
they are skipped with a warning if absent, and the detector still runs on
whatever loaded.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from loguru import logger

# Configured wake word -> openWakeWord pretrained model key.
_PRETRAINED = {"jarvis": "hey_jarvis"}


@runtime_checkable
class WakeWordDetector(Protocol):
    def process(self, frame: Any) -> bool:
        """Feed one int16 frame; return True on a wake-word detection."""
        ...

    def reset(self) -> None: ...


class OpenWakeWordDetector:
    def __init__(self, words: list[str], threshold: float) -> None:
        self._threshold = threshold
        self._model = self._load(words)

    def _load(self, words: list[str]) -> Any:
        from openwakeword import Model
        from openwakeword.utils import download_models

        wanted: list[str] = []
        for word in words:
            key = _PRETRAINED.get(word.lower())
            if key is None:
                logger.warning(
                    "No pretrained wake-word model for {!r}; skipping "
                    "(train a custom model to enable it)",
                    word,
                )
            else:
                wanted.append(key)
        if not wanted:
            wanted = ["hey_jarvis"]
            logger.warning(
                "No configured wake words matched; defaulting to 'hey_jarvis'"
            )
        download_models(wanted)
        logger.info("Wake-word models loaded: {}", ", ".join(wanted))
        return Model(wakeword_models=wanted, inference_framework="onnx")

    def process(self, frame: Any) -> bool:
        scores = self._model.predict(frame)
        return any(score >= self._threshold for score in scores.values())

    def reset(self) -> None:
        self._model.reset()
