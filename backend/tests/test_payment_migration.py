import os
os.environ.setdefault("D2C_TEST_MODE", "1")

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app, ensure_payment_tables_and_columns
from app.models import Food, FoodSize, Order, Voucher
from app.payment_models import PaymentTransaction, RefundTransaction
from app.services import attach_order_delivery_summaries


def test_additive_migration_idempotent_and_legacy_prepaid_blocked_without_backfill(tmp_path):
    db_path = tmp_path / "legacy.db"
    eng = create_engine(f"sqlite:///{db_path.as_posix()}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    # Run migration twice (M01, M02)
    ensure_payment_tables_and_columns(eng)
    ensure_payment_tables_and_columns(eng)
    sf = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)

    with sf() as db:
        v = Voucher(code="LEG10", kind="FIXED", value=10000, min_subtotal=0, expires_at="2030-01-01T00:00:00", usage_limit=5, used_count=1)
        # Note: datetime parsed by SQLite/SQLAlchemy
        from datetime import datetime
        v.expires_at = datetime(2030, 1, 1)
        db.add(v)
        # Legacy MOCK_PREPAID order without PaymentTransaction and without voucher_consumed_at
        legacy_order = Order(
            customer_id="customer-demo",
            customer_name="Legacy",
            phone="0900000001",
            address="Addr",
            zone_id="near",
            payment_method="MOCK_PREPAID",
            status="PENDING",
            subtotal=45000,
            discount=10000,
            shipping_fee=15000,
            total=50000,
            voucher_code="LEG10",
            voucher_consumed_at=None,
        )
        db.add(legacy_order)
        db.commit()
        oid = legacy_order.id

        # M04: No fabricated payment/refund backfill
        assert db.scalar(select(PaymentTransaction).where(PaymentTransaction.order_id == oid)) is None
        assert db.scalar(select(RefundTransaction).where(RefundTransaction.order_id == oid)) is None

        # M03: Legacy Order readable with LEGACY_UNVERIFIED
        out = attach_order_delivery_summaries(db, [legacy_order])[0]
        assert out.payment_status == "LEGACY_UNVERIFIED"
        assert out.paid_amount is None
        assert out.refund_status is None

    def _override_db():
        with sf() as s:
            yield s

    app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(app)
        # R05: Legacy prepaid without capture fails safely with PAYMENT_CAPTURE_NOT_VERIFIED
        resp = client.patch(f"/merchant/orders/{oid}/status", json={"action": "reject", "reason": "Out of stock"})
        assert resp.status_code == 409
        assert resp.json()["detail"]["code"] == "PAYMENT_CAPTURE_NOT_VERIFIED"

        # V05: Legacy voucher without consumption evidence is not restored
        with sf() as db:
            assert db.get(Voucher, "LEG10").used_count == 1
    finally:
        app.dependency_overrides.clear()
