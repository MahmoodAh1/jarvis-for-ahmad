"""Kernel lifecycle: ordered start/stop, rollback, timeouts, shutdown events."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from assistant.config.loader import load_settings
from assistant.config.settings import AppSettings
from assistant.core.errors import KernelError
from assistant.core.events.system import ShutdownEvent
from assistant.core.events.topics import SYSTEM_READY
from assistant.core.kernel import Kernel
from assistant.models.events import Event

REPO_CONFIG = Path(__file__).resolve().parents[2] / "config"


class FakeComponent:
    def __init__(
        self,
        name: str,
        log: list[str],
        *,
        fail_start: bool = False,
        hang_stop: bool = False,
    ) -> None:
        self.name = name
        self._log = log
        self._fail_start = fail_start
        self._hang_stop = hang_stop

    async def start(self) -> None:
        if self._fail_start:
            raise RuntimeError("boom")
        self._log.append(f"start:{self.name}")

    async def stop(self) -> None:
        if self._hang_stop:
            await asyncio.sleep(60)
        self._log.append(f"stop:{self.name}")


@pytest.fixture
def settings() -> AppSettings:
    return load_settings(config_dir=REPO_CONFIG)


async def test_components_start_in_order_stop_in_reverse(settings: AppSettings) -> None:
    log: list[str] = []
    kernel = Kernel(settings)
    kernel.add_component(FakeComponent("a", log))
    kernel.add_component(FakeComponent("b", log))
    await kernel.start()
    assert log == ["start:a", "start:b"]
    await kernel.shutdown("test")
    assert log == ["start:a", "start:b", "stop:b", "stop:a"]


async def test_ready_event_published_after_start(settings: AppSettings) -> None:
    kernel = Kernel(settings)
    received: list[str] = []

    async def listener(event: Event) -> None:
        received.append(event.topic)

    kernel.bus.subscribe(SYSTEM_READY, listener)
    await kernel.start()
    for _ in range(20):
        await asyncio.sleep(0)
    assert received == [SYSTEM_READY]
    await kernel.shutdown("test")


async def test_failed_component_start_rolls_back(settings: AppSettings) -> None:
    log: list[str] = []
    kernel = Kernel(settings)
    kernel.add_component(FakeComponent("a", log))
    kernel.add_component(FakeComponent("b", log, fail_start=True))
    kernel.add_component(FakeComponent("c", log))
    with pytest.raises(KernelError, match="'b'"):
        await kernel.start()
    assert log == ["start:a", "stop:a"]  # c never started; a rolled back


async def test_hanging_stop_times_out_and_continues(settings: AppSettings) -> None:
    log: list[str] = []
    kernel = Kernel(settings, stop_grace_s=0.05)
    kernel.add_component(FakeComponent("a", log))
    kernel.add_component(FakeComponent("hang", log, hang_stop=True))
    await kernel.start()
    await asyncio.wait_for(kernel.shutdown("test"), timeout=2.0)
    assert "stop:a" in log  # later components still stopped
    assert "stop:hang" not in log


async def test_shutdown_event_exits_run(settings: AppSettings) -> None:
    kernel = Kernel(settings)
    run_task = asyncio.ensure_future(kernel.run())
    for _ in range(20):
        await asyncio.sleep(0)
    await kernel.bus.publish(ShutdownEvent(source="tests", reason="test shutdown"))
    await asyncio.wait_for(run_task, timeout=2.0)


async def test_component_stop_grace_override(settings: AppSettings) -> None:
    class SlowStop:
        name = "slow"
        stop_grace_s = 0.05  # component declares its own (short) grace

        async def start(self) -> None:
            pass

        async def stop(self) -> None:
            await asyncio.sleep(60)

    kernel = Kernel(settings, stop_grace_s=30.0)  # would hang without the override
    kernel.add_component(SlowStop())
    await kernel.start()
    await asyncio.wait_for(kernel.shutdown("test"), timeout=2.0)


async def test_shutdown_is_idempotent(settings: AppSettings) -> None:
    kernel = Kernel(settings)
    await kernel.start()
    await kernel.shutdown("first")
    await kernel.shutdown("second")  # must not raise


async def test_add_component_after_start_rejected(settings: AppSettings) -> None:
    log: list[str] = []
    kernel = Kernel(settings)
    kernel.add_component(FakeComponent("a", log))
    await kernel.start()
    with pytest.raises(KernelError):
        kernel.add_component(FakeComponent("late", log))
    await kernel.shutdown("test")


async def test_container_provides_settings_and_bus(settings: AppSettings) -> None:
    from assistant.core.events.bus import EventBus

    kernel = Kernel(settings)
    assert kernel.container.resolve(AppSettings) is settings
    assert kernel.container.resolve(EventBus) is kernel.bus
