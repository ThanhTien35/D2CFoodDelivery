"""Manual and idempotent AhaMove provider lifecycle synchronization service."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Callable

from fastapi import HTTPException
from sqlalchemy import case, select, update
from sqlalchemy.orm import Session

from .ahamove_client import (
    AhaMoveApiError,
    AhaMoveAuthError,
    AhaMoveInvalidResponseError,
    AhaMoveNetworkError,
    AhaMoveTimeoutError,
)
from .ahamove_orders import OrderDetailResult
from .config import ProviderMode, Settings
from .delivery_adapter import map_ahamove_status_to_local
from .delivery_creation_service import AhaMoveServiceFactory, _default_ahamove_factory
from .delivery_models import Shipment
from .delivery_schemas import ShipmentOut, SyncShipmentOut
from .delivery_tracking_models import TrackingEvent
from .models import Order, utc_now

_ORDER_SYNC_STATUSES = frozenset({"DRIVER_ASSIGNED", "AT_PICKUP", "DELIVERING", "DELIVERED"})
_TERMINAL_ORDER_STATUSES = frozenset({"DELIVERED", "CANCELLED", "REJECTED", "REFUND_PENDING", "REFUNDED"})


class AhaMoveDeliverySyncService:
    """Synchronizes persisted AhaMove Shipment state from GET /v3/orders/{provider_order_id}."""

    def __init__(
        self,
        settings: Settings,
        service_factory: AhaMoveServiceFactory | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._settings = settings
        self._factory = service_factory or _default_ahamove_factory
        self._clock = clock or utc_now

    def sync_shipment(self, db: Session, order_id: int) -> SyncShipmentOut:
        if self._settings.provider_mode == ProviderMode.AHAMOVE_PRODUCTION:
            raise HTTPException(
                403,
                detail={"code": "PRODUCTION_SYNC_DISABLED", "message": "Chưa cho phép đồng bộ AhaMove Production"},
            )
        if self._settings.provider_mode not in (ProviderMode.AHAMOVE_STAGING,):
            raise HTTPException(
                409,
                detail={"code": "SYNC_NOT_APPLICABLE_IN_MOCK", "message": "Chế độ hiện tại không hỗ trợ đồng bộ đối tác"},
            )
        self._settings.validate_ahamove_credentials()

        order = db.get(Order, order_id)
        if order is None:
            raise HTTPException(404, detail={"code": "ORDER_NOT_FOUND", "message": "Không tìm thấy đơn hàng"})

        shipment = db.scalar(select(Shipment).where(Shipment.order_id == order_id))
        if shipment is None:
            raise HTTPException(404, detail={"code": "SHIPMENT_NOT_FOUND", "message": "Đơn hàng chưa có vận đơn"})

        if shipment.provider != "AhaMove":
            raise HTTPException(
                409,
                detail={"code": "SYNC_NOT_APPLICABLE_FOR_MOCK", "message": "Không thể đồng bộ đối tác cho vận đơn nội bộ hoặc không rõ nguồn gốc"},
            )
        if shipment.provider_environment != self._settings.provider_mode.value:
            raise HTTPException(
                409,
                detail={"code": "PROVIDER_ENVIRONMENT_MISMATCH", "message": "Môi trường vận đơn không khớp cấu hình hiện tại"},
            )
        if not shipment.provider_order_id or not shipment.provider_order_id.strip():
            raise HTTPException(
                409,
                detail={"code": "MISSING_PROVIDER_ORDER_ID", "message": "Vận đơn thiếu mã vận đơn đối tác"},
            )

        captured_ship_id = shipment.id
        captured_customer_id = order.customer_id
        captured_prov_id = shipment.provider_order_id.strip()
        captured_tracking = shipment.tracking_code
        captured_sync_version = shipment.sync_version
        captured_req_gen = shipment.sync_requested_generation
        captured_failure_count = shipment.sync_failure_count
        captured_event_time = shipment.provider_event_time
        prev_local_status = shipment.status
        prev_provider_status = shipment.provider_status
        prev_sub_status = shipment.provider_sub_status
        prev_supplier_id = shipment.provider_supplier_id
        prev_driver_name = shipment.driver_name
        prev_driver_phone = shipment.driver_phone
        prev_driver_plate = shipment.driver_plate
        prev_fee_recon = shipment.fee_reconciliation_status
        prev_tracking_url = shipment.provider_tracking_url

        # End any implicit read transaction before outbound HTTP call
        db.commit()

        client, _, order_svc = self._factory(self._settings)
        try:
            detail: OrderDetailResult = order_svc.get_order_detail(captured_prov_id)
        except AhaMoveTimeoutError:
            self._record_transient_failure(db, captured_ship_id, captured_failure_count, "PROVIDER_TIMEOUT")
            raise HTTPException(504, detail={"code": "PROVIDER_TIMEOUT", "message": "Hết thời gian chờ đồng bộ từ AhaMove"}) from None
        except AhaMoveNetworkError:
            self._record_transient_failure(db, captured_ship_id, captured_failure_count, "PROVIDER_UNAVAILABLE")
            raise HTTPException(503, detail={"code": "PROVIDER_UNAVAILABLE", "message": "Không thể kết nối AhaMove"}) from None
        except AhaMoveAuthError:
            self._record_transient_failure(
                db, captured_ship_id, captured_failure_count, "PROVIDER_AUTH_ERROR", force_max_backoff=True
            )
            raise HTTPException(502, detail={"code": "PROVIDER_AUTH_ERROR", "message": "Lỗi xác thực với AhaMove"}) from None
        except (AhaMoveInvalidResponseError, AhaMoveApiError) as exc:
            err_code = "PROVIDER_RATE_LIMITED" if getattr(exc, "status_code", None) == 429 else "PROVIDER_SYNC_FAILED"
            self._record_transient_failure(db, captured_ship_id, captured_failure_count, err_code)
            raise HTTPException(502, detail={"code": err_code, "message": str(exc)}) from None
        finally:
            if client is not None:
                client.close()

        if detail.provider_order_id != captured_prov_id:
            raise HTTPException(
                409,
                detail={"code": "PROVIDER_IDENTITY_MISMATCH", "message": "Mã vận đơn đối tác trả về không khớp"},
            )
        if detail.tracking_number and detail.tracking_number != captured_tracking:
            raise HTTPException(
                409,
                detail={"code": "TRACKING_REFERENCE_MISMATCH", "message": "Mã tham chiếu đối tác không khớp dữ liệu đã lưu"},
            )

        if (
            detail.latest_event_time is not None
            and captured_event_time is not None
            and detail.latest_event_time < captured_event_time
        ):
            raise HTTPException(
                409,
                detail={"code": "STALE_PROVIDER_EVENT", "message": "Phản hồi đối tác cũ hơn trạng thái đã lưu"},
            )

        next_local_status = map_ahamove_status_to_local(
            detail.provider_status,
            detail.dropoff_statuses,
            detail.sub_status,
        )

        # Driver metadata synchronization (handles assignment, partial metadata, and reassignment)
        norm_prov_status = (detail.provider_status or "").strip().upper()
        if norm_prov_status in ("ASSIGNING", "IDLE") or detail.driver.supplier_id_explicit_null:
            next_supplier_id = None
            next_driver_name = None
            next_driver_phone = None
            next_driver_plate = None
        elif detail.driver.supplier_id is not None:
            next_supplier_id = detail.driver.supplier_id
            next_driver_name = detail.driver.supplier_name
            if next_supplier_id != prev_supplier_id:
                next_driver_phone = detail.driver.driver_phone
                next_driver_plate = detail.driver.driver_plate
            else:
                next_driver_phone = detail.driver.driver_phone if detail.driver.driver_phone is not None else prev_driver_phone
                next_driver_plate = detail.driver.driver_plate if detail.driver.driver_plate is not None else prev_driver_plate
        else:
            # Field absent: do not fabricate or clear existing verified driver unless explicit null/ASSIGNING
            next_supplier_id = prev_supplier_id
            next_driver_name = detail.driver.supplier_name if detail.driver.supplier_name is not None else prev_driver_name
            next_driver_phone = prev_driver_phone
            next_driver_plate = prev_driver_plate

        # Financial discrepancy detection (immutable customer total/COD/checkout fee preserved)
        latest_fee = detail.financial.total_fee
        discrepancy_code: str | None = None
        next_fee_recon = prev_fee_recon or "UNKNOWN"
        if latest_fee is not None:
            if latest_fee != order.shipping_fee:
                next_fee_recon = "MISMATCH"
                discrepancy_code = "PROVIDER_FEE_MISMATCH"
            elif prev_fee_recon != "MISMATCH":
                next_fee_recon = "MATCHED"

        if (
            detail.financial.cod is not None
            and order.cod_amount_snapshot is not None
            and detail.financial.cod != order.cod_amount_snapshot
        ):
            discrepancy_code = discrepancy_code or "COD_MISMATCH"
        if (
            detail.financial.payment_method is not None
            and order.provider_payment_method_snapshot is not None
            and detail.financial.payment_method != order.provider_payment_method_snapshot
        ):
            discrepancy_code = discrepancy_code or "PAYMENT_METHOD_MISMATCH"

        status_changed = (
            next_local_status != prev_local_status
            or detail.provider_status != prev_provider_status
            or detail.sub_status != prev_sub_status
        )
        now = self._clock()
        next_event_time = (
            max(captured_event_time, detail.latest_event_time)
            if (captured_event_time is not None and detail.latest_event_time is not None)
            else (detail.latest_event_time or captured_event_time)
        )
        next_eligible_at = now + timedelta(seconds=self._settings.sync_min_interval_seconds)

        # Atomic compare-and-swap update on sync_version; preserve newer pending callback generation
        upd = (
            update(Shipment)
            .where(
                Shipment.id == captured_ship_id,
                Shipment.sync_version == captured_sync_version,
                Shipment.provider_order_id == captured_prov_id,
            )
            .values(
                status=next_local_status,
                provider_status=detail.provider_status,
                provider_sub_status=detail.sub_status,
                provider_tracking_url=detail.shared_link or prev_tracking_url,
                provider_supplier_id=next_supplier_id,
                driver_name=next_driver_name,
                driver_phone=next_driver_phone,
                driver_plate=next_driver_plate,
                latest_provider_fee_snapshot=latest_fee,
                fee_reconciliation_status=next_fee_recon,
                provider_event_time=next_event_time,
                last_provider_update_at=now,
                last_synced_at=now,
                sync_version=captured_sync_version + 1,
                sync_processed_generation=captured_req_gen,
                sync_pending=case((Shipment.sync_requested_generation > captured_req_gen, True), else_=False),
                next_sync_at=next_eligible_at,
                sync_failure_count=0,
                last_sync_error_code=None,
                updated_at=now,
            )
        )
        res = db.execute(upd)
        if res.rowcount != 1:
            db.rollback()
            raise HTTPException(
                409,
                detail={"code": "CONCURRENT_OR_STALE_SYNC", "message": "Vận đơn đã được cập nhật bởi yêu cầu đồng bộ khác"},
            )

        event_created = False
        if status_changed:
            sub_part = f" / {detail.sub_status}" if detail.sub_status else ""
            msg = f"Đồng bộ trạng thái AhaMove: {detail.provider_status or 'UNKNOWN'}{sub_part}"
            te = TrackingEvent(shipment_id=captured_ship_id, status=next_local_status, message=msg)
            db.add(te)
            db.flush()
            from .notification_service import enqueue_shipment_transition_outbox
            enqueue_shipment_transition_outbox(
                db,
                order_id=order_id,
                customer_id=captured_customer_id,
                shipment_id=captured_ship_id,
                tracking_event_id=te.id,
                new_shipment_status=next_local_status,
                now=now,
            )
            event_created = True

        if next_local_status in _ORDER_SYNC_STATUSES:
            db.execute(
                update(Order)
                .where(
                    Order.id == order_id,
                    Order.status.notin_(_TERMINAL_ORDER_STATUSES),
                )
                .values(status=next_local_status, updated_at=now)
            )

        db.commit()
        db.expire_all()
        fresh_ship = db.get(Shipment, captured_ship_id)
        assert fresh_ship is not None
        return SyncShipmentOut(
            order_id=order_id,
            shipment_id=fresh_ship.id,
            provider_order_id=captured_prov_id,
            previous_status=prev_local_status,
            current_status=fresh_ship.status,
            raw_provider_status=fresh_ship.provider_status,
            raw_sub_status=fresh_ship.provider_sub_status,
            changed=status_changed,
            event_created=event_created,
            last_synced_at=now,
            sync_version=fresh_ship.sync_version,
            driver_name=fresh_ship.driver_name,
            driver_phone=fresh_ship.driver_phone,
            driver_plate=fresh_ship.driver_plate,
            provider_supplier_id=fresh_ship.provider_supplier_id,
            fee_reconciliation_status=fresh_ship.fee_reconciliation_status,
            discrepancy_code=discrepancy_code,
            shipment=ShipmentOut.model_validate(fresh_ship),
        )

    def _record_transient_failure(
        self,
        db: Session,
        shipment_id: int,
        prev_failures: int,
        error_code: str,
        *,
        force_max_backoff: bool = False,
    ) -> None:
        now = self._clock()
        next_failures = prev_failures + 1
        if force_max_backoff:
            delay = self._settings.sync_backoff_max_seconds
        else:
            exp = min(prev_failures, 5)
            delay = min(
                self._settings.sync_min_interval_seconds * (2**exp),
                self._settings.sync_backoff_max_seconds,
            )
        next_at = now + timedelta(seconds=delay)
        try:
            db.execute(
                update(Shipment)
                .where(Shipment.id == shipment_id)
                .values(
                    sync_failure_count=next_failures,
                    last_sync_error_code=error_code,
                    next_sync_at=next_at,
                    updated_at=now,
                )
            )
            db.commit()
        except Exception:
            db.rollback()
