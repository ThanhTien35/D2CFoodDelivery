"""Tests for P07-B bounded background scheduler, backoff, coalescing, and concurrency."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.ahamove_client import AhaMoveClient
from app.ahamove_orders import AhaMoveOrderService
from app.ahamove_shipping import AhaMoveShippingService
from app.config import ProviderMode, Settings
from app.delivery_models import Shipment
from app.delivery_sync_scheduler import DeliverySyncScheduler
from app.delivery_sync_service import AhaMoveDeliverySyncService
from app.delivery_tracking_models import TrackingEvent
from app.models import Base, Order


def _make_settings(
    *,
    mode: ProviderMode = ProviderMode.AHAMOVE_STAGING,
    polling_enabled: bool = True,
    batch_size: int = 5,
    min_interval: float = 30.0,
) -> Settings:
    return Settings(
        provider_mode=mode,
        allow_production=False,
        ahamove_api_key="test-key",
        ahamove_mobile="0912345678",
        polling_enabled=polling_enabled,
        polling_interval_seconds=30.0,
        polling_batch_size=batch_size,
        sync_min_interval_seconds=min_interval,
        sync_backoff_max_seconds=300.0,
    )


def _setup_db(tmp_path: Path):
    db_file = tmp_path / "sched_test.db"
    url = "sqlite:///" + str(db_file).replace("\\", "/")
    eng = create_engine(url, connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=eng, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=eng)
    return Session


def _seed_ship(
    Session,
    *,
    prov_id: str | None,
    provider: str = "AhaMove",
    env: str = "AHAMOVE_STAGING",
    status: str = "SEARCHING_DRIVER",
    sync_pending: bool = False,
    next_sync_at: datetime | None = None,
) -> tuple[int, int]:
    with Session() as db:
        order = Order(
            customer_id="cust-sched",
            customer_name="Sched",
            phone="0900000001",
            address="227 Nguyen Van Cu",
            zone_id="AHAMOVE",
            payment_method="COD",
            status="READY",
            subtotal=45000,
            discount=0,
            shipping_fee=21000,
            total=66000,
        )
        db.add(order)
        db.flush()
        ship = Shipment(
            order_id=order.id,
            provider=provider,
            tracking_code=f"D2C-{order.id}-SC",
            status=status,
            pickup_name="Store",
            pickup_phone="0912345678",
            pickup_address="7/28 Thanh Thai",
            recipient_name="Sched",
            recipient_phone="0900000001",
            recipient_address="227 Nguyen Van Cu",
            delivery_note="",
            cod_amount=45000,
            provider_order_id=prov_id,
            provider_status="ASSIGNING" if prov_id else None,
            provider_environment=env,
            sync_pending=sync_pending,
            sync_requested_generation=1 if sync_pending else 0,
            next_sync_at=next_sync_at,
        )
        db.add(ship)
        db.flush()
        db.add(TrackingEvent(shipment_id=ship.id, status=status, message="Init"))
        db.commit()
        return order.id, ship.id


def test_scheduler_disabled_and_mock_modes_send_zero_requests(tmp_path: Path):
    Session = _setup_db(tmp_path)
    _seed_ship(Session, prov_id="26SC1", sync_pending=True)
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.path)
        return httpx.Response(200, json={})

    def factory(s: Settings):
        c = AhaMoveClient(s, transport=httpx.MockTransport(handler))
        return c, AhaMoveShippingService(c, s), AhaMoveOrderService(c, s)

    s_dis = _make_settings(polling_enabled=False)
    sched_dis = DeliverySyncScheduler(Session, lambda: s_dis, service_factory=factory)
    assert sched_dis.run_once() == {"selected": 0, "synced": 0, "failed": 0}

    s_mock = _make_settings(mode=ProviderMode.MOCK_DEMO, polling_enabled=True)
    sched_mock = DeliverySyncScheduler(Session, lambda: s_mock, service_factory=factory)
    assert sched_mock.run_once() == {"selected": 0, "synced": 0, "failed": 0}
    assert calls == []


def test_scheduler_batch_size_per_shipment_interval_and_terminal_filtering(tmp_path: Path):
    Session = _setup_db(tmp_path)
    now = datetime(2026, 11, 26, 6, 0, 0, tzinfo=timezone.utc).replace(tzinfo=None)

    # 3 eligible active AhaMove shipments, 1 terminal DELIVERED, 1 Mock
    _seed_ship(Session, prov_id="26SC1", sync_pending=True)
    _seed_ship(Session, prov_id="26SC2", sync_pending=False)
    _seed_ship(Session, prov_id="26SC3", sync_pending=False)
    _seed_ship(Session, prov_id="26TERM", status="DELIVERED", sync_pending=False)
    _seed_ship(Session, prov_id=None, provider="Mock Delivery", env="MOCK_DEMO", sync_pending=False)

    detail_calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": "tok-stg"})
        pid = req.url.path.rsplit("/", 1)[-1]
        detail_calls.append(pid)
        return httpx.Response(200, json={"_id": pid, "status": "ASSIGNING"})

    def factory(s: Settings):
        c = AhaMoveClient(s, transport=httpx.MockTransport(handler))
        return c, AhaMoveShippingService(c, s), AhaMoveOrderService(c, s)

    settings = _make_settings(batch_size=2, min_interval=30.0)
    sched = DeliverySyncScheduler(Session, lambda: settings, service_factory=factory, clock=lambda: now)

    # First cycle: batch_size=2 caps at 2 shipments (26SC1 prioritized due to sync_pending=True)
    res1 = sched.run_once()
    assert res1 == {"selected": 2, "synced": 2, "failed": 0}
    assert detail_calls == ["26SC1", "26SC2"]

    # Immediate second cycle at same clock: 26SC1 and 26SC2 skipped by next_sync_at; only 26SC3 runs
    res2 = sched.run_once()
    assert res2 == {"selected": 1, "synced": 1, "failed": 0}
    assert detail_calls == ["26SC1", "26SC2", "26SC3"]

    # Third cycle at same clock: 0 eligible (no busy storm, terminal 26TERM not polled)
    res3 = sched.run_once()
    assert res3 == {"selected": 0, "synced": 0, "failed": 0}


def test_scheduler_backoff_on_transient_failure_and_callback_during_sync_preserved(tmp_path: Path):
    Session = _setup_db(tmp_path)
    oid, sid = _seed_ship(Session, prov_id="26BK1", sync_pending=True)
    clock_box = {"now": datetime(2026, 11, 26, 6, 0, 0, tzinfo=timezone.utc).replace(tzinfo=None)}

    # Part 1: Transient 503/timeout increments failure count and sets bounded backoff
    def fail_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": "tok-stg"})
        return httpx.Response(503, json={"code": "SERVICE_UNAVAILABLE"})

    def fail_factory(s: Settings):
        c = AhaMoveClient(s, transport=httpx.MockTransport(fail_handler))
        return c, AhaMoveShippingService(c, s), AhaMoveOrderService(c, s)

    settings = _make_settings(min_interval=30.0)
    sched_fail = DeliverySyncScheduler(Session, lambda: settings, service_factory=fail_factory, clock=lambda: clock_box["now"])
    res_fail = sched_fail.run_once()
    assert res_fail == {"selected": 1, "synced": 0, "failed": 1}

    with Session() as db:
        ship = db.get(Shipment, sid)
        assert ship.sync_pending is True
        assert ship.sync_failure_count == 1
        assert ship.next_sync_at == clock_box["now"] + timedelta(seconds=30.0)

    # Immediate retry before backoff expires must not run
    assert sched_fail.run_once() == {"selected": 0, "synced": 0, "failed": 0}

    # Part 2: Callback arriving DURING in-flight sync must keep sync_pending=True
    def callback_during_sync_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": "tok-stg"})
        # Simulate concurrent webhook incrementing sync_requested_generation while GET is in-flight
        with Session() as db2:
            s2 = db2.get(Shipment, sid)
            s2.sync_requested_generation += 1
            s2.sync_pending = True
            db2.commit()
        return httpx.Response(200, json={"_id": "26BK1", "status": "ACCEPTED", "supplier_id": "SUP-1", "supplier_name": "TX"})

    def ok_factory(s: Settings):
        c = AhaMoveClient(s, transport=httpx.MockTransport(callback_during_sync_handler))
        return c, AhaMoveShippingService(c, s), AhaMoveOrderService(c, s)

    clock_box["now"] = clock_box["now"] + timedelta(seconds=35.0)
    sync_svc = AhaMoveDeliverySyncService(settings, service_factory=ok_factory, clock=lambda: clock_box["now"])
    with Session() as db:
        out = sync_svc.sync_shipment(db, oid)
        assert out.current_status == "DRIVER_ASSIGNED"

    with Session() as db:
        ship = db.get(Shipment, sid)
        assert ship.sync_pending is True  # newer generation preserved!
        assert ship.sync_requested_generation > ship.sync_processed_generation


def test_scheduler_graceful_start_and_stop(tmp_path: Path):
    Session = _setup_db(tmp_path)
    s_dis = _make_settings(polling_enabled=False)

    async def _run():
        sched = DeliverySyncScheduler(Session, lambda: s_dis)
        await sched.start()
        await asyncio.sleep(0.05)
        assert await sched.stop() is True

    asyncio.run(_run())


def test_s01_idle_scheduler_stop_returns_promptly_no_extra_cycle(tmp_path: Path):
    import dataclasses
    import time
    Session = _setup_db(tmp_path)
    s = dataclasses.replace(_make_settings(polling_enabled=True), polling_interval_seconds=300.0)
    calls = {"n": 0}

    class CountingScheduler(DeliverySyncScheduler):
        def run_once(self) -> dict[str, int]:
            calls["n"] += 1
            return {"selected": 0, "synced": 0, "failed": 0}

    async def _run():
        sched = CountingScheduler(Session, lambda: s)
        await sched.start()
        await asyncio.sleep(0.05)
        assert calls["n"] == 1
        t0 = time.perf_counter()
        stopped = await sched.stop()
        elapsed = time.perf_counter() - t0
        assert stopped is True
        assert elapsed < 1.0
        assert sched.worker_active is False
        assert calls["n"] == 1

    asyncio.run(_run())


def test_s02_s03_s04_blocking_worker_stop_waits_no_second_cycle_repeated_stop_safe(tmp_path: Path):
    import threading
    Session = _setup_db(tmp_path)
    s = _make_settings(polling_enabled=True)
    started = threading.Event()
    release = threading.Event()
    finished = threading.Event()
    calls = {"n": 0}

    class BlockingScheduler(DeliverySyncScheduler):
        def run_once(self) -> dict[str, int]:
            calls["n"] += 1
            started.set()
            release.wait(timeout=5.0)
            finished.set()
            return {"selected": 1, "synced": 1, "failed": 0}

    async def _run():
        sched = BlockingScheduler(Session, lambda: s)
        await sched.start()
        assert await asyncio.to_thread(started.wait, 2.0) is True
        assert sched.worker_active is True

        # Bounded timeout while worker is blocked must report incomplete shutdown (False)
        assert await sched.stop(timeout=0.05) is False
        assert finished.is_set() is False
        assert sched.worker_active is True

        # Full stop() waits until worker is released, then completes cleanly
        stop_task = asyncio.create_task(sched.stop())
        await asyncio.sleep(0.05)
        assert stop_task.done() is False
        release.set()
        assert await stop_task is True
        assert finished.is_set() is True
        assert sched.worker_active is False
        assert calls["n"] == 1  # S03: no second cycle started

        # S04: repeated stop() is safe
        assert await sched.stop() is True

    asyncio.run(_run())


def test_s05_worker_exception_handled_and_observable(tmp_path: Path):
    import threading
    Session = _setup_db(tmp_path)
    s = _make_settings(polling_enabled=True)
    started = threading.Event()

    class FailingScheduler(DeliverySyncScheduler):
        def run_once(self) -> dict[str, int]:
            started.set()
            raise RuntimeError("LOCAL_TEST_BOOM_SECRET_REDACTED")

    async def _run():
        sched = FailingScheduler(Session, lambda: s)
        await sched.start()
        assert await asyncio.to_thread(started.wait, 2.0) is True
        assert await sched.stop() is True
        assert sched.worker_active is False
        assert sched.last_error == "RuntimeError"

    asyncio.run(_run())


def test_s07_lifespan_teardown_awaits_scheduler_completion(tmp_path: Path, monkeypatch):
    import threading
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app import database as db_mod, main as main_mod
    from app.models import Base

    db_path = tmp_path / "lifespan_test.db"
    eng = create_engine(f"sqlite:///{db_path.as_posix()}", connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=eng, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=eng)

    received_engines = []
    monkeypatch.setattr(db_mod, "engine", eng)
    monkeypatch.setattr(db_mod, "SessionLocal", Session)
    monkeypatch.setattr(main_mod, "ensure_busy_until_column", lambda target_engine=None: received_engines.append(target_engine))
    monkeypatch.setenv("D2C_TEST_MODE", "0")
    monkeypatch.setattr(main_mod, "load_settings", lambda env_file=None: _make_settings(polling_enabled=True))

    started = threading.Event()
    finished = threading.Event()

    class LifespanFakeScheduler(DeliverySyncScheduler):
        def run_once(self) -> dict[str, int]:
            started.set()
            import time
            time.sleep(0.15)
            finished.set()
            return {"selected": 0, "synced": 0, "failed": 0}

    monkeypatch.setattr(main_mod, "DeliverySyncScheduler", LifespanFakeScheduler)

    test_app = FastAPI(lifespan=main_mod.lifespan)
    with TestClient(test_app):
        assert started.wait(timeout=2.0) is True
    # Lifespan exit must have awaited scheduler.stop() until worker finished
    assert finished.is_set() is True
    assert received_engines == [eng]
    eng.dispose()
