"""Vision: image messages, adapter image translation, PDF, formatters."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from pydantic import ValidationError

from assistant.llm.adapters.anthropic_adapter import to_anthropic_messages
from assistant.llm.adapters.gemini_adapter import to_gemini_contents
from assistant.llm.adapters.openai_compat import to_openai_messages
from assistant.models.messages import ChatMessage, ImagePart, Role
from assistant.vision.ocr import OCRLine, format_lines
from assistant.vision.pdf import read_pdf
from assistant.vision.ui_inspector import UIElement, format_elements

_PNG_B64 = base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode("ascii")


def _image_message() -> ChatMessage:
    return ChatMessage(
        role=Role.USER,
        content="What is this?",
        images=[ImagePart(data=_PNG_B64, mime_type="image/png")],
    )


# --- message model ------------------------------------------------------------


def test_images_only_on_user_messages() -> None:
    with pytest.raises(ValidationError, match="images may only"):
        ChatMessage(role=Role.ASSISTANT, content="x", images=[ImagePart(data=_PNG_B64)])


def test_image_only_message_is_valid() -> None:
    msg = ChatMessage(role=Role.USER, images=[ImagePart(data=_PNG_B64)])
    assert msg.content is None
    assert len(msg.images) == 1


# --- adapter translation ------------------------------------------------------


def test_openai_image_translation() -> None:
    [out] = to_openai_messages([_image_message()])
    assert out["role"] == "user"
    assert isinstance(out["content"], list)
    types = [part["type"] for part in out["content"]]
    assert types == ["text", "image_url"]
    assert out["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_anthropic_image_translation() -> None:
    [out] = to_anthropic_messages([_image_message()])
    assert out["role"] == "user"
    block = out["content"][1]
    assert block["type"] == "image"
    assert block["source"]["type"] == "base64"
    assert block["source"]["media_type"] == "image/png"
    assert block["source"]["data"] == _PNG_B64


def test_gemini_image_translation() -> None:
    contents = to_gemini_contents([_image_message()])
    assert len(contents) == 1
    parts = contents[0].parts
    assert parts[0].text == "What is this?"
    assert parts[1].inline_data is not None
    assert parts[1].inline_data.mime_type == "image/png"


# --- formatters ---------------------------------------------------------------


def test_format_ocr_lines() -> None:
    assert format_lines([]) == "No text detected on screen."
    text = format_lines([OCRLine("Hello", 0.99), OCRLine("World", 0.95)])
    assert text == "Hello\nWorld"


def test_format_ui_elements() -> None:
    assert "No interactive" in format_elements("Empty", [])
    out = format_elements("Notepad", [UIElement("ButtonControl", "Save", (100, 200))])
    assert "Button: 'Save' at (100, 200)" in out


# --- PDF reading (real PyMuPDF) ----------------------------------------------


async def test_read_pdf_extracts_text(tmp_path: Path) -> None:
    import fitz

    pdf_path = tmp_path / "sample.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Jarvis vision milestone test page.")
    doc.save(pdf_path)
    doc.close()

    result = await read_pdf(str(pdf_path))
    assert "Jarvis vision milestone test page." in result
    assert "page 1" in result


async def test_read_pdf_missing_file() -> None:
    assert "No such file" in await read_pdf("/nonexistent/file.pdf")
