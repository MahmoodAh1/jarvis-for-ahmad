"""Shared helpers for automation tools.

Automation touches synchronous, blocking Windows APIs, so handlers run their
work in a thread. Optional third-party libraries are imported lazily inside
handlers: a missing dependency degrades one tool to a readable error instead
of breaking the whole tool set at import time.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from assistant.models.tools import PermissionTier

# Re-exported so tool modules import tiers from one place.
SAFE = PermissionTier.SAFE
LOW = PermissionTier.LOW
MEDIUM = PermissionTier.MEDIUM
HIGH = PermissionTier.HIGH


async def run_blocking[**P, R](
    func: Callable[P, R], *args: P.args, **kwargs: P.kwargs
) -> R:
    return await asyncio.to_thread(func, *args, **kwargs)


def truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [truncated, {len(text) - limit} more characters]"


class DependencyMissingError(RuntimeError):
    """A tool's optional backend library is not installed."""


def require(module_name: str):
    """Import an optional dependency or raise a readable DependencyMissingError."""
    import importlib

    try:
        return importlib.import_module(module_name)
    except ImportError as exc:  # pragma: no cover - environment-specific
        raise DependencyMissingError(
            f"this action needs the {module_name!r} package, which is not installed"
        ) from exc
