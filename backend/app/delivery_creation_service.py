"""Durable AhaMove delivery shipment creation, pre-create fee check, and reconciliation."""
from __future__ import annotations

import secrets
from typing import Callable

from fastapi import HTTPException
from sqlalchemy import exists, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .ahamove_client import (
    AhaMoveApiError,
    AhaMoveAuthError,
    AhaMoveClient,
    AhaMoveInvalidResponseError,
    AhaMoveNetworkError,
    AhaMoveTimeoutError,
)
from .ahamove_orders import (
    AhaMoveOrderError,
    AhaMoveOrderService,
    CreateOrderOutcomeKind,
    CreateOrderRequest,
    OrderDetailResult,
    TrackingLookupCandidate,
)
from .ahamove_shipping import (
    AhaMovePaymentMethod,
    AhaMoveShippingService,
    AhaMoveShippingValidationError,
    DeliveryPoint,
    ShippingEstimateRequest,
)
from .config import ProviderMode, Settings
from .delivery_adapter import map_ahamove_status_to_local
from .delivery_models import DeliveryCreationAttempt, Shipment
from .delivery_schemas import ReconcileShipmentOut
from .delivery_tracking_models import TrackingEvent
from .models import Order, utc_now

AhaMoveServiceFactory = Callable[
    [Settings],
    tuple[AhaMoveClient | None, AhaMoveShippingService, AhaMoveOrderService],
]


def _default_ahamove_factory(
    settings: Settings,
) -> tuple[AhaMoveClient, AhaMoveShippingService, AhaMoveOrderService]:
    client = AhaMoveClient(settings)
    return (
        client,
        AhaMoveShippingService(client, settings),
        AhaMoveOrderService(client, settings),
    )


def _narrow_payment_method(raw: str | None) -> AhaMovePaymentMethod:
    if raw == "CASH_BY_RECIPIENT":
        return "CASH_BY_RECIPIENT"
    if raw == "CASH":
        return "CASH"
    if raw == "BALANCE":
        return "BALANCE"
    raise HTTPException(
        409,
        detail={"code": "INVALID_PAYMENT_SNAPSHOT", "message": "Order thiếu provider_payment_method_snapshot hợp lệ"},
    )


