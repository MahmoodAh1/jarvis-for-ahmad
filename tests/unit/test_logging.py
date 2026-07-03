"""Secret scrubbing: pure function and end-to-end through a live sink."""

from __future__ import annotations

from pathlib import Path

from loguru import logger

from assistant.config.settings import LoggingSettings
from assistant.utils.logging import scrub_secrets, setup_logging


def test_scrub_masks_key_material() -> None:
    assert "sk-" not in scrub_secrets("failed with key sk-abcdef1234567890")
    assert "gsk_" not in scrub_secrets("Bearer gsk_AbCd1234EfGh5678")
    assert "AIza" not in scrub_secrets("using AIzaSyExample12345678")


def test_scrub_masks_assignments_but_keeps_names() -> None:
    scrubbed = scrub_secrets("api_key=super-secret-value")
    assert "super-secret-value" not in scrubbed
    assert "api_key=" in scrubbed


def test_scrub_leaves_normal_text_alone() -> None:
    text = "moved 3 files to D:/projs/jarvis/data"
    assert scrub_secrets(text) == text


def test_logging_pipeline_scrubs_messages(tmp_path: Path) -> None:
    captured: list[str] = []
    setup_logging(LoggingSettings(console=False, file=False), tmp_path)
    handle = logger.add(captured.append, format="{message}", level="INFO")
    try:
        logger.info("connecting with token=sk-abcdef1234567890")
    finally:
        logger.remove(handle)
    assert len(captured) == 1
    assert "sk-abcdef1234567890" not in captured[0]
    assert "[REDACTED]" in captured[0]
