import os
os.environ.setdefault("D2C_TEST_MODE", "1")

from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.main import ensure_payment_tables_and_columns
from app.models import Food, FoodSize, Order
from app.payment_adapter import MockPaymentAdapter
from app.payment_models import RefundTransaction
from app.payment_service import RefundService, reject_order_with_compensation
from app.schemas import OrderCreate, OrderItemIn
from app.services import create_order
from app.config import ProviderMode


def test_c01_c02_concurrent_rejection_and_refund_claim_single_execution(tmp_path):
    db_path = tmp_path / "conc.db"
    eng = create_engine(f"sqlite:///{db_path.as_posix()}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    ensure_payment_tables_and_columns(eng)
    sf = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)

    with sf() as db:
        f = Food(name="Pho", category="Nuoc", base_price=50000, available=True)
        db.add(f)
        db.flush()
        s = FoodSize(food_id=f.id, name="Lon", extra_price=0)
        db.add(s)
        db.commit()
        order = create_order(
            db,
            OrderCreate(
                customer_id="customer-demo",
                customer_name="Conc",
                phone="0900000001",
                address="Addr",
                zone_id="near",
                payment_method="MOCK_PREPAID",
                items=[OrderItemIn(food_id=f.id, size_id=s.id, quantity=1)],
            ),
            provider_mode=ProviderMode.MOCK_DEMO,
        )
        oid = order.id

    def _reject_once():
        with sf() as db:
            o = db.get(Order, oid)
            try:
                reject_order_with_compensation(db, o, "Concurrent reject", session_factory=sf, adapter=MockPaymentAdapter(sf))
                return "OK"
            except Exception:
                return "CONFLICT"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: _reject_once(), range(2)))

    assert results.count("OK") == 1
    assert results.count("CONFLICT") == 1

    with sf() as db:
        refs = db.scalars(select(RefundTransaction).where(RefundTransaction.order_id == oid)).all()
        assert len(refs) == 1
        assert refs[0].status == "SUCCEEDED"
        assert refs[0].attempt_count == 1
