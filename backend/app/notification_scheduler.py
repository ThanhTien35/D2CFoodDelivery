"""Bounded single-worker background notification scheduler with cooperative graceful shutdown."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Callable

from sqlalchemy.orm import Session, sessionmaker

from .config import NotificationProviderMode, NotificationSettings
from .models import utc_now
from .notification_adapter import NotificationAdapter
from .notification_service import NotificationProcessor

logger = logging.getLogger(__name__)


class NotificationScheduler:
    """Periodic worker draining durable NotificationOutbox rows safely."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        settings_provider: Callable[[], NotificationSettings],
        adapter_factory: Callable[[NotificationSettings], NotificationAdapter] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._settings_provider = settings_provider
        self._adapter_factory = adapter_factory
        self._clock = clock or utc_now
        self._task: asyncio.Task[None] | None = None
        self._stop_event: asyncio.Event | None = None
        self._worker_active = False
        self._last_error: str | None = None

    @property
    def worker_active(self) -> bool:
        return self._worker_active

    @property
    def last_error(self) -> str | None:
        return self._last_error

    def run_once(self) -> dict[str, int]:
        settings = self._settings_provider()
        if not settings.polling_enabled or settings.mode == NotificationProviderMode.DISABLED:
            return {"selected": 0, "claimed": 0, "sent": 0, "simulated": 0, "retried": 0, "failed": 0}
        if settings.mode == NotificationProviderMode.FIREBASE:
            settings.validate_firebase_configuration()
        processor = NotificationProcessor(
            self._session_factory,
            self._settings_provider,
            adapter_factory=self._adapter_factory,
            clock=self._clock,
        )
        return processor.process_batch()

    def _run_once_tracked(self) -> dict[str, int]:
        self._worker_active = True
        try:
            return self.run_once()
        except Exception as exc:
            self._last_error = type(exc).__name__
            logger.warning("Notification scheduler cycle failed (%s)", self._last_error)
            return {"selected": 0, "claimed": 0, "sent": 0, "simulated": 0, "retried": 0, "failed": 0}
        finally:
            self._worker_active = False

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event = asyncio.Event()
        self._last_error = None
        self._task = asyncio.create_task(self._loop(), name="d2c_notification_scheduler")

    async def stop(self, timeout: float | None = None) -> bool:
        if self._stop_event is not None:
            self._stop_event.set()
        task = self._task
        if task is None:
            return True
        if timeout is None:
            await task
            self._task = None
            return True
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
        except asyncio.TimeoutError:
            logger.warning(
                "Notification scheduler stop timed out after %.2fs; worker_active=%s",
                timeout,
                self._worker_active,
            )
            return False
        self._task = None
        return True

    async def _loop(self) -> None:
        assert self._stop_event is not None
        while not self._stop_event.is_set():
            await asyncio.to_thread(self._run_once_tracked)
            if self._stop_event.is_set():
                break
            interval = max(1.0, self._settings_provider().polling_interval_seconds)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=interval)
            except asyncio.TimeoutError:
                continue
