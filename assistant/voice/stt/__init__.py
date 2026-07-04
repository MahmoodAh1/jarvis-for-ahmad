"""Speech-to-text backends."""

from assistant.voice.stt.base import SpeechToText
from assistant.voice.stt.cartesia_ink import CartesiaInkSTT

__all__ = ["CartesiaInkSTT", "SpeechToText"]
