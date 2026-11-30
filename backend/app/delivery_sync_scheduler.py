"""Bounded single-worker background synchronization scheduler for AhaMove Staging."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Callable

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from .config import ProviderMode, Settings
from .delivery_creation_service import AhaMoveServiceFactory
from .delivery_models import Shipment
from .delivery_sync_service import AhaMoveDeliverySyncService
from .models import utc_now

logger = logging.getLogger(__name__)
_TERMINAL_SHIPMENT_STATUSES = frozenset({"DELIVERED", "CANCELLED", "RETURNED"})


class DeliverySyncScheduler:
    """Bounded periodic worker draining pending webhook triggers and active AhaMove Staging shipments."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        settings_provider: Callable[[], Settings],
        service_factory: AhaMoveServiceFactory | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._settings_provider = settings_provider
        self._service_factory = service_factory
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
        if not settings.polling_enabled or settings.provider_mode != ProviderMode.AHAMOVE_STAGING:
            return {"selected": 0, "synced": 0, "failed": 0}
        try:
            settings.validate_ahamove_credentials()
        except Exception:
            return {"selected": 0, "synced": 0, "failed": 0}

        now = self._clock()
        with self._session_factory() as db:
            stmt = (
                select(Shipment.order_id)
                .where(
                    Shipment.provider == "AhaMove",
                    Shipment.provider_environment == ProviderMode.AHAMOVE_STAGING.value,
                    Shipment.provider_order_id.is_not(None),
                    or_(
                        Shipment.sync_pending.is_(True),
                        Shipment.status.notin_(_TERMINAL_SHIPMENT_STATUSES),
                    ),
                    or_(
                        Shipment.next_sync_at.is_(None),
                        Shipment.next_sync_at <= now,
                    ),
                )
                .order_by(Shipment.sync_pending.desc(), Shipment.next_sync_at.asc(), Shipment.id.asc())
                .limit(settings.polling_batch_size)
            )
            order_ids = list(db.scalars(stmt).all())

        if not order_ids:
            return {"selected": 0, "synced": 0, "failed": 0}

        sync_svc = AhaMoveDeliverySyncService(
            settings,
            service_factory=self._service_factory,
            clock=self._clock,
        )
        synced = 0
        failed = 0
        for oid in order_ids:
            with self._session_factory() as db:
                try:
                    sync_svc.sync_shipment(db, oid)
                    synced += 1
                except Exception:
                    db.rollback()
                    failed += 1
        return {"selected": len(order_ids), "synced": synced, "failed": failed}

    def _run_once_tracked(self) -> dict[str, int]:
        self._worker_active = True
        try:
            return self.run_once()
        except Exception as exc:
            self._last_error = type(exc).__name__
            logger.warning("Delivery sync scheduler cycle failed (%s)", self._last_error)
            return {"selected": 0, "synced": 0, "failed": 0}
        finally:
            self._worker_active = False

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event = asyncio.Event()
        self._last_error = None
        self._task = asyncio.create_task(self._loop(), name="ahamove_delivery_sync_scheduler")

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
                "Delivery sync scheduler stop timed out after %.2fs; worker_active=%s",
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
            interval = max(5.0, self._settings_provider().polling_interval_seconds)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=interval)
            except asyncio.TimeoutError:
                continue
