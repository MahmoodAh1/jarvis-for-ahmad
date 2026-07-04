"""Split a streamed token flow into speakable sentences.

Feeding whole sentences to TTS (rather than words or the entire reply) is the
latency sweet spot: the first sentence starts speaking while the model is still
generating the rest.
"""

from __future__ import annotations

import re

_BOUNDARY = re.compile(r"[.!?]+[\"')\]]?\s")
# A boundary this close to the sentence start is treated as an abbreviation
# (e.g. "Dr. ", "e.g. ") and merged into the following sentence rather than
# split on. Kept small so genuine short sentences ("Done.", "Three?") still speak.
_MIN_CHARS = 4


class SentenceAccumulator:
    """Feed text deltas; drain completed sentences as they form."""

    def __init__(self) -> None:
        self._buffer = ""

    def feed(self, delta: str) -> list[str]:
        self._buffer += delta
        sentences: list[str] = []
        search_start = 0
        while True:
            match = _BOUNDARY.search(self._buffer, search_start)
            if match is None:
                break
            end = match.end()
            candidate = self._buffer[:end].strip()
            if len(candidate) < _MIN_CHARS:
                # Likely an abbreviation — skip this boundary, keep looking so
                # the fragment merges into the next real sentence.
                search_start = end
                continue
            sentences.append(candidate)
            self._buffer = self._buffer[end:]
            search_start = 0
        return sentences

    def flush(self) -> str | None:
        """Return any trailing text after the stream ends."""
        remainder = self._buffer.strip()
        self._buffer = ""
        return remainder or None
