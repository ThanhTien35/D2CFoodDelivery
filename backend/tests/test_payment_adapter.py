import os
os.environ.setdefault("D2C_TEST_MODE", "1")

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app import models, payment_models  # noqa: F401
from app.payment_adapter import MockPaymentAdapter, RefundAdapterOutcome


def _make_sf(tmp_path):
    db_path = tmp_path / "adapter_test.db"
    eng = create_engine(f"sqlite:///{db_path.as_posix()}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    return sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)


def test_mock_payment_adapter_durable_idempotency_across_instances(tmp_path):
    sf = _make_sf(tmp_path)
    ad1 = MockPaymentAdapter(sf, scripted_outcomes=[RefundAdapterOutcome.SUCCEEDED])
    r1 = ad1.refund_simulated("refund:order:1", 65000)
    assert r1.outcome == RefundAdapterOutcome.SUCCEEDED
    assert r1.provider_refund_id is not None

    # New adapter instance (simulates process restart) configured to fail if re-executed
    ad2 = MockPaymentAdapter(sf, scripted_outcomes=[RefundAdapterOutcome.PERMANENT_FAILURE])
    r2 = ad2.refund_simulated("refund:order:1", 65000)
    assert r2.outcome == RefundAdapterOutcome.SUCCEEDED
    assert r2.provider_refund_id == r1.provider_refund_id

    looked = ad2.lookup_refund("refund:order:1")
    assert looked is not None
    assert looked.outcome == RefundAdapterOutcome.SUCCEEDED
    assert looked.provider_refund_id == r1.provider_refund_id


def test_mock_payment_adapter_failure_and_unknown_reconciliation(tmp_path):
    sf = _make_sf(tmp_path)
    ad = MockPaymentAdapter(
        sf,
        scripted_outcomes=[RefundAdapterOutcome.RETRYABLE_FAILURE, RefundAdapterOutcome.UNKNOWN_OUTCOME],
        unknown_resolves_to=RefundAdapterOutcome.SUCCEEDED,
    )
    r_ret = ad.refund_simulated("refund:order:2", 50000)
    assert r_ret.outcome == RefundAdapterOutcome.RETRYABLE_FAILURE

    # Unknown outcome where adapter actually completed on provider side
    r_unk = ad.refund_simulated("refund:order:3", 50000)
    assert r_unk.outcome == RefundAdapterOutcome.UNKNOWN_OUTCOME
    looked = ad.lookup_refund("refund:order:3")
    assert looked is not None
    assert looked.outcome == RefundAdapterOutcome.SUCCEEDED
