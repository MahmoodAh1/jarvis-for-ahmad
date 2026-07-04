"""Loguru-based logging: colorized console, rotating files, secret scrubbing.

Call ``setup_logging`` once at boot. Standard-library ``logging`` records
(from third-party packages) are routed into Loguru so everything shares one
format and one scrubber. Anything resembling an API key or credential is
masked before it reaches any sink.
"""

from __future__ import annotations

import logging
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from loguru import logger

if TYPE_CHECKING:
    from assistant.config.settings import LoggingSettings

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(sk-[A-Za-z0-9_\-]{8,})\b"),  # OpenAI/Anthropic-style keys
    re.compile(r"\b(gsk_[A-Za-z0-9]{8,})\b"),  # Groq keys
    re.compile(r"\b(AIza[A-Za-z0-9_\-]{10,})\b"),  # Google keys
    re.compile(
        r"(?i)\b((?:api[_-]?key|token|secret|password|authorization)\s*[=:]\s*)([^\s'\"]+)"
    ),
)

_CONSOLE_FORMAT = (
    "<green>{time:HH:mm:ss.SSS}</green> | <level>{level: <8}</level> | "
    "<cyan>{name}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>"
)
_FILE_FORMAT = "{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{function}:{line} - {message}"


def scrub_secrets(text: str) -> str:
    """Mask anything that looks like an API key or credential."""
    for pattern in _SECRET_PATTERNS:
        if pattern.groups == 2:
            text = pattern.sub(r"\1[REDACTED]", text)
        else:
            text = pattern.sub("[REDACTED]", text)
    return text


def _scrub_record(record: dict[str, Any]) -> None:
    record["message"] = scrub_secrets(record["message"])


class InterceptHandler(logging.Handler):
    """Route stdlib logging records into Loguru."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            level: str | int = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno
        frame, depth = logging.currentframe(), 2
        while frame and frame.f_code.co_filename == logging.__file__:
            frame = frame.f_back  # type: ignore[assignment]
            depth += 1
        logger.opt(depth=depth, exception=record.exc_info).log(
            level, record.getMessage()
        )


def setup_logging(
    settings: LoggingSettings,
    logs_dir: Path,
    *,
    debug: bool = False,
    console_level: str | None = None,
) -> None:
    """Configure all sinks. Idempotent: removes existing sinks first.

    ``console_level`` overrides the configured level for the console sink only
    (the file sink always captures DEBUG) — used to keep the terminal quiet
    while it doubles as the chat surface.
    """
    logger.remove()
    logger.configure(patcher=_scrub_record)

    level = "DEBUG" if debug else (console_level or settings.level)
    if settings.console:
        logger.add(
            sys.stderr,
            level=level,
            format=_CONSOLE_FORMAT,
            colorize=True,
            backtrace=True,
            diagnose=debug,  # variable values in tracebacks only in debug mode
        )
    if settings.file:
        logs_dir.mkdir(parents=True, exist_ok=True)
        logger.add(
            logs_dir / "jarvis.log",
            level="DEBUG",
            format=_FILE_FORMAT,
            rotation=settings.rotation,
            retention=settings.retention,
            compression="zip",
            enqueue=True,  # non-blocking writes from any thread
            backtrace=True,
            diagnose=False,
        )

    logging.basicConfig(handlers=[InterceptHandler()], level=0, force=True)
    for noisy in ("urllib3", "httpx", "httpcore", "chromadb", "onnxruntime", "alembic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
