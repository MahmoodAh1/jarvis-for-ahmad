"""On-screen text extraction via RapidOCR (PaddleOCR models on ONNX Runtime).

The engine loads lazily (first call downloads ~40MB of ONNX models) and is
reused. Input is PNG bytes; output is readable text with per-line results.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from assistant.automation.common import run_blocking

_engine: Any = None


@dataclass(frozen=True)
class OCRLine:
    text: str
    confidence: float


def _get_engine() -> Any:
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR

        _engine = RapidOCR()
    return _engine


def format_lines(lines: list[OCRLine]) -> str:
    if not lines:
        return "No text detected on screen."
    return "\n".join(line.text for line in lines)


def _ocr_sync(png: bytes) -> list[OCRLine]:
    import cv2
    import numpy as np

    array = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    if array is None:
        return []
    result, _elapsed = _get_engine()(array)
    if not result:
        return []
    # RapidOCR returns [box, text, score] per detected line.
    return [OCRLine(text=str(item[1]), confidence=float(item[2])) for item in result]


async def extract_text(png: bytes) -> list[OCRLine]:
    return await run_blocking(_ocr_sync, png)
