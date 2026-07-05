"""Thin async wrapper over APScheduler for one-shot jobs.

Reminders and timers are one-shot 'date' jobs firing a coroutine. Kept small
and injectable so the productivity service can be tested with a fake.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, runtime_checkable

from loguru import logger


@runtime_checkable
class Scheduler(Protocol):
    def start(self) -> None: ...
    def shutdown(self) -> None: ...
    def schedule_at(
        self, job_id: str, when: datetime, func: Callable[[], Awaitable[None]]
    ) -> None: ...
    def cancel(self, job_id: str) -> bool: ...
    def job_ids(self) -> list[str]: ...


class APScheduler:
    def __init__(self) -> None:
        from apscheduler.schedulers.asyncio import AsyncIOScheduler

        self._scheduler: Any = AsyncIOScheduler(timezone="UTC")

    def start(self) -> None:
        self._scheduler.start()

    def shutdown(self) -> None:
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)

    def schedule_at(
        self, job_id: str, when: datetime, func: Callable[[], Awaitable[None]]
    ) -> None:
        # A job in the past runs almost immediately (misfire_grace_time keeps
        # reminders that came due while the assistant was off from being lost).
        run_date = max(when.astimezone(UTC), datetime.now(UTC) + timedelta(seconds=1))
        self._scheduler.add_job(
            func,
            trigger="date",
            run_date=run_date,
            id=job_id,
            replace_existing=True,
            misfire_grace_time=3600,
        )
        logger.debug("Scheduled job {} for {}", job_id, run_date.isoformat())

    def cancel(self, job_id: str) -> bool:
        if self._scheduler.get_job(job_id) is None:
            return False
        self._scheduler.remove_job(job_id)
        return True

    def job_ids(self) -> list[str]:
        return [job.id for job in self._scheduler.get_jobs()]
