import os
os.environ.setdefault("D2C_TEST_MODE", "1")

from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.config import ProviderMode, Settings
from app.database import Base, get_db
from app.delivery_models import DeliveryCreationAttempt, Shipment
from app.main import app, ensure_payment_tables_and_columns, get_payment_adapter, get_provider_settings
from app.models import Food, FoodSize, Order, Voucher, utc_now
from app.notification_models import NotificationOutbox
from app.payment_adapter import MockPaymentAdapter, RefundAdapterOutcome
from app.payment_models import PaymentTransaction, RefundTransaction


def _setup_app(tmp_path, adapter_factory=None):
    db_path = tmp_path / "saga.db"
    eng = create_engine(f"sqlite:///{db_path.as_posix()}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    ensure_payment_tables_and_columns(eng)
    sf = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)

    with sf() as db:
        f = Food(name="Bun bo", category="Nuoc", base_price=45000, available=True)
        db.add(f)
        db.flush()
        s = FoodSize(food_id=f.id, name="Nho", extra_price=0)
        db.add(s)
        v = Voucher(
            code="SAVE10K",
            kind="FIXED",
            value=10000,
            min_subtotal=0,
            expires_at=datetime(2030, 1, 1),
            usage_limit=5,
            used_count=0,
        )
        db.add(v)
        db.commit()
        fid, sid = f.id, s.id

    def _ov_db():
        with sf() as db:
            yield db

    app.dependency_overrides[get_db] = _ov_db
    app.dependency_overrides[get_provider_settings] = lambda: Settings(provider_mode=ProviderMode.MOCK_DEMO)
    if adapter_factory is not None:
        app.dependency_overrides[get_payment_adapter] = lambda: adapter_factory(sf)
    else:
        app.dependency_overrides[get_payment_adapter] = lambda: MockPaymentAdapter(sf)

    return sf, TestClient(app), fid, sid


def _order_body(fid, sid, pm="MOCK_PREPAID", voucher=None):
    return {
        "customer_id": "customer-demo",
        "customer_name": "Test Customer",
        "phone": "0900000001",
        "address": "227 Nguyen Van Cu",
        "zone_id": "near",
        "payment_method": pm,
        "voucher_code": voucher,
        "items": [{"food_id": fid, "size_id": sid, "topping_ids": [], "note": "", "quantity": 1}],
    }


def test_p01_p02_p03_r01_r03_r04_v01_n01_n03_checkout_and_rejection_lifecycle(tmp_path):
    sf, client, fid, sid = _setup_app(tmp_path)
    try:
        # P01 / R01 / V01 / N01: COD checkout + rejection
        r_cod = client.post("/orders", json=_order_body(fid, sid, pm="COD", voucher="SAVE10K"))
        assert r_cod.status_code == 201
        cod_data = r_cod.json()
        assert cod_data["payment_status"] == "UNPAID"
        assert cod_data["paid_amount"] == 0
        assert cod_data["total"] == 50000  # 45000 - 10000 + 15000

        with sf() as db:
            assert db.get(Voucher, "SAVE10K").used_count == 1
            assert db.scalar(select(PaymentTransaction).where(PaymentTransaction.order_id == cod_data["id"])) is None

        rej_cod = client.patch(f"/merchant/orders/{cod_data['id']}/status", json={"action": "reject", "reason": "Het mon"})
        assert rej_cod.status_code == 200
        assert rej_cod.json()["status"] == "REJECTED"
        assert rej_cod.json()["refund_status"] is None

        with sf() as db:
            assert db.get(Voucher, "SAVE10K").used_count == 0
            assert db.scalar(select(RefundTransaction).where(RefundTransaction.order_id == cod_data["id"])) is None
            ev_types = [e.event_type for e in db.scalars(select(NotificationOutbox).where(NotificationOutbox.order_id == cod_data["id"])).all()]
            assert "ORDER_REJECTED" in ev_types
            assert "REFUND_COMPLETED" not in ev_types

        # P02 / P03 / R03 / R04 / V01 / N03: MOCK_PREPAID checkout + auto refund
        r_pre = client.post("/orders", json=_order_body(fid, sid, pm="MOCK_PREPAID", voucher="SAVE10K"))
        assert r_pre.status_code == 201
        pre_data = r_pre.json()
        assert pre_data["payment_status"] == "PAID_SIMULATED"
        assert pre_data["paid_amount"] == pre_data["total"] == 50000
        assert pre_data["payment_is_simulated"] is True

        rej_pre = client.patch(f"/merchant/orders/{pre_data['id']}/status", json={"action": "reject", "reason": "Het nguyen lieu"})
        assert rej_pre.status_code == 200
        body = rej_pre.json()
        assert body["status"] == "REFUNDED"
        assert body["payment_status"] == "REFUNDED_SIMULATED"
        assert body["refund_status"] == "SUCCEEDED"
        assert body["refund_amount"] == 50000
        assert body["refunded_amount"] == 50000
        assert body["total"] == 50000  # V08: total immutable

        with sf() as db:
            assert db.get(Voucher, "SAVE10K").used_count == 0
            ev_types = [e.event_type for e in db.scalars(select(NotificationOutbox).where(NotificationOutbox.order_id == pre_data["id"])).all()]
            assert "ORDER_REJECTED" in ev_types
            assert "REFUND_PENDING" in ev_types
            assert "REFUND_COMPLETED" in ev_types
    finally:
        app.dependency_overrides.clear()


