"""Global crash reporting.

Uncaught exceptions — main thread, worker threads, and (once the kernel owns
an event loop) asyncio tasks — are logged as CRITICAL and written to a
timestamped report under ``logs/crashes/`` so field failures are diagnosable
after the fact.
"""

from __future__ import annotations

import platform
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path
from types import TracebackType
from typing import Any

from loguru import logger

from assistant import __version__

_crash_dir: Path | None = None


def install_crash_handler(logs_dir: Path) -> None:
    """Hook process-wide exception handlers. Call once at boot, after logging."""
    global _crash_dir
    _crash_dir = logs_dir / "crashes"
    _crash_dir.mkdir(parents=True, exist_ok=True)
    sys.excepthook = _handle_exception
    threading.excepthook = _handle_thread_exception


def asyncio_exception_handler(loop: Any, context: dict[str, Any]) -> None:
    """For ``loop.set_exception_handler`` — installed by the kernel milestone."""
    exc = context.get("exception")
    if isinstance(exc, BaseException):
        report = _write_report(
            type(exc), exc, exc.__traceback__, context="asyncio task"
        )
        logger.opt(exception=exc).critical(
            "Unhandled asyncio exception — report: {}", report
        )
    else:
        logger.critical("Unhandled asyncio error: {}", context.get("message", context))


def _handle_exception(
    exc_type: type[BaseException],
    exc: BaseException,
    tb: TracebackType | None,
) -> None:
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, tb)
        return
    report = _write_report(exc_type, exc, tb, context="main thread")
    logger.opt(exception=(exc_type, exc, tb)).critical(
        "Uncaught exception — crash report: {}", report
    )


def _handle_thread_exception(args: threading.ExceptHookArgs) -> None:
    if args.exc_type is SystemExit:
        return
    thread_name = args.thread.name if args.thread else "?"
    report = _write_report(
        args.exc_type,
        args.exc_value,
        args.exc_traceback,
        context=f"thread {thread_name!r}",
    )
    logger.opt(exception=(args.exc_type, args.exc_value, args.exc_traceback)).critical(
        "Uncaught thread exception — crash report: {}", report
    )


def _write_report(
    exc_type: type[BaseException],
    exc: BaseException | None,
    tb: TracebackType | None,
    *,
    context: str,
) -> Path | None:
    if _crash_dir is None:
        return None
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    path = _crash_dir / f"crash-{stamp}.txt"
    body = "\n".join(
        [
            f"Jarvis {__version__} crash report",
            f"When:    {datetime.now().isoformat()}",
            f"Where:   {context}",
            f"Python:  {sys.version}",
            f"OS:      {platform.platform()}",
            "",
            "".join(traceback.format_exception(exc_type, exc, tb)),
        ]
    )
    try:
        path.write_text(body, encoding="utf-8")
    except OSError as write_exc:
        logger.error("Could not write crash report: {}", write_exc)
        return None
    return path
