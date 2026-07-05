"""Vision-LLM screen/image understanding via the configured 'vision' role."""

from __future__ import annotations

import base64

from assistant.config.settings import VisionSettings
from assistant.llm.base import LLMRequest
from assistant.llm.router import ModelRouter
from assistant.models.messages import ChatMessage, ImagePart, Role
from assistant.vision.capture import downscale_png

_SYSTEM = (
    "You are a vision assistant. Describe or answer questions about the provided "
    "image concisely and factually. If asked to find something, say where it is."
)


class ScreenAnalyzer:
    def __init__(self, router: ModelRouter, settings: VisionSettings) -> None:
        self._router = router
        self._settings = settings

    async def analyze(self, png: bytes, question: str) -> str:
        scaled = await downscale_png(png, self._settings.max_llm_image_px)
        data = base64.b64encode(scaled).decode("ascii")
        request = LLMRequest(
            messages=[
                ChatMessage(role=Role.SYSTEM, content=_SYSTEM),
                ChatMessage(
                    role=Role.USER,
                    content=question,
                    images=[ImagePart(data=data, mime_type="image/png")],
                ),
            ],
            max_tokens=1024,
        )
        response = await self._router.complete("vision", request)
        return response.message.content or "(no description returned)"
