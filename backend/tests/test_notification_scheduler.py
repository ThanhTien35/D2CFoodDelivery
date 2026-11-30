"""NotificationScheduler lifecycle, graceful shutdown, and batch tests (S01-S07)."""
from __future__ import annotations

import asyncio
import json
import threading
import time
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import database as db_mod, main as main_mod
from app.config import NotificationProviderMode, NotificationSettings
from app.database import Base
from app.main import ensure_notification_tables_and_columns
from app.models import Order
from app.notification_models import NotificationDevice, NotificationOutbox
from app.notification_scheduler import NotificationScheduler


def _setup_db(tmp_path: Path):
    db_file = tmp_path / "notif_sched.db"
    eng = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=eng, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=eng)
    ensure_notification_tables_and_columns(eng)
    return Session, eng


def test_s01_to_s05_notification_scheduler_graceful_shutdown_and_exceptions(tmp_path: Path):
    Session, eng = _setup_db(tmp_path)
    s = NotificationSettings(mode=NotificationProviderMode.MOCK_DEMO, polling_enabled=True, polling_interval_seconds=120.0)

    # S01: Idle shutdown returns promptly
    calls = {"n": 0}

    class IdleSched(NotificationScheduler):
        def run_once(self):
            calls["n"] += 1
            return {"selected": 0, "claimed": 0, "sent": 0, "simulated": 0, "retried": 0, "failed": 0}

    async def _run_s01():
        sc = IdleSched(Session, lambda: s)
        await sc.start()
        await asyncio.sleep(0.05)
        t0 = time.perf_counter()
        assert await sc.stop() is True
        assert time.perf_counter() - t0 < 1.0
        assert calls["n"] == 1

    asyncio.run(_run_s01())

    # S02, S03, S04: Active worker waits for completion, no 2nd cycle, repeated stop safe
    started = threading.Event()
    release = threading.Event()
    finished = threading.Event()
    calls2 = {"n": 0}

    class BlockingSched(NotificationScheduler):
        def run_once(self):
            calls2["n"] += 1
            started.set()
            release.wait(timeout=5.0)
            finished.set()
            return {"selected": 1, "claimed": 1, "sent": 0, "simulated": 1, "retried": 0, "failed": 0}

    async def _run_s02():
        sc = BlockingSched(Session, lambda: s)
        await sc.start()
        assert await asyncio.to_thread(started.wait, 2.0) is True
        assert await sc.stop(timeout=0.05) is False
        assert sc.worker_active is True

        stop_task = asyncio.create_task(sc.stop())
        await asyncio.sleep(0.05)
        assert stop_task.done() is False
        release.set()
        assert await stop_task is True
        assert finished.is_set() is True
        assert sc.worker_active is False
        assert calls2["n"] == 1
        assert await sc.stop() is True

    asyncio.run(_run_s02())

    # S05: Worker exception observable
    started3 = threading.Event()

    class ErrSched(NotificationScheduler):
        def run_once(self):
            started3.set()
            raise ValueError("LOCAL_TEST_ERR")

    async def _run_s05():
        sc = ErrSched(Session, lambda: s)
        await sc.start()
        assert await asyncio.to_thread(started3.wait, 2.0) is True
        assert await sc.stop() is True
        assert sc.last_error == "ValueError"

    asyncio.run(_run_s05())
    eng.dispose()


def test_s06_s07_test_mode_protection_and_bounded_batch(tmp_path: Path, monkeypatch):
    Session, eng = _setup_db(tmp_path)
    received_engines = []
    monkeypatch.setattr(db_mod, "engine", eng)
    monkeypatch.setattr(db_mod, "SessionLocal", Session)
    monkeypatch.setattr(main_mod, "ensure_busy_until_column", lambda target_engine=None: received_engines.append(target_engine))
    monkeypatch.setenv("D2C_TEST_MODE", "1")

    started = {"flag": False}

    class SpySched(NotificationScheduler):
        async def start(self):
            started["flag"] = True

    monkeypatch.setattr(main_mod, "NotificationScheduler", SpySched)
    test_app = FastAPI(lifespan=main_mod.lifespan)
    with TestClient(test_app):
        pass
    assert started["flag"] is False  # S06: D2C_TEST_MODE=1 never auto-starts scheduler
    assert received_engines == [eng]

    # S07: Bounded batch_size=2 processes 2 of 3 outbox items per run_once()
    with Session() as db:
        db.add(NotificationDevice(installation_id="i1", registration_token="tok-1", principal_id="c1", principal_role="CUSTOMER", active=True))
        o = Order(customer_id="c1", customer_name="C", phone="090", address="A", zone_id="near", payment_method="COD", status="PREPARING", subtotal=100, discount=0, shipping_fee=10, total=110)
        db.add(o)
        db.flush()
        for i in range(3):
            db.add(NotificationOutbox(event_id=f"ev-{i}", event_type="ORDER_ACCEPTED", order_id=o.id, recipient_id="c1", recipient_role="CUSTOMER", title="T", body="B", data_payload=json.dumps({"notification_id": f"n-{i}"}), status="PENDING"))
        db.commit()

    s = NotificationSettings(mode=NotificationProviderMode.MOCK_DEMO, polling_enabled=True, batch_size=2)
    sched = NotificationScheduler(Session, lambda: s)
    r1 = sched.run_once()
    assert r1["selected"] == 2
    assert r1["simulated"] == 2
    r2 = sched.run_once()
    assert r2["selected"] == 1
    assert r2["simulated"] == 1
    with Session() as db:
        assert all(x.status == "SIMULATED" for x in db.scalars(select(NotificationOutbox)).all())
    eng.dispose()
