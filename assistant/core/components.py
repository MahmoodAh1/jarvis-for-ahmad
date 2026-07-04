"""Small reusable Component implementations."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

AsyncCallback = Callable[[], Awaitable[None]]


class CallbackComponent:
    """Adapts start/stop callbacks into a kernel Component.

    Useful for resources that need lifecycle hooks but don't warrant a class
    (e.g. closing the LLM provider registry on shutdown).
    """

    def __init__(
        self,
        name: str,
        *,
        on_start: AsyncCallback | None = None,
        on_stop: AsyncCallback | None = None,
    ) -> None:
        self.name = name
        self._on_start = on_start
        self._on_stop = on_stop

    async def start(self) -> None:
        if self._on_start is not None:
            await self._on_start()

    async def stop(self) -> None:
        if self._on_stop is not None:
            await self._on_stop()
