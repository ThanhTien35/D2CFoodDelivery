"""Transactional outbox atomicity and business transition tests (O01-O12)."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.ahamove_client import AhaMoveClient
from app.ahamove_orders import AhaMoveOrderService
from app.ahamove_shipping import AhaMoveShippingService
from app.config import NotificationProviderMode, NotificationSettings, ProviderMode, Settings
from app.database import Base
from app.delivery_models import Shipment
from app.delivery_sync_service import AhaMoveDeliverySyncService
from app.main import ensure_delivery_tables_and_columns, ensure_notification_tables_and_columns, ensure_order_shipping_columns
from app.models import Food, FoodSize, Order, Voucher
from app.notification_models import NotificationDevice, NotificationOutbox
from app.notification_service import DEMO_MERCHANT_ID, NotificationProcessor
from app.schemas import OrderCreate, OrderItemIn, StatusUpdate
from app.services import change_status, create_order


def _setup_db(tmp_path: Path):
    db_file = tmp_path / "outbox_test.db"
    url = f"sqlite:///{db_file.as_posix()}"
    eng = create_engine(url, connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=eng, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=eng)
    ensure_order_shipping_columns(eng)
    ensure_delivery_tables_and_columns(eng)
    ensure_notification_tables_and_columns(eng)

    with Session() as db:
        food = Food(name="Bun Bo", category="Mon nuoc", base_price=45000, available=True)
        db.add(food)
        db.flush()
        size = FoodSize(food_id=food.id, name="Nho", extra_price=0)
        db.add(size)
        db.add(Voucher(code="EXHAUSTED", kind="FIXED", value=5000, min_subtotal=0, expires_at=datetime(2030, 1, 1), usage_limit=1, used_count=1))
        db.commit()
        food_id, size_id = food.id, size.id

    return url, Session, eng, food_id, size_id


def _make_order_req(food_id: int, size_id: int, *, voucher_code: str | None = None) -> OrderCreate:
    return OrderCreate(
        customer_id="cust-o1",
        customer_name="Nguyen Van A",
        phone="0901234567",
        address="227 Nguyen Van Cu",
        zone_id="near",
        payment_method="COD",
        voucher_code=voucher_code,
        items=[OrderItemIn(food_id=food_id, size_id=size_id, quantity=1)],
    )


def test_o01_to_o04_o11_o12_order_outbox_atomicity_and_restart_and_disabled(tmp_path: Path):
    url, Session, eng, food_id, size_id = _setup_db(tmp_path)

    # O02: Failed order creation (exhausted voucher) leaves zero outbox rows
    with Session() as db:
        with pytest.raises(HTTPException):
            create_order(db, _make_order_req(food_id, size_id, voucher_code="EXHAUSTED"), provider_mode=ProviderMode.MOCK_TEST)
    with Session() as db:
        assert db.scalars(select(NotificationOutbox)).all() == []

    # O01: Successful order creation atomically creates ORDER_CREATED for merchant-demo
    with Session() as db:
        order = create_order(db, _make_order_req(food_id, size_id), provider_mode=ProviderMode.MOCK_TEST)
        oid = order.id

    with Session() as db:
        ob1 = db.scalars(select(NotificationOutbox)).all()
        assert len(ob1) == 1
        assert ob1[0].event_type == "ORDER_CREATED"
        assert ob1[0].recipient_id == DEMO_MERCHANT_ID
        assert ob1[0].recipient_role == "MERCHANT"
        payload = json.loads(ob1[0].data_payload)
        assert "0901234567" not in ob1[0].data_payload  # No phone PII
        assert "Nguyen Van Cu" not in ob1[0].data_payload  # No address PII
        assert payload["order_id"] == str(oid)

    # O03: Merchant accept -> ORDER_ACCEPTED for customer
    with Session() as db:
        o = db.get(Order, oid)
        change_status(db, o, StatusUpdate(action="accept"))

    with Session() as db:
        events = [r.event_type for r in db.scalars(select(NotificationOutbox).order_by(NotificationOutbox.id)).all()]
        assert events == ["ORDER_CREATED", "ORDER_ACCEPTED"]

    # O04: Separate order rejected -> ORDER_REJECTED without fake refund claim
    with Session() as db:
        o2 = create_order(db, _make_order_req(food_id, size_id), provider_mode=ProviderMode.MOCK_TEST)
        change_status(db, o2, StatusUpdate(action="reject", reason="Het mon"))
        rej = db.scalar(
            select(NotificationOutbox).where(
                NotificationOutbox.order_id == o2.id,
                NotificationOutbox.event_type == "ORDER_REJECTED",
            )
        )
        assert rej is not None
        assert "hoàn tiền" not in rej.body.lower()

    # O11: Outbox survives engine/session restart
    eng.dispose()
    eng2 = create_engine(url, connect_args={"check_same_thread": False})
    Session2 = sessionmaker(bind=eng2, autoflush=False, autocommit=False)
    with Session2() as db:
        assert len(db.scalars(select(NotificationOutbox)).all()) == 4

        # O12: DISABLED mode marks SKIPPED_DISABLED, never SENT, and does not replay later
        proc_dis = NotificationProcessor(Session2, lambda: NotificationSettings(mode=NotificationProviderMode.DISABLED))
        res_dis = proc_dis.process_batch()
        assert res_dis["skipped_disabled"] == 4
        assert res_dis["sent"] == 0
        statuses = {r.status for r in db.scalars(select(NotificationOutbox)).all()}
        assert statuses == {"SKIPPED_DISABLED"}

    proc_mock = NotificationProcessor(Session2, lambda: NotificationSettings(mode=NotificationProviderMode.MOCK_DEMO))
    res_later = proc_mock.process_batch()
    assert res_later["selected"] == 0
    eng2.dispose()


def test_o06_to_o10_shipment_sync_outbox_and_p07_fix01_semantics(tmp_path: Path):
    _, Session, eng, food_id, size_id = _setup_db(tmp_path)
    with Session() as db:
        o = create_order(db, _make_order_req(food_id, size_id), provider_mode=ProviderMode.MOCK_TEST)
        o.status = "READY"
        o.shipping_provider = "AhaMove"
        o.shipping_environment = "AHAMOVE_STAGING"
        ship = Shipment(
            order_id=o.id,
            provider="AhaMove",
            tracking_code=f"D2C-{o.id}-REF",
            status="SEARCHING_DRIVER",
            pickup_name="Store",
            pickup_phone="0900000001",
            pickup_address="Pickup",
            recipient_name="Cust",
            recipient_phone="0900000002",
            recipient_address="Drop",
            delivery_note="",
            cod_amount=45000,
            provider_order_id="26NOTIF1",
            provider_status="ASSIGNING",
            provider_environment="AHAMOVE_STAGING",
        )
        db.add(ship)
        db.commit()
        oid = o.id

    payloads = iter([
        # 1. COMPLETED_UNVERIFIED (O09: no SHIPMENT_DELIVERED)
        {"_id": "26NOTIF1", "status": "COMPLETED"},
        # 2. CANCELLED (O08: READY Order preserved, SHIPMENT_CANCELLED for customer + merchant)
        {"_id": "26NOTIF1", "status": "CANCELLED"},
        # 3. Repeated CANCELLED (O07: unchanged -> 0 new outbox events)
        {"_id": "26NOTIF1", "status": "CANCELLED"},
        # 4. Verified COMPLETED -> DELIVERED (O06)
        {"_id": "26NOTIF1", "status": "COMPLETED", "path": [{}, {"status": "COMPLETED"}]},
    ])

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": "tok-stg"})
        return httpx.Response(200, json=next(payloads))

    cfg = Settings(
        provider_mode=ProviderMode.AHAMOVE_STAGING,
        allow_production=False,
        ahamove_api_key="k",
        ahamove_mobile="84901234567",
    )

    def factory(s: Settings):
        c = AhaMoveClient(s, transport=httpx.MockTransport(handler))
        return c, AhaMoveShippingService(c, s), AhaMoveOrderService(c, s)

    svc = AhaMoveDeliverySyncService(cfg, service_factory=factory)
    with Session() as db:
        svc.sync_shipment(db, oid)  # 1. COMPLETED_UNVERIFIED
        assert not db.scalars(select(NotificationOutbox).where(NotificationOutbox.event_type == "SHIPMENT_DELIVERED")).all()

        svc.sync_shipment(db, oid)  # 2. CANCELLED
        assert db.get(Order, oid).status == "READY"
        cancel_evs = db.scalars(
            select(NotificationOutbox).where(NotificationOutbox.event_type == "SHIPMENT_CANCELLED")
        ).all()
        assert {(e.recipient_role, e.recipient_id) for e in cancel_evs} == {
            ("CUSTOMER", "cust-o1"),
            ("MERCHANT", DEMO_MERCHANT_ID),
        }

        before_cnt = len(db.scalars(select(NotificationOutbox)).all())
        svc.sync_shipment(db, oid)  # 3. Repeated CANCELLED
        assert len(db.scalars(select(NotificationOutbox)).all()) == before_cnt

        svc.sync_shipment(db, oid)  # 4. Verified DELIVERED
        deliv_evs = db.scalars(
            select(NotificationOutbox).where(NotificationOutbox.event_type == "SHIPMENT_DELIVERED")
        ).all()
        assert len(deliv_evs) == 1
        assert deliv_evs[0].recipient_id == "cust-o1"
    eng.dispose()
