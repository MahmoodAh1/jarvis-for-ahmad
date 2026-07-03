"""Cross-layer contracts.

Upper layers depend on these Protocols rather than concrete implementations,
which keeps modules swappable and unit-testable. Protocols for subsystems
(memory, tools, ...) are added here as those subsystems land.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class Component(Protocol):
    """Anything the kernel starts and stops in registration order."""

    @property
    def name(self) -> str: ...

    async def start(self) -> None: ...

    async def stop(self) -> None: ...