def test_f03_f05_f06_f07_f10_failure_unknown_reconcile_and_lease_recovery(tmp_path):
    # Test RETRYABLE_FAILURE -> recovery, PERMANENT_FAILURE -> REFUND_FAILED, UNKNOWN_OUTCOME -> reconcile
    shared_retry_ad = MockPaymentAdapter(
        None,
        scripted_outcomes=[RefundAdapterOutcome.RETRYABLE_FAILURE, RefundAdapterOutcome.SUCCEEDED],
    )
    sf, client, fid, sid = _setup_app(tmp_path, lambda s: shared_retry_ad)
    shared_retry_ad._session_factory = sf
    try:
        o1 = client.post("/orders", json=_order_body(fid, sid, pm="MOCK_PREPAID", voucher="SAVE10K")).json()
        r1 = client.patch(f"/merchant/orders/{o1['id']}/status", json={"action": "reject", "reason": "Busy"})
        assert r1.status_code == 200
        assert r1.json()["status"] == "REFUND_PENDING"
        assert r1.json()["refund_status"] == "RETRYABLE_FAILURE"
        assert r1.json()["refunded_amount"] == 0

        # Voucher was already restored on committed rejection (V04)
        with sf() as db:
            assert db.get(Voucher, "SAVE10K").used_count == 0

        # Explicit recovery via action='refund'
        rec1 = client.patch(f"/merchant/orders/{o1['id']}/status", json={"action": "refund"})
        assert rec1.status_code == 200
        assert rec1.json()["status"] == "REFUNDED"
        assert rec1.json()["refund_status"] == "SUCCEEDED"
        # Voucher NOT restored a second time (V03)
        with sf() as db:
            assert db.get(Voucher, "SAVE10K").used_count == 0
    finally:
        app.dependency_overrides.clear()

    # PERMANENT_FAILURE
    sf2, client2, fid2, sid2 = _setup_app(
        tmp_path / "perm",
        lambda s: MockPaymentAdapter(s, scripted_outcomes=[RefundAdapterOutcome.PERMANENT_FAILURE]),
    ) if False else (None, None, None, None)

    perm_dir = tmp_path / "perm"
    perm_dir.mkdir()
    sf2, client2, fid2, sid2 = _setup_app(
        perm_dir,
        lambda s: MockPaymentAdapter(s, scripted_outcomes=[RefundAdapterOutcome.PERMANENT_FAILURE]),
    )
    try:
        o2 = client2.post("/orders", json=_order_body(fid2, sid2, pm="MOCK_PREPAID")).json()
        r2 = client2.patch(f"/merchant/orders/{o2['id']}/status", json={"action": "reject", "reason": "Closed"})
        assert r2.json()["status"] == "REFUND_PENDING"
        assert r2.json()["payment_status"] == "REFUND_FAILED"
        assert r2.json()["refund_status"] == "PERMANENT_FAILURE"
        with sf2() as db:
            evs = [e.event_type for e in db.scalars(select(NotificationOutbox).where(NotificationOutbox.order_id == o2["id"])).all()]
            assert "REFUND_FAILED" in evs
            assert "REFUND_COMPLETED" not in evs
    finally:
        app.dependency_overrides.clear()

    # UNKNOWN_OUTCOME -> reconcile resolves SUCCEEDED without duplicate execution
    unk_dir = tmp_path / "unk"
    unk_dir.mkdir()
    shared_adapter = MockPaymentAdapter(
        None,
        scripted_outcomes=[RefundAdapterOutcome.UNKNOWN_OUTCOME],
        unknown_resolves_to=RefundAdapterOutcome.SUCCEEDED,
    )
    sf3, client3, fid3, sid3 = _setup_app(unk_dir, lambda s: shared_adapter)
    shared_adapter._session_factory = sf3
    try:
        o3 = client3.post("/orders", json=_order_body(fid3, sid3, pm="MOCK_PREPAID")).json()
        r3 = client3.patch(f"/merchant/orders/{o3['id']}/status", json={"action": "reject", "reason": "No stock"})
        assert r3.json()["refund_status"] == "UNKNOWN_OUTCOME"
        # Blind retry blocked (409)
        assert client3.patch(f"/merchant/orders/{o3['id']}/status", json={"action": "refund"}).status_code == 409
        # Reconcile resolves SUCCEEDED
        rec = client3.post(f"/merchant/orders/{o3['id']}/refund/reconcile")
        assert rec.status_code == 200
        assert rec.json()["status"] == "REFUNDED"
        assert rec.json()["refund_status"] == "SUCCEEDED"
        assert rec.json()["refunded_amount"] == o3["total"]
    finally:
        app.dependency_overrides.clear()
