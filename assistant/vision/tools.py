"""Register vision tools (all SAFE — observation and read-only analysis)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from assistant.automation.common import SAFE, run_blocking
from assistant.config.settings import VisionSettings
from assistant.llm.router import ModelRouter
from assistant.models.tools import ToolSpec
from assistant.tools.registry import ToolRegistry
from assistant.vision import capture, ocr, pdf, ui_inspector
from assistant.vision.analyzer import ScreenAnalyzer


def register_vision_tools(
    registry: ToolRegistry,
    router: ModelRouter,
    settings: VisionSettings,
    screenshots_dir: Path,
) -> None:
    if not settings.enabled:
        return
    analyzer = ScreenAnalyzer(router, settings)

    def _save_screenshot(png: bytes) -> Path:
        screenshots_dir.mkdir(parents=True, exist_ok=True)
        path = screenshots_dir / f"screen-{datetime.now():%Y%m%d-%H%M%S}.png"
        path.write_bytes(png)
        return path

    async def screenshot() -> str:
        png = await capture.capture_screen()
        path = await run_blocking(_save_screenshot, png)
        return f"Saved a screenshot to {path} ({len(png)} bytes)."

    registry.register(
        ToolSpec(
            name="vision.screenshot",
            description="Capture the screen and save it to a PNG file.",
            tier=SAFE,
        ),
        screenshot,
    )

    async def analyze_screen(question: str = "What is on the screen?") -> str:
        png = await capture.capture_screen()
        return await analyzer.analyze(png, question)

    registry.register(
        ToolSpec(
            name="vision.analyze_screen",
            description=(
                "Capture the screen and answer a question about it using a vision model "
                "(describe content, read charts, find UI elements)."
            ),
            parameters_schema={
                "type": "object",
                "properties": {"question": {"type": "string"}},
            },
            tier=SAFE,
        ),
        analyze_screen,
    )

    async def read_screen_text() -> str:
        png = await capture.capture_screen()
        lines = await ocr.extract_text(png)
        return ocr.format_lines(lines)

    registry.register(
        ToolSpec(
            name="vision.read_screen_text",
            description="Read visible text on the screen with OCR (no LLM).",
            tier=SAFE,
        ),
        read_screen_text,
    )

    async def list_ui_elements(window_title: str = "") -> str:
        title, elements = await ui_inspector.inspect_window(window_title or None)
        return ui_inspector.format_elements(title, elements)

    registry.register(
        ToolSpec(
            name="vision.list_ui_elements",
            description=(
                "List interactive UI elements (buttons, fields, links) with their click "
                "coordinates for the foreground window or a window matched by title."
            ),
            parameters_schema={
                "type": "object",
                "properties": {"window_title": {"type": "string"}},
            },
            tier=SAFE,
        ),
        list_ui_elements,
    )

    async def read_pdf_tool(path: str) -> str:
        return await pdf.read_pdf(path)

    registry.register(
        ToolSpec(
            name="vision.read_pdf",
            description="Extract text from a PDF file.",
            parameters_schema={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            tier=SAFE,
        ),
        read_pdf_tool,
    )

    def _read_if_exists(file: Path) -> bytes | None:
        return file.read_bytes() if file.is_file() else None

    async def analyze_image(path: str, question: str = "Describe this image.") -> str:
        file = Path(path).expanduser()  # noqa: ASYNC240 - path expansion, not I/O
        png = await run_blocking(_read_if_exists, file)
        if png is None:
            return f"No such file: {file}"
        return await analyzer.analyze(png, question)

    registry.register(
        ToolSpec(
            name="vision.analyze_image",
            description="Answer a question about an image file using a vision model.",
            parameters_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "question": {"type": "string"},
                },
                "required": ["path"],
            },
            tier=SAFE,
        ),
        analyze_image,
    )
