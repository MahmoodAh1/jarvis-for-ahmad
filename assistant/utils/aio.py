"""Asyncio helpers shared across the codebase."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any

from loguru import logger


def spawn(coro: Coroutine[Any, Any, Any], *, name: str) -> asyncio.Task[Any]:
    """``create_task`` with guaranteed logging of unhandled exceptions.

    A bare ``create_task`` whose reference is dropped can swallow its
    exception until garbage collection; this makes every background task's
    failure visible immediately.
    """
    task = asyncio.create_task(coro, name=name)
    task.add_done_callback(_log_failure)
    return task


def _log_failure(task: asyncio.Task[Any]) -> None:
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        logger.opt(exception=exc).error("Background task {!r} crashed", task.get_name())