class AhaMoveDeliveryCreationService:
    """Orchestrates safe, durable AhaMove Create Order & GET-only reconciliation."""

    def __init__(
        self,
        settings: Settings,
        service_factory: AhaMoveServiceFactory | None = None,
    ) -> None:
        self._settings = settings
        self._factory = service_factory or _default_ahamove_factory

    def _validate_order_eligibility_and_snapshots(self, order: Order | None) -> None:
        if order is None:
            raise HTTPException(404, detail={"code": "ORDER_NOT_FOUND", "message": "Không tìm thấy đơn hàng"})
        if order.status != "READY":
            raise HTTPException(409, detail={"code": "ORDER_NOT_READY", "message": "Chỉ gọi tài xế khi đơn đã READY"})
        if order.shipping_provider != "AhaMove" or order.shipping_environment != self._settings.provider_mode.value:
            raise HTTPException(
                409,
                detail={
                    "code": "PROVIDER_ENVIRONMENT_MISMATCH",
                    "message": "Đơn hàng không thuộc môi trường AhaMove hiện tại hoặc là đơn legacy",
                },
            )
        required_strs = (
            ("pickup_name_snapshot", order.pickup_name_snapshot),
            ("pickup_phone_snapshot", order.pickup_phone_snapshot),
            ("pickup_address_snapshot", order.pickup_address_snapshot),
            ("shipping_service_id", order.shipping_service_id),
            ("provider_payment_method_snapshot", order.provider_payment_method_snapshot),
            ("quote_id", order.quote_id),
            ("customer_name", order.customer_name),
            ("phone", order.phone),
            ("address", order.address),
        )
        for field_name, val in required_strs:
            if not isinstance(val, str) or not val.strip():
                raise HTTPException(
                    422,
                    detail={"code": "MISSING_SHIPPING_SNAPSHOT", "message": f"Thiếu snapshot bắt buộc: {field_name}"},
                )
        if order.cod_amount_snapshot is None or order.item_value_snapshot is None:
            raise HTTPException(
                422,
                detail={"code": "MISSING_SHIPPING_SNAPSHOT", "message": "Thiếu cod_amount_snapshot hoặc item_value_snapshot"},
            )
        if (order.delivery_lat is None) != (order.delivery_lng is None):
            raise HTTPException(422, detail={"code": "INVALID_DELIVERY_COORDS", "message": "Tọa độ giao hàng không hợp lệ"})
        if (order.pickup_lat_snapshot is None) != (order.pickup_lng_snapshot is None):
            raise HTTPException(422, detail={"code": "INVALID_PICKUP_COORDS", "message": "Tọa độ lấy hàng không hợp lệ"})

        net_goods = order.subtotal - order.discount
        if order.total != net_goods + order.shipping_fee:
            raise HTTPException(409, detail={"code": "FINANCIAL_SNAPSHOT_MISMATCH", "message": "Tổng tiền đơn hàng không nhất quán"})
        if order.payment_method == "COD":
            if order.provider_payment_method_snapshot != "CASH_BY_RECIPIENT" or order.cod_amount_snapshot != net_goods:
                raise HTTPException(409, detail={"code": "COD_SNAPSHOT_MISMATCH", "message": "Snapshot COD không khớp chính sách"})
        elif order.payment_method == "MOCK_PREPAID":
            if order.provider_payment_method_snapshot != "CASH" or order.cod_amount_snapshot != 0:
                raise HTTPException(409, detail={"code": "COD_SNAPSHOT_MISMATCH", "message": "Snapshot MOCK_PREPAID không khớp chính sách"})

    def _build_estimate_and_create_requests(
        self,
        order: Order,
        tracking_reference: str,
        delivery_note: str,
    ) -> tuple[ShippingEstimateRequest, CreateOrderRequest]:
        pickup = DeliveryPoint(
            address=order.pickup_address_snapshot or "",
            name=order.pickup_name_snapshot or "",
            mobile=order.pickup_phone_snapshot or "",
            lat=order.pickup_lat_snapshot,
            lng=order.pickup_lng_snapshot,
        )
        dropoff = DeliveryPoint(
            address=order.address,
            name=order.customer_name,
            mobile=order.phone,
            lat=order.delivery_lat,
            lng=order.delivery_lng,
        )
        pm = _narrow_payment_method(order.provider_payment_method_snapshot)
        cod_val = order.cod_amount_snapshot or 0
        item_val = order.item_value_snapshot or 0

        est_req = ShippingEstimateRequest(
            pickup=pickup,
            dropoff=dropoff,
            service_id=order.shipping_service_id,
            payment_method=pm,
            cod_amount=cod_val if cod_val > 0 else None,
            item_value=item_val if item_val > 0 else None,
        )
        create_req = CreateOrderRequest(
            pickup=pickup,
            dropoff=dropoff,
            service_id=order.shipping_service_id or "",
            payment_method=pm,
            tracking_number=tracking_reference,
            cod_amount=cod_val,
            item_value=item_val,
            delivery_note=delivery_note.strip(),
        )
        return est_req, create_req

    def _claim_durable_attempt(
        self,
        db: Session,
        order: Order,
        delivery_note: str,
    ) -> DeliveryCreationAttempt:
        existing_attempt = db.scalar(
            select(DeliveryCreationAttempt).where(DeliveryCreationAttempt.order_id == order.id)
        )
        if existing_attempt is not None:
            if existing_attempt.state in ("PREPARING", "CREATING"):
                raise HTTPException(
                    409,
                    detail={
                        "code": "SHIPMENT_CREATION_IN_PROGRESS",
                        "message": "Đơn hàng đang trong quá trình tạo vận đơn",
                        "tracking_reference": existing_attempt.tracking_reference,
                    },
                )
            if existing_attempt.state in ("UNKNOWN_OUTCOME", "RECONCILIATION_CONFLICT", "CREATED", "CREATED_METADATA_INCOMPLETE"):
                raise HTTPException(
                    409,
                    detail={
                        "code": "RECONCILIATION_REQUIRED",
                        "message": "Vận đơn trước đó chưa xác định hoặc cần đối soát; không được tự tạo lại",
                        "creation_state": existing_attempt.state,
                        "tracking_reference": existing_attempt.tracking_reference,
                        "provider_order_id": existing_attempt.provider_order_id,
                    },
                )
            if existing_attempt.state in ("PRECHECK_FAILED", "REJECTED"):
                upd = (
                    update(DeliveryCreationAttempt)
                    .where(
                        DeliveryCreationAttempt.id == existing_attempt.id,
                        DeliveryCreationAttempt.state.in_(("PRECHECK_FAILED", "REJECTED")),
                    )
                    .values(
                        state="PREPARING",
                        delivery_note=delivery_note.strip(),
                        error_code=None,
                        updated_at=utc_now(),
                    )
                )
                res = db.execute(upd)
                if res.rowcount != 1:
                    db.rollback()
                    raise HTTPException(
                        409,
                        detail={"code": "SHIPMENT_CREATION_IN_PROGRESS", "message": "Yêu cầu tạo vận đơn đang được xử lý"},
                    )
                db.commit()
                db.refresh(existing_attempt)
                return existing_attempt

        tracking_ref = f"D2C-{order.id}-{secrets.token_hex(6).upper()}"
        attempt = DeliveryCreationAttempt(
            order_id=order.id,
            tracking_reference=tracking_ref,
            state="PREPARING",
            provider_environment=self._settings.provider_mode.value,
            delivery_note=delivery_note.strip(),
        )
        db.add(attempt)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing_ship = db.scalar(select(Shipment).where(Shipment.order_id == order.id))
            if existing_ship is not None:
                raise _ExistingShipmentSignal(existing_ship) from None
            raise HTTPException(
                409,
                detail={"code": "SHIPMENT_CREATION_IN_PROGRESS", "message": "Yêu cầu tạo vận đơn đồng thời đang được xử lý"},
            ) from None
        db.refresh(attempt)
        return attempt

    def _persist_shipment_from_provider(
        self,
        db: Session,
        order: Order,
        attempt: DeliveryCreationAttempt,
        *,
        provider_order_id: str,
        provider_status: str | None,
        shared_link: str | None,
        provider_fee: int | None,
        supplier_id: str | None,
        supplier_name: str | None,
        dropoff_statuses: tuple[str | None, ...] = (),
        attempt_state: str = "CREATED",
    ) -> Shipment:
        if provider_fee is None:
            fee_recon = "UNKNOWN"
        elif provider_fee == order.shipping_fee:
            fee_recon = "MATCHED"
        else:
            fee_recon = "MISMATCH"

        local_status = map_ahamove_status_to_local(provider_status, dropoff_statuses)
        shipment = db.scalar(select(Shipment).where(Shipment.order_id == order.id))
        if shipment is not None and shipment.provider_order_id:
            # Shipment already persisted (e.g. concurrent sync/create); do not overwrite newer sync_version state.
            attempt.state = attempt_state
            attempt.provider_order_id = shipment.provider_order_id
            db.commit()
            db.refresh(shipment)
            return shipment
        if shipment is None:
            shipment = Shipment(
                order_id=order.id,
                provider="AhaMove",
                tracking_code=attempt.tracking_reference,
                status=local_status,
                pickup_name=order.pickup_name_snapshot or "",
                pickup_phone=order.pickup_phone_snapshot or "",
                pickup_address=order.pickup_address_snapshot or "",
                recipient_name=order.customer_name,
                recipient_phone=order.phone,
                recipient_address=order.address,
                delivery_note=attempt.delivery_note,
                cod_amount=order.cod_amount_snapshot or 0,
                driver_name=supplier_name,
                driver_phone=None,
                driver_plate=None,
                provider_order_id=provider_order_id,
                provider_tracking_url=shared_link,
                provider_status=provider_status,
                provider_environment=attempt.provider_environment,
                provider_fee_snapshot=provider_fee,
                provider_supplier_id=supplier_id,
                creation_attempt_ref=attempt.tracking_reference,
                fee_reconciliation_status=fee_recon,
                last_provider_update_at=utc_now(),
            )
            db.add(shipment)
            db.flush()
            db.add(
                TrackingEvent(
                    shipment_id=shipment.id,
                    status=local_status,
                    message=f"Đã tạo vận đơn AhaMove ({provider_status or 'UNKNOWN'})",
                )
            )
            from .notification_service import enqueue_shipment_created_outbox
            enqueue_shipment_created_outbox(db, order, shipment.id)

        attempt.state = attempt_state
        attempt.provider_order_id = provider_order_id
        attempt.provider_fee_snapshot = provider_fee
        attempt.fee_reconciliation_status = fee_recon
        attempt.error_code = None

        if local_status in ("DRIVER_ASSIGNED", "AT_PICKUP", "DELIVERING", "DELIVERED"):
            order.status = local_status

        try:
            db.commit()
            db.refresh(shipment)
            return shipment
        except Exception as exc:
            db.rollback()
            # Recovery transaction: preserve provider_order_id and keep attempt locked
            try:
                rec_attempt = db.get(DeliveryCreationAttempt, attempt.id)
                if rec_attempt is not None:
                    rec_attempt.provider_order_id = provider_order_id
                    rec_attempt.state = "UNKNOWN_OUTCOME"
                    rec_attempt.error_code = "POST_CREATE_PERSIST_FAILED"
                    db.commit()
            except Exception:
                db.rollback()
            raise HTTPException(
                500,
                detail={
                    "code": "POST_CREATE_PERSIST_FAILED",
                    "message": "Đã tạo vận đơn trên đối tác nhưng lưu dữ liệu nội bộ thất bại; cần đối soát",
                    "provider_order_id": provider_order_id,
                    "tracking_reference": attempt.tracking_reference,
                },
            ) from exc

    def call_shipper(self, db: Session, order_id: int, delivery_note: str) -> Shipment:
        if self._settings.provider_mode == ProviderMode.AHAMOVE_PRODUCTION:
            raise HTTPException(
                403,
                detail={"code": "PRODUCTION_CREATE_ORDER_DISABLED", "message": "Chưa cho phép tạo vận đơn AhaMove Production"},
            )
        self._settings.validate_ahamove_credentials()

        existing_ship = db.scalar(select(Shipment).where(Shipment.order_id == order_id))
        if existing_ship is not None:
            return existing_ship

        order = db.get(Order, order_id)
        self._validate_order_eligibility_and_snapshots(order)
        assert order is not None

        try:
            attempt = self._claim_durable_attempt(db, order, delivery_note)
        except _ExistingShipmentSignal as sig:
            return sig.shipment

        try:
            est_req, create_req = self._build_estimate_and_create_requests(
                order, attempt.tracking_reference, delivery_note
            )
        except AhaMoveShippingValidationError as exc:
            attempt.state = "PRECHECK_FAILED"
            attempt.error_code = "INVALID_SNAPSHOT_INPUT"
            db.commit()
            raise HTTPException(422, detail={"code": "INVALID_SNAPSHOT_INPUT", "message": str(exc)}) from None

        client, ship_svc, order_svc = self._factory(self._settings)
        try:
            # Step D: Pre-create fee verification OUTSIDE DB write transaction
            try:
                est_res = ship_svc.estimate(est_req)
            except AhaMoveTimeoutError:
                attempt.state = "PRECHECK_FAILED"
                attempt.error_code = "PROVIDER_TIMEOUT"
                db.commit()
                raise HTTPException(504, detail={"code": "PROVIDER_TIMEOUT", "message": "Hết thời gian chờ báo giá lại trước khi tạo vận đơn"}) from None
            except AhaMoveNetworkError:
                attempt.state = "PRECHECK_FAILED"
                attempt.error_code = "PROVIDER_UNAVAILABLE"
                db.commit()
                raise HTTPException(503, detail={"code": "PROVIDER_UNAVAILABLE", "message": "Không thể kết nối đối tác vận chuyển"}) from None
            except AhaMoveAuthError:
                attempt.state = "PRECHECK_FAILED"
                attempt.error_code = "PROVIDER_AUTH_ERROR"
                db.commit()
                raise HTTPException(502, detail={"code": "PROVIDER_AUTH_ERROR", "message": "Lỗi xác thực đối tác vận chuyển"}) from None
            except (AhaMoveInvalidResponseError, AhaMoveApiError) as exc:
                attempt.state = "PRECHECK_FAILED"
                attempt.error_code = "PRECHECK_ESTIMATE_FAILED"
                db.commit()
                raise HTTPException(502, detail={"code": "PRECHECK_ESTIMATE_FAILED", "message": str(exc)}) from None

            if est_res.total_price is not None and est_res.total_price != est_res.total_fee:
                attempt.state = "PRECHECK_FAILED"
                attempt.error_code = "AMBIGUOUS_ESTIMATE_FEE"
                db.commit()
                raise HTTPException(502, detail={"code": "AMBIGUOUS_ESTIMATE_FEE", "message": "Phí báo giá lại không nhất quán"})

            if est_res.total_fee != order.shipping_fee:
                attempt.state = "PRECHECK_FAILED"
                attempt.error_code = "SHIPPING_FEE_CHANGED"
                db.commit()
                raise HTTPException(
                    409,
                    detail={
                        "code": "SHIPPING_FEE_CHANGED",
                        "message": "Phí vận chuyển hiện tại đã thay đổi so với hóa đơn đã chốt",
                        "original_fee": order.shipping_fee,
                        "current_fee": est_res.total_fee,
                    },
                )

            # Step E & F: Re-verify order eligibility & transition attempt to CREATING before POST
            db.expire_all()
            fresh_order = db.get(Order, order_id)
            if fresh_order is None or fresh_order.status != "READY":
                attempt.state = "PRECHECK_FAILED"
                attempt.error_code = "ORDER_NO_LONGER_READY"
                db.commit()
                raise HTTPException(
                    409,
                    detail={"code": "ORDER_NO_LONGER_READY", "message": "Trạng thái đơn hàng đã thay đổi, không thể tạo vận đơn"},
                )

            upd_creating = (
                update(DeliveryCreationAttempt)
                .where(
                    DeliveryCreationAttempt.id == attempt.id,
                    DeliveryCreationAttempt.state == "PREPARING",
                    exists(select(Order.id).where(Order.id == order_id, Order.status == "READY")),
                )
                .values(state="CREATING", updated_at=utc_now())
            )
            if db.execute(upd_creating).rowcount != 1:
                db.rollback()
                db.expire_all()
                recheck_order = db.get(Order, order_id)
                if recheck_order is None or recheck_order.status != "READY":
                    recheck_att = db.get(DeliveryCreationAttempt, attempt.id)
                    if recheck_att is not None and recheck_att.state == "PREPARING":
                        recheck_att.state = "PRECHECK_FAILED"
                        recheck_att.error_code = "ORDER_NO_LONGER_READY"
                        db.commit()
                    raise HTTPException(
                        409,
                        detail={"code": "ORDER_NO_LONGER_READY", "message": "Trạng thái đơn hàng đã thay đổi, không thể tạo vận đơn"},
                    )
                raise HTTPException(409, detail={"code": "SHIPMENT_CREATION_IN_PROGRESS", "message": "Yêu cầu đang được xử lý"})
            db.commit()
            db.refresh(attempt)

            # Step G: Call Create Order OUTSIDE DB write transaction
            try:
                create_res = order_svc.create_order(create_req)
            except AhaMoveOrderError as exc:
                if exc.outcome == CreateOrderOutcomeKind.REJECTED:
                    attempt.state = "REJECTED"
                    attempt.error_code = exc.error_code or "PROVIDER_REJECTED"
                    db.commit()
                    raise HTTPException(
                        422 if exc.status_code in (400, 422) else (exc.status_code or 422),
                        detail={"code": attempt.error_code, "message": str(exc)},
                    ) from None

                attempt.state = "UNKNOWN_OUTCOME"
                attempt.error_code = exc.error_code or "CREATE_ORDER_UNKNOWN_OUTCOME"
                db.commit()
                raise HTTPException(
                    409 if exc.outcome == CreateOrderOutcomeKind.DUPLICATE_OR_CONFLICT else 502,
                    detail={
                        "code": attempt.error_code,
                        "message": str(exc),
                        "creation_state": attempt.state,
                        "tracking_reference": attempt.tracking_reference,
                    },
                ) from None
            except Exception:
                attempt.state = "UNKNOWN_OUTCOME"
                attempt.error_code = "UNEXPECTED_CREATE_ERROR"
                db.commit()
                raise HTTPException(
                    502,
                    detail={
                        "code": "UNEXPECTED_CREATE_ERROR",
                        "message": "Lỗi không xác định khi tạo vận đơn; cần đối soát",
                        "creation_state": attempt.state,
                        "tracking_reference": attempt.tracking_reference,
                    },
                ) from None

            assert create_res.provider_order_id is not None
            return self._persist_shipment_from_provider(
                db,
                fresh_order,
                attempt,
                provider_order_id=create_res.provider_order_id,
                provider_status=create_res.provider_status,
                shared_link=create_res.shared_link,
                provider_fee=create_res.financial.total_fee,
                supplier_id=create_res.driver.supplier_id,
                supplier_name=create_res.driver.supplier_name,
                attempt_state=create_res.outcome.value,
            )
        finally:
            if client is not None:
                client.close()

    @staticmethod
    def _normalize_phone_digits(phone: str | None) -> str:
        if not phone:
            return ""
        digits = "".join(ch for ch in phone if ch.isdigit())
        if digits.startswith("84") and len(digits) == 11:
            return "0" + digits[2:]
        return digits

    def _verify_reconciliation_candidate(
        self,
        order: Order,
        attempt: DeliveryCreationAttempt,
        cand: TrackingLookupCandidate,
    ) -> tuple[str, str]:
        """Validate candidate metadata against immutable Order snapshots & durable attempt.

        Returns ``(verdict, reason_code)`` where ``verdict`` is one of
        ``MATCHED``, ``MISMATCH``, or ``INSUFFICIENT_EVIDENCE``.
        """
        if cand.tracking_number_matched is False:
            return "MISMATCH", "TRACKING_REFERENCE_MISMATCH"
        if cand.tracking_number_matched is not True:
            return "INSUFFICIENT_EVIDENCE", "MISSING_TRACKING_REFERENCE_IN_CANDIDATE"
        if attempt.provider_order_id and cand.provider_order_id != attempt.provider_order_id:
            return "MISMATCH", "PROVIDER_ORDER_ID_CONFLICT"

        corroborated = 0
        if cand.service_id is not None:
            if cand.service_id != order.shipping_service_id:
                return "MISMATCH", "SERVICE_ID_MISMATCH"
            corroborated += 1
        if cand.financial.payment_method is not None:
            if cand.financial.payment_method != order.provider_payment_method_snapshot:
                return "MISMATCH", "PAYMENT_METHOD_MISMATCH"
            corroborated += 1
        if cand.financial.cod is not None:
            if cand.financial.cod != (order.cod_amount_snapshot or 0):
                return "MISMATCH", "COD_AMOUNT_MISMATCH"
            corroborated += 1
        if cand.financial.item_value is not None:
            if cand.financial.item_value != (order.item_value_snapshot or 0):
                return "MISMATCH", "ITEM_VALUE_MISMATCH"
            corroborated += 1
        if cand.pickup_mobile is not None:
            if self._normalize_phone_digits(cand.pickup_mobile) != self._normalize_phone_digits(order.pickup_phone_snapshot):
                return "MISMATCH", "PICKUP_PHONE_MISMATCH"
            corroborated += 1
        if cand.dropoff_mobile is not None:
            if self._normalize_phone_digits(cand.dropoff_mobile) != self._normalize_phone_digits(order.phone):
                return "MISMATCH", "DROPOFF_PHONE_MISMATCH"
            corroborated += 1
        if cand.pickup_address is not None:
            if cand.pickup_address.strip().lower() != (order.pickup_address_snapshot or "").strip().lower():
                return "MISMATCH", "PICKUP_ADDRESS_MISMATCH"
            corroborated += 1
        if cand.dropoff_address is not None:
            if cand.dropoff_address.strip().lower() != order.address.strip().lower():
                return "MISMATCH", "DROPOFF_ADDRESS_MISMATCH"
            corroborated += 1

        if corroborated == 0:
            return "INSUFFICIENT_EVIDENCE", "INSUFFICIENT_CORROBORATING_METADATA"
        return "MATCHED", "MATCHED"

    def _verify_reconciliation_detail(
        self,
        order: Order,
        attempt: DeliveryCreationAttempt,
        detail: OrderDetailResult,
    ) -> tuple[str, str]:
        if attempt.provider_order_id and detail.provider_order_id != attempt.provider_order_id:
            return "MISMATCH", "PROVIDER_ORDER_ID_CONFLICT"
        if detail.service_id is not None and detail.service_id != order.shipping_service_id:
            return "MISMATCH", "SERVICE_ID_MISMATCH"
        if detail.financial.payment_method is not None and detail.financial.payment_method != order.provider_payment_method_snapshot:
            return "MISMATCH", "PAYMENT_METHOD_MISMATCH"
        if detail.financial.cod is not None and detail.financial.cod != (order.cod_amount_snapshot or 0):
            return "MISMATCH", "COD_AMOUNT_MISMATCH"
        if detail.financial.item_value is not None and detail.financial.item_value != (order.item_value_snapshot or 0):
            return "MISMATCH", "ITEM_VALUE_MISMATCH"
        return "MATCHED", "MATCHED"

    def reconcile_shipment(self, db: Session, order_id: int) -> ReconcileShipmentOut:
        if self._settings.provider_mode == ProviderMode.AHAMOVE_PRODUCTION:
            raise HTTPException(403, detail={"code": "PRODUCTION_DISABLED", "message": "Production bị tắt"})
        self._settings.validate_ahamove_credentials()

        order = db.get(Order, order_id)
        if order is None:
            raise HTTPException(404, detail={"code": "ORDER_NOT_FOUND", "message": "Không tìm thấy đơn hàng"})

        attempt = db.scalar(select(DeliveryCreationAttempt).where(DeliveryCreationAttempt.order_id == order_id))
        if attempt is None:
            raise HTTPException(404, detail={"code": "ATTEMPT_NOT_FOUND", "message": "Chưa có yêu cầu tạo vận đơn để đối soát"})

        existing_ship = db.scalar(select(Shipment).where(Shipment.order_id == order_id))
        if existing_ship is not None:
            return ReconcileShipmentOut(
                order_id=order_id,
                creation_state=attempt.state,
                tracking_reference=attempt.tracking_reference,
                provider_order_id=existing_ship.provider_order_id,
                provider_status=existing_ship.provider_status,
                reconciled=True,
                message="Vận đơn đã được đối soát trước đó",
                shipment=existing_ship,
            )

        client, _, order_svc = self._factory(self._settings)
        try:
            if attempt.provider_order_id:
                try:
                    detail: OrderDetailResult = order_svc.get_order_detail(attempt.provider_order_id)
                except (AhaMoveApiError, AhaMoveTimeoutError, AhaMoveNetworkError, AhaMoveAuthError, AhaMoveInvalidResponseError) as exc:
                    raise HTTPException(502, detail={"code": "RECONCILIATION_LOOKUP_FAILED", "message": str(exc)}) from None

                verdict, reason = self._verify_reconciliation_detail(order, attempt, detail)
                if verdict == "MISMATCH":
                    attempt.state = "RECONCILIATION_CONFLICT"
                    attempt.error_code = reason
                    db.commit()
                    return ReconcileShipmentOut(
                        order_id=order_id,
                        creation_state=attempt.state,
                        tracking_reference=attempt.tracking_reference,
                        provider_order_id=attempt.provider_order_id,
                        reconciled=False,
                        message=f"Dữ liệu chi tiết đối tác mâu thuẫn ({reason}); cần kiểm tra thủ công",
                    )

                shipment = self._persist_shipment_from_provider(
                    db,
                    order,
                    attempt,
                    provider_order_id=detail.provider_order_id,
                    provider_status=detail.provider_status,
                    shared_link=detail.shared_link,
                    provider_fee=detail.financial.total_fee,
                    supplier_id=detail.driver.supplier_id,
                    supplier_name=detail.driver.supplier_name,
                    dropoff_statuses=detail.dropoff_statuses,
                    attempt_state="CREATED",
                )
                return ReconcileShipmentOut(
                    order_id=order_id,
                    creation_state=attempt.state,
                    tracking_reference=attempt.tracking_reference,
                    provider_order_id=shipment.provider_order_id,
                    provider_status=shipment.provider_status,
                    reconciled=True,
                    message="Đã đối soát thành công theo provider_order_id",
                    shipment=shipment,
                )

            try:
                lookup = order_svc.lookup_by_tracking_number(attempt.tracking_reference)
            except (AhaMoveApiError, AhaMoveTimeoutError, AhaMoveNetworkError, AhaMoveAuthError, AhaMoveInvalidResponseError) as exc:
                raise HTTPException(502, detail={"code": "RECONCILIATION_LOOKUP_FAILED", "message": str(exc)}) from None

            if lookup.not_found_404 or not lookup.found:
                return ReconcileShipmentOut(
                    order_id=order_id,
                    creation_state=attempt.state,
                    tracking_reference=attempt.tracking_reference,
                    reconciled=False,
                    message="Chưa tìm thấy vận đơn trên đối tác; không tự tạo lại",
                )

            if len(lookup.candidates) > 1:
                attempt.state = "RECONCILIATION_CONFLICT"
                attempt.error_code = "MULTIPLE_PROVIDER_ORDERS_FOUND"
                db.commit()
                return ReconcileShipmentOut(
                    order_id=order_id,
                    creation_state=attempt.state,
                    tracking_reference=attempt.tracking_reference,
                    reconciled=False,
                    message="Tìm thấy nhiều hơn một vận đơn cùng mã tham chiếu; cần đối soát thủ công",
                )

            cand: TrackingLookupCandidate = lookup.candidates[0]
            verdict, reason = self._verify_reconciliation_candidate(order, attempt, cand)
            if verdict == "MISMATCH":
                attempt.state = "RECONCILIATION_CONFLICT"
                attempt.error_code = reason
                db.commit()
                return ReconcileShipmentOut(
                    order_id=order_id,
                    creation_state=attempt.state,
                    tracking_reference=attempt.tracking_reference,
                    reconciled=False,
                    message=f"Ứng viên đối tác không khớp ({reason}); không tự liên kết",
                )
            if verdict == "INSUFFICIENT_EVIDENCE":
                return ReconcileShipmentOut(
                    order_id=order_id,
                    creation_state=attempt.state,
                    tracking_reference=attempt.tracking_reference,
                    reconciled=False,
                    message=f"Thiếu bằng chứng đối chiếu ({reason}); giữ trạng thái chờ đối soát",
                )

            shipment = self._persist_shipment_from_provider(
                db,
                order,
                attempt,
                provider_order_id=cand.provider_order_id,
                provider_status=cand.provider_status,
                shared_link=cand.shared_link,
                provider_fee=cand.financial.total_fee,
                supplier_id=cand.driver.supplier_id,
                supplier_name=cand.driver.supplier_name,
                attempt_state="CREATED",
            )
            return ReconcileShipmentOut(
                order_id=order_id,
                creation_state=attempt.state,
                tracking_reference=attempt.tracking_reference,
                provider_order_id=shipment.provider_order_id,
                provider_status=shipment.provider_status,
                reconciled=True,
                message="Đã đối soát thành công theo tracking_reference",
                shipment=shipment,
            )
        finally:
            if client is not None:
                client.close()


class _ExistingShipmentSignal(Exception):
    def __init__(self, shipment: Shipment) -> None:
        self.shipment = shipment
        super().__init__("Existing shipment found")
