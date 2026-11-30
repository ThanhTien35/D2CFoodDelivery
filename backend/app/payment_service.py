"""Durable refund compensation orchestration, voucher restoration, and reconciliation."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Callable
import uuid

from fastapi import HTTPException
from sqlalchemy import exists, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from . import database as database_module
from .delivery_models import DeliveryCreationAttempt, Shipment
from .models import Order, Voucher, utc_now
from .notification_service import enqueue_order_status_outbox, enqueue_refund_event_outbox
from .payment_adapter import MockPaymentAdapter, PaymentAdapter, RefundAdapterOutcome
from .payment_models import PaymentTransaction, RefundTransaction

_ACTIVE_DISPATCH_ATTEMPT_STATES = (
    "PREPARING",
    "CREATING",
    "UNKNOWN_OUTCOME",
    "RECONCILIATION_CONFLICT",
    "CREATED",
    "CREATED_METADATA_INCOMPLETE",
)

_PROCESSING_LEASE_SECONDS = 30.0
_RETRY_BACKOFF_SECONDS = 15.0

_VALID_REFUND_TRANSITIONS: dict[str, set[str]] = {
    "PENDING": {"PROCESSING"},
    "RETRYABLE_FAILURE": {"PROCESSING"},
    "PROCESSING": {"SUCCEEDED", "RETRYABLE_FAILURE", "PERMANENT_FAILURE", "UNKNOWN_OUTCOME"},
    "UNKNOWN_OUTCOME": {"SUCCEEDED", "PERMANENT_FAILURE", "UNKNOWN_OUTCOME"},
    "SUCCEEDED": set(),
    "PERMANENT_FAILURE": set(),
}


def _begin_immediate_sqlite(db: Session) -> None:
    if db.bind is None or db.bind.dialect.name != "sqlite":
        return
    if db.in_transaction():
        db.rollback()
    db.connection().exec_driver_sql("BEGIN IMMEDIATE")


def _restore_voucher_once_in_tx(db: Session, order: Order, now: datetime) -> bool:
    """Restore Voucher.used_count at most once when durable consumption evidence exists."""
    if not order.voucher_code or order.voucher_consumed_at is None or order.voucher_restored_at is not None:
        return False

    voucher = db.get(Voucher, order.voucher_code)
    if voucher is None or voucher.used_count <= 0:
        return False

    mark_order = db.execute(
        update(Order)
        .where(
            Order.id == order.id,
            Order.voucher_code == voucher.code,
            Order.voucher_consumed_at.is_not(None),
            Order.voucher_restored_at.is_(None),
        )
        .values(voucher_restored_at=now)
    )
    if mark_order.rowcount != 1:
        return False

    dec_voucher = db.execute(
        update(Voucher)
        .where(Voucher.code == voucher.code, Voucher.used_count > 0)
        .values(used_count=Voucher.used_count - 1)
    )
    if dec_voucher.rowcount != 1:
        db.execute(
            update(Order).where(Order.id == order.id).values(voucher_restored_at=None)
        )
        return False
    return True


class RefundService:
    """Executes and reconciles simulated refunds outside business DB write locks."""

    def __init__(
        self,
        session_factory: sessionmaker[Session] | None = None,
        adapter: PaymentAdapter | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._adapter = adapter
        self._clock = clock or utc_now

    def _sf(self) -> sessionmaker[Session]:
        return self._session_factory or database_module.SessionLocal

    def _ad(self) -> PaymentAdapter:
        return self._adapter or MockPaymentAdapter(self._sf())

    def execute_refund(self, order_id: int, *, force_retry: bool = False) -> RefundTransaction:
        sf = self._sf()
        now = self._clock()
        claim_token = uuid.uuid4().hex
        idem_key: str
        amount: int
        refund_id: int

        # Step 1: Short atomic claim transaction
        with sf() as db:
            _begin_immediate_sqlite(db)
            ref = db.scalar(select(RefundTransaction).where(RefundTransaction.order_id == order_id))
            if ref is None:
                raise HTTPException(
                    409,
                    detail={"code": "REFUND_NOT_FOUND", "message": "Không tìm thấy yêu cầu hoàn tiền cho đơn hàng"},
                )

            if ref.status == "PROCESSING" and ref.lease_expires_at is not None and ref.lease_expires_at <= now:
                # Never blindly re-execute expired PROCESSING; move to UNKNOWN_OUTCOME for reconciliation
                ref.status = "UNKNOWN_OUTCOME"
                ref.claim_token = None
                ref.last_error_code = "PROCESSING_LEASE_EXPIRED"
                ref.updated_at = now
                db.commit()
                db.refresh(ref)
                return ref

            if ref.status == "SUCCEEDED":
                db.commit()
                return ref
            if ref.status == "PERMANENT_FAILURE":
                db.commit()
                raise HTTPException(
                    409,
                    detail={"code": "REFUND_PERMANENT_FAILURE", "message": "Hoàn tiền thất bại vĩnh viễn, cần xử lý thủ công"},
                )
            if ref.status == "UNKNOWN_OUTCOME":
                db.commit()
                raise HTTPException(
                    409,
                    detail={"code": "REFUND_RECONCILIATION_REQUIRED", "message": "Cần đối soát kết quả hoàn tiền trước khi thử lại"},
                )
            if ref.status == "PROCESSING":
                db.commit()
                raise HTTPException(
                    409,
                    detail={"code": "REFUND_IN_PROGRESS", "message": "Yêu cầu hoàn tiền đang được xử lý"},
                )

            if ref.status == "RETRYABLE_FAILURE" and not force_retry:
                if ref.next_attempt_at is not None and ref.next_attempt_at > now:
                    db.commit()
                    raise HTTPException(
                        409,
                        detail={"code": "REFUND_RETRY_BACKOFF", "message": "Chưa đến thời điểm thử lại hoàn tiền"},
                    )

            pay = db.get(PaymentTransaction, ref.payment_id)
            if pay is None or pay.order_id != order_id or ref.refund_amount != pay.captured_amount:
                db.rollback()
                raise HTTPException(
                    409,
                    detail={"code": "INCONSISTENT_PAYMENT_REFUND", "message": "Dữ liệu thanh toán và hoàn tiền không nhất quán"},
                )

            claimed = db.execute(
                update(RefundTransaction)
                .where(
                    RefundTransaction.id == ref.id,
                    RefundTransaction.status.in_(("PENDING", "RETRYABLE_FAILURE")),
                )
                .values(
                    status="PROCESSING",
                    claim_token=claim_token,
                    attempt_count=RefundTransaction.attempt_count + 1,
                    processing_started_at=now,
                    lease_expires_at=now + timedelta(seconds=_PROCESSING_LEASE_SECONDS),
                    updated_at=now,
                )
            )
            if claimed.rowcount != 1:
                db.rollback()
                raise HTTPException(
                    409,
                    detail={"code": "CONCURRENT_REFUND_CLAIM", "message": "Yêu cầu hoàn tiền đang được xử lý bởi tiến trình khác"},
                )
            db.commit()
            refund_id = ref.id
            idem_key = ref.idempotency_key
            amount = ref.refund_amount

        # Step 2: Independent simulated adapter invocation outside DB lock
        adapter_res = self._ad().refund_simulated(idem_key, amount)

        # Step 3: Short outcome persistence transaction
        return self._persist_outcome(refund_id, claim_token, adapter_res.outcome, adapter_res.provider_refund_id, adapter_res.error_code)

    def _persist_outcome(
        self,
        refund_id: int,
        expected_claim_token: str | None,
        outcome: RefundAdapterOutcome,
        provider_refund_id: str | None,
        error_code: str | None,
        *,
        from_reconcile: bool = False,
    ) -> RefundTransaction:
        sf = self._sf()
        now = self._clock()
        with sf() as db:
            _begin_immediate_sqlite(db)
            ref = db.get(RefundTransaction, refund_id)
            if ref is None:
                raise HTTPException(404, "Không tìm thấy giao dịch hoàn tiền")

            if ref.status == "SUCCEEDED":
                db.commit()
                return ref

            if not from_reconcile:
                if ref.status != "PROCESSING" or ref.claim_token != expected_claim_token:
                    db.commit()
                    return ref
            else:
                if ref.status not in ("UNKNOWN_OUTCOME", "PROCESSING"):
                    db.commit()
                    return ref

            order = db.get(Order, ref.order_id)
            pay = db.get(PaymentTransaction, ref.payment_id)
            if order is None or pay is None:
                raise HTTPException(409, "Không tìm thấy đơn hàng hoặc giao dịch thanh toán")

            if outcome == RefundAdapterOutcome.SUCCEEDED:
                ref.status = "SUCCEEDED"
                ref.provider_refund_id = provider_refund_id
                ref.last_error_code = None
                ref.completed_at = now
                ref.claim_token = None
                ref.lease_expires_at = None
                pay.status = "REFUNDED_SIMULATED"
                pay.updated_at = now
                order.status = "REFUNDED"
                order.updated_at = now
                enqueue_refund_event_outbox(
                    db,
                    order_id=order.id,
                    customer_id=order.customer_id,
                    refund_id=ref.id,
                    event_type="REFUND_COMPLETED",
                    now=now,
                )
            elif outcome == RefundAdapterOutcome.RETRYABLE_FAILURE:
                ref.status = "RETRYABLE_FAILURE"
                ref.last_error_code = error_code or "RETRYABLE_FAILURE"
                ref.next_attempt_at = now + timedelta(seconds=_RETRY_BACKOFF_SECONDS)
                ref.claim_token = None
                ref.lease_expires_at = None
                order.status = "REFUND_PENDING"
            elif outcome == RefundAdapterOutcome.PERMANENT_FAILURE:
                ref.status = "PERMANENT_FAILURE"
                ref.last_error_code = error_code or "PERMANENT_FAILURE"
                ref.claim_token = None
                ref.lease_expires_at = None
                pay.status = "REFUND_FAILED"
                pay.updated_at = now
                order.status = "REFUND_PENDING"
                enqueue_refund_event_outbox(
                    db,
                    order_id=order.id,
                    customer_id=order.customer_id,
                    refund_id=ref.id,
                    event_type="REFUND_FAILED",
                    now=now,
                )
            else:
                ref.status = "UNKNOWN_OUTCOME"
                ref.last_error_code = error_code or "UNKNOWN_OUTCOME"
                ref.claim_token = None
                ref.lease_expires_at = None
                order.status = "REFUND_PENDING"

            ref.updated_at = now
            db.commit()
            db.refresh(ref)
            return ref

    def reconcile_refund(self, order_id: int) -> RefundTransaction:
        sf = self._sf()
        now = self._clock()
        with sf() as db:
            _begin_immediate_sqlite(db)
            ref = db.scalar(select(RefundTransaction).where(RefundTransaction.order_id == order_id))
            if ref is None:
                raise HTTPException(
                    404,
                    detail={"code": "REFUND_NOT_FOUND", "message": "Không tìm thấy giao dịch hoàn tiền"},
                )
            if ref.status == "SUCCEEDED" or ref.status == "PERMANENT_FAILURE":
                db.commit()
                return ref
            if ref.status == "PROCESSING" and (ref.lease_expires_at is None or ref.lease_expires_at > now):
                db.commit()
                raise HTTPException(
                    409,
                    detail={"code": "REFUND_IN_PROGRESS", "message": "Giao dịch hoàn tiền đang được xử lý"},
                )
            if ref.status == "PROCESSING":
                ref.status = "UNKNOWN_OUTCOME"
                ref.claim_token = None
                ref.last_error_code = "PROCESSING_LEASE_EXPIRED"
                ref.updated_at = now
                db.commit()
            else:
                db.commit()
            refund_id = ref.id
            idem_key = ref.idempotency_key

        looked_up = self._ad().lookup_refund(idem_key)
        if looked_up is None or looked_up.outcome == RefundAdapterOutcome.UNKNOWN_OUTCOME:
            return self._persist_outcome(
                refund_id,
                None,
                RefundAdapterOutcome.UNKNOWN_OUTCOME,
                None,
                "RECONCILE_UNRESOLVED",
                from_reconcile=True,
            )
        return self._persist_outcome(
            refund_id,
            None,
            looked_up.outcome,
            looked_up.provider_refund_id,
            looked_up.error_code,
            from_reconcile=True,
        )


def reject_order_with_compensation(
    db: Session,
    order: Order,
    reason: str | None,
    *,
    session_factory: sessionmaker[Session] | None = None,
    adapter: PaymentAdapter | None = None,
) -> Order:
    """Atomically reject a PENDING order, restore verified voucher once, and auto-refund captured MOCK_PREPAID."""
    if not reason or not reason.strip():
        raise HTTPException(422, "Phải nhập lý do từ chối")
    cleaned_reason = reason.strip()

    if order.status != "PENDING":
        raise HTTPException(409, "Chuyển trạng thái không hợp lệ")

    active_attempt = db.scalar(
        select(DeliveryCreationAttempt).where(
            DeliveryCreationAttempt.order_id == order.id,
            DeliveryCreationAttempt.state.in_(_ACTIVE_DISPATCH_ATTEMPT_STATES),
        )
    )
    if active_attempt is not None:
        raise HTTPException(
            409,
            detail={
                "code": "ORDER_LOCKED_FOR_DELIVERY",
                "message": "Đơn hàng đang tạo vận đơn hoặc chờ đối soát, không thể thay đổi trạng thái",
            },
        )
    real_shipment = db.scalar(
        select(Shipment).where(
            Shipment.order_id == order.id,
            (Shipment.provider != "Mock Delivery") | (Shipment.provider_order_id.is_not(None)),
        )
    )
    if real_shipment is not None:
        raise HTTPException(
            409,
            detail={
                "code": "ORDER_LOCKED_FOR_DELIVERY",
                "message": "Đơn hàng đã có vận đơn thực tế, không thể thay đổi trạng thái qua endpoint này",
            },
        )

    is_prepaid = order.payment_method == "MOCK_PREPAID"
    pay: PaymentTransaction | None = None
    if is_prepaid:
        pay = db.scalar(select(PaymentTransaction).where(PaymentTransaction.order_id == order.id))
        if pay is None or pay.status != "PAID_SIMULATED":
            raise HTTPException(
                409,
                detail={
                    "code": "PAYMENT_CAPTURE_NOT_VERIFIED",
                    "message": "Không tìm thấy giao dịch thanh toán hợp lệ cho đơn thanh toán trước",
                },
            )
        existing_ref = db.scalar(select(RefundTransaction).where(RefundTransaction.payment_id == pay.id))
        if existing_ref is not None:
            raise HTTPException(
                409,
                detail={"code": "REFUND_ALREADY_EXISTS", "message": "Đơn hàng đã có yêu cầu hoàn tiền"},
            )

    now = utc_now()
    next_status = "REFUND_PENDING" if is_prepaid else "REJECTED"

    _begin_immediate_sqlite(db)
    no_active_attempt = ~exists(
        select(DeliveryCreationAttempt.id).where(
            DeliveryCreationAttempt.order_id == order.id,
            DeliveryCreationAttempt.state.in_(_ACTIVE_DISPATCH_ATTEMPT_STATES),
        )
    )
    no_real_shipment = ~exists(
        select(Shipment.id).where(
            Shipment.order_id == order.id,
            (Shipment.provider != "Mock Delivery") | (Shipment.provider_order_id.is_not(None)),
        )
    )
    upd_stmt = (
        update(Order)
        .where(
            Order.id == order.id,
            Order.status == "PENDING",
            no_active_attempt,
            no_real_shipment,
        )
        .values(status=next_status, rejection_reason=cleaned_reason, updated_at=now)
    )
    res = db.execute(upd_stmt)
    if res.rowcount != 1:
        db.rollback()
        raise HTTPException(
            409,
            detail={
                "code": "CONCURRENT_STATUS_OR_DISPATCH_CONFLICT",
                "message": "Trạng thái đơn hàng đã thay đổi hoặc đang được xử lý tạo vận đơn",
            },
        )

    _restore_voucher_once_in_tx(db, order, now)
    order.status = next_status
    order.rejection_reason = cleaned_reason
    enqueue_order_status_outbox(db, order, next_status, now=now)

    if is_prepaid and pay is not None:
        pay_row = db.get(PaymentTransaction, pay.id)
        if pay_row is None or pay_row.status != "PAID_SIMULATED":
            db.rollback()
            raise HTTPException(409, detail={"code": "PAYMENT_CAPTURE_NOT_VERIFIED", "message": "Trạng thái thanh toán không hợp lệ"})
        pay_row.status = "REFUND_PENDING"
        pay_row.updated_at = now
        ref = RefundTransaction(
            order_id=order.id,
            payment_id=pay_row.id,
            refund_amount=pay_row.captured_amount,
            status="PENDING",
            idempotency_key=f"refund:order:{order.id}",
            attempt_count=0,
            created_at=now,
            updated_at=now,
        )
        db.add(ref)
        db.flush()
        enqueue_refund_event_outbox(
            db,
            order_id=order.id,
            customer_id=order.customer_id,
            refund_id=ref.id,
            event_type="REFUND_PENDING",
            now=now,
        )

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, detail={"code": "CONCURRENT_STATUS_OR_DISPATCH_CONFLICT", "message": "Xung đột tạo hoàn tiền đồng thời"})

    if is_prepaid:
        sf = session_factory or sessionmaker(bind=db.get_bind(), autoflush=False, expire_on_commit=False)
        try:
            RefundService(sf, adapter).execute_refund(order.id)
        except HTTPException:
            # Rejection remains committed even if adapter/refund fails
            pass

    db.expire_all()
    refreshed = db.get(Order, order.id)
    return refreshed or order
