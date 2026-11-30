"""Durable device registration, atomic transactional outbox hooks, and bounded per-device processor."""
from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import datetime, timedelta
from typing import Callable

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, sessionmaker

from .config import NotificationProviderMode, NotificationSettings
from .firebase_notification_adapter import FirebaseNotificationAdapter
from .models import Order, utc_now
from .notification_adapter import (
    DisabledNotificationAdapter,
    MockDemoNotificationAdapter,
    NotificationAdapter,
    NotificationMessagePayload,
    NotificationSendOutcome,
)
from .notification_models import (
    NotificationDelivery,
    NotificationDevice,
    NotificationInstallationBinding,
    NotificationOutbox,
)
from .notification_schemas import DeviceRegisterIn, DeviceRegisterOut, DeviceUnregisterIn, DeviceUnregisterOut

logger = logging.getLogger(__name__)

DEMO_MERCHANT_ID = "merchant-demo"
CHANNEL_CUSTOMER_UPDATES = "d2c_order_updates"
CHANNEL_MERCHANT_ORDERS = "d2c_merchant_orders"

_EVENT_COPY: dict[str, tuple[str, str]] = {
    "ORDER_CREATED": ("Đơn hàng mới", "Bạn có đơn hàng mới cần xử lý."),
    "ORDER_ACCEPTED": ("Quán đã nhận đơn", "Đơn hàng của bạn đang được chuẩn bị."),
    "ORDER_REJECTED": ("Đơn hàng bị từ chối", "Quán không thể nhận đơn hàng này. Vui lòng kiểm tra chi tiết."),
    "ORDER_READY": ("Đơn hàng đã sẵn sàng", "Món ăn đã chuẩn bị xong và sẵn sàng giao."),
    "SHIPMENT_CREATED": ("Đã tạo vận đơn", "Đơn hàng đang được điều phối tìm tài xế."),
    "DRIVER_ASSIGNED": ("Đã có tài xế nhận đơn", "Tài xế đang di chuyển đến quán lấy hàng."),
    "DRIVER_AT_PICKUP": ("Tài xế đã đến quán", "Tài xế đang nhận đơn hàng tại quán."),
    "SHIPMENT_DELIVERING": ("Đơn hàng đang được giao", "Tài xế đang giao đơn hàng của bạn."),
    "SHIPMENT_DELIVERED": ("Giao hàng thành công", "Đơn hàng đã được giao thành công."),
    "SHIPMENT_CANCELLED": ("Vận đơn đã hủy", "Vận chuyển chưa thành công. Vui lòng kiểm tra trạng thái đơn hàng."),
    "SHIPMENT_RETURNING": ("Đơn hàng đang hoàn về", "Vận đơn đang được hoàn trả về quán."),
    "SHIPMENT_RETURNED": ("Vận đơn đã hoàn về", "Vận đơn đã được hoàn trả về quán."),
    "REFUND_PENDING": ("Đang xử lý hoàn tiền (mô phỏng)", "Yêu cầu hoàn tiền mô phỏng cho đơn hàng đã bị từ chối đang được xử lý."),
    "REFUND_COMPLETED": ("Đã hoàn tiền (mô phỏng)", "Giao dịch hoàn tiền mô phỏng cho đơn hàng đã hoàn tất."),
    "REFUND_FAILED": ("Hoàn tiền chưa thành công", "Yêu cầu hoàn tiền mô phỏng gặp sự cố và cần kiểm tra lại."),
}

_SHIPMENT_STATUS_TO_EVENT: dict[str, str] = {
    "DRIVER_ASSIGNED": "DRIVER_ASSIGNED",
    "AT_PICKUP": "DRIVER_AT_PICKUP",
    "DELIVERING": "SHIPMENT_DELIVERING",
    "DELIVERED": "SHIPMENT_DELIVERED",
    "CANCELLED": "SHIPMENT_CANCELLED",
    "RETURNING": "SHIPMENT_RETURNING",
    "RETURNED": "SHIPMENT_RETURNED",
}


def validate_demo_principal(principal_id: str, principal_role: str) -> None:
    if principal_role == "MERCHANT":
        if principal_id != DEMO_MERCHANT_ID:
            raise HTTPException(
                403,
                detail={"code": "UNAUTHORIZED_MERCHANT_PRINCIPAL", "message": "Chỉ hỗ trợ định danh cửa hàng demo hợp lệ"},
            )
    elif principal_role == "CUSTOMER":
        if principal_id == DEMO_MERCHANT_ID:
            raise HTTPException(
                422,
                detail={"code": "INVALID_CUSTOMER_PRINCIPAL", "message": "Định danh khách hàng không hợp lệ"},
            )


def _begin_immediate_sqlite(db: Session) -> None:
    """Acquire an immediate SQLite write lock to serialize read-compare-write binding transitions."""
    if db.bind is None or db.bind.dialect.name != "sqlite":
        return
    if db.in_transaction():
        db.rollback()
    for attempt in range(8):
        try:
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            return
        except OperationalError as exc:
            db.rollback()
            if "locked" in str(exc).lower() and attempt < 7:
                time.sleep(0.01 * (attempt + 1))
                continue
            raise HTTPException(
                409,
                detail={"code": "DEVICE_BINDING_CONFLICT", "message": "Xung đột cập nhật đăng ký thiết bị, vui lòng thử lại"},
            ) from None


def _get_or_create_installation_binding(
    db: Session, installation_id: str, ts: datetime
) -> NotificationInstallationBinding:
    inst = db.get(NotificationInstallationBinding, installation_id)
    if inst is None:
        inst = NotificationInstallationBinding(
            installation_id=installation_id,
            high_water_version=0,
            active_device_id=None,
            closed_at=None,
            updated_at=ts,
        )
        db.add(inst)
        db.flush()
    return inst


def register_device(
    db: Session,
    data: DeviceRegisterIn,
    settings: NotificationSettings,
    *,
    now: datetime | None = None,
) -> DeviceRegisterOut:
    if not settings.demo_registration_enabled:
        raise HTTPException(
            403,
            detail={"code": "DEMO_REGISTRATION_DISABLED", "message": "Đăng ký thiết bị thông báo chưa được bật"},
        )
    validate_demo_principal(data.principal_id, data.principal_role)
    ts = now or utc_now()

    _begin_immediate_sqlite(db)
    try:
        inst = _get_or_create_installation_binding(db, data.installation_id, ts)

        # 1. Obsolete version (< high-water mark): reject without mutation
        if data.binding_version < inst.high_water_version:
            db.rollback()
            raise HTTPException(
                409,
                detail={"code": "STALE_DEVICE_BINDING", "message": "Phiên đăng ký thiết bị đã cũ"},
            )

        # 2. Equal version (== high-water mark)
        if data.binding_version == inst.high_water_version:
            if inst.active_device_id is None:
                db.rollback()
                raise HTTPException(
                    409,
                    detail={"code": "STALE_DEVICE_BINDING", "message": "Phiên đăng ký thiết bị đã đóng"},
                )
            active_dev = db.get(NotificationDevice, inst.active_device_id)
            if (
                active_dev is not None
                and active_dev.active
                and active_dev.installation_id == data.installation_id
                and active_dev.registration_token == data.registration_token
                and active_dev.principal_id == data.principal_id
                and active_dev.principal_role == data.principal_role
            ):
                active_dev.last_registered_at = ts
                active_dev.updated_at = ts
                db.commit()
                db.refresh(active_dev)
                return DeviceRegisterOut(
                    registration_id=active_dev.id,
                    installation_id=active_dev.installation_id,
                    principal_role=active_dev.principal_role,
                    binding_version=active_dev.binding_version,
                    active=active_dev.active,
                    updated_at=active_dev.updated_at,
                )
            db.rollback()
            raise HTTPException(
                409,
                detail={"code": "DEVICE_BINDING_CONFLICT", "message": "Xung đột phiên đăng ký thiết bị"},
            )

        # 3. Newer version (> high-water mark): check cross-installation active token ownership
        existing_by_token = db.scalar(
            select(NotificationDevice).where(NotificationDevice.registration_token == data.registration_token)
        )
        if (
            existing_by_token is not None
            and existing_by_token.installation_id != data.installation_id
            and existing_by_token.active
        ):
            db.rollback()
            raise HTTPException(
                409,
                detail={"code": "DEVICE_BINDING_CONFLICT", "message": "Token thông báo đang gắn với thiết bị khác"},
            )

        active_for_install = list(
            db.scalars(
                select(NotificationDevice).where(
                    NotificationDevice.installation_id == data.installation_id,
                    NotificationDevice.active.is_(True),
                )
            ).all()
        )
        for dev in active_for_install:
            if existing_by_token is not None and dev.id == existing_by_token.id:
                continue
            dev.active = False
            dev.deactivated_at = ts
            dev.updated_at = ts

        if existing_by_token is not None:
            existing_by_token.installation_id = data.installation_id
            existing_by_token.principal_id = data.principal_id
            existing_by_token.principal_role = data.principal_role
            existing_by_token.platform = data.platform
            existing_by_token.binding_version = data.binding_version
            existing_by_token.active = True
            existing_by_token.deactivated_at = None
            existing_by_token.last_registered_at = ts
            existing_by_token.updated_at = ts
            device = existing_by_token
        else:
            device = NotificationDevice(
                installation_id=data.installation_id,
                registration_token=data.registration_token,
                principal_id=data.principal_id,
                principal_role=data.principal_role,
                platform=data.platform,
                binding_version=data.binding_version,
                active=True,
                created_at=ts,
                updated_at=ts,
                last_registered_at=ts,
                deactivated_at=None,
            )
            db.add(device)
            db.flush()

        inst.high_water_version = data.binding_version
        inst.active_device_id = device.id
        inst.closed_at = None
        inst.updated_at = ts
        db.commit()
        db.refresh(device)
        return DeviceRegisterOut(
            registration_id=device.id,
            installation_id=device.installation_id,
            principal_role=device.principal_role,
            binding_version=device.binding_version,
            active=device.active,
            updated_at=device.updated_at,
        )
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409,
            detail={"code": "DEVICE_BINDING_CONFLICT", "message": "Xung đột đăng ký thiết bị"},
        ) from None


def unregister_device(
    db: Session,
    data: DeviceUnregisterIn,
    settings: NotificationSettings,
    *,
    now: datetime | None = None,
) -> DeviceUnregisterOut:
    if not settings.demo_registration_enabled:
        raise HTTPException(
            403,
            detail={"code": "DEMO_REGISTRATION_DISABLED", "message": "Đăng ký thiết bị thông báo chưa được bật"},
        )
    ts = now or utc_now()

    _begin_immediate_sqlite(db)
    inst = _get_or_create_installation_binding(db, data.installation_id, ts)
    target_ver = data.binding_version if data.binding_version is not None else inst.high_water_version

    # Obsolete unregister cannot deactivate a newer binding
    if target_ver > 0 and target_ver < inst.high_water_version:
        still_active = inst.active_device_id is not None
        db.commit()
        return DeviceUnregisterOut(
            installation_id=data.installation_id,
            deactivated_count=0,
            active=still_active,
            updated_at=ts,
        )

    # Durable logout tombstone: advance high-water mark so delayed register of target_ver is blocked
    if target_ver > inst.high_water_version:
        inst.high_water_version = target_ver

    stmt = select(NotificationDevice).where(
        NotificationDevice.installation_id == data.installation_id,
        NotificationDevice.active.is_(True),
    )
    if data.principal_id is not None:
        stmt = stmt.where(NotificationDevice.principal_id == data.principal_id.strip())
    if data.principal_role is not None:
        stmt = stmt.where(NotificationDevice.principal_role == data.principal_role)
    if data.binding_version is not None:
        stmt = stmt.where(NotificationDevice.binding_version <= data.binding_version)

    targets = list(db.scalars(stmt).all())
    for dev in targets:
        dev.active = False
        dev.deactivated_at = ts
        dev.updated_at = ts
    db.flush()

    remaining_active = db.scalar(
        select(NotificationDevice.id).where(
            NotificationDevice.installation_id == data.installation_id,
            NotificationDevice.active.is_(True),
        )
    )
    inst.active_device_id = remaining_active
    if remaining_active is None:
        inst.closed_at = ts
    inst.updated_at = ts
    db.commit()

    return DeviceUnregisterOut(
        installation_id=data.installation_id,
        deactivated_count=len(targets),
        active=remaining_active is not None,
        updated_at=ts,
    )


def _enqueue_outbox_row(
    db: Session,
    *,
    event_id: str,
    event_type: str,
    order_id: int,
    shipment_id: int | None,
    recipient_id: str,
    recipient_role: str,
    now: datetime,
) -> NotificationOutbox | None:
    if event_type not in _EVENT_COPY:
        return None
    existing = db.scalar(select(NotificationOutbox.id).where(NotificationOutbox.event_id == event_id))
    if existing is not None:
        return None
    title, body = _EVENT_COPY[event_type]
    channel_id = CHANNEL_MERCHANT_ORDERS if recipient_role == "MERCHANT" else CHANNEL_CUSTOMER_UPDATES
    notification_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"d2cfood:{event_id}"))
    data_payload = {
        "schema_version": "1",
        "notification_id": notification_id,
        "event_id": event_id,
        "event_type": event_type,
        "order_id": str(order_id),
        "recipient_role": recipient_role,
        "intended_recipient_id": recipient_id,
        "channel_id": channel_id,
        "title": title,
        "body": body,
    }
    if shipment_id is not None:
        data_payload["shipment_id"] = str(shipment_id)

    row = NotificationOutbox(
        event_id=event_id,
        event_type=event_type,
        order_id=order_id,
        shipment_id=shipment_id,
        recipient_id=recipient_id,
        recipient_role=recipient_role,
        title=title,
        body=body,
        data_payload=json.dumps(data_payload, ensure_ascii=False),
        status="PENDING",
        attempt_count=0,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    return row


def enqueue_order_created_outbox(db: Session, order: Order, *, now: datetime | None = None) -> None:
    ts = now or utc_now()
    _enqueue_outbox_row(
        db,
        event_id=f"order:{order.id}:created",
        event_type="ORDER_CREATED",
        order_id=order.id,
        shipment_id=None,
        recipient_id=DEMO_MERCHANT_ID,
        recipient_role="MERCHANT",
        now=ts,
    )


def enqueue_order_status_outbox(db: Session, order: Order, new_status: str, *, now: datetime | None = None) -> None:
    ts = now or utc_now()
    mapping = {
        "PREPARING": ("ORDER_ACCEPTED", "accepted"),
        "REJECTED": ("ORDER_REJECTED", "rejected"),
        "REFUND_PENDING": ("ORDER_REJECTED", "rejected"),
        "READY": ("ORDER_READY", "ready"),
    }
    entry = mapping.get(new_status)
    if entry is None:
        return
    event_type, suffix = entry
    _enqueue_outbox_row(
        db,
        event_id=f"order:{order.id}:{suffix}",
        event_type=event_type,
        order_id=order.id,
        shipment_id=None,
        recipient_id=order.customer_id,
        recipient_role="CUSTOMER",
        now=ts,
    )


def enqueue_shipment_created_outbox(
    db: Session, order: Order, shipment_id: int, *, now: datetime | None = None
) -> None:
    ts = now or utc_now()
    _enqueue_outbox_row(
        db,
        event_id=f"shipment:{shipment_id}:created",
        event_type="SHIPMENT_CREATED",
        order_id=order.id,
        shipment_id=shipment_id,
        recipient_id=order.customer_id,
        recipient_role="CUSTOMER",
        now=ts,
    )


def enqueue_refund_event_outbox(
    db: Session,
    *,
    order_id: int,
    customer_id: str,
    refund_id: int,
    event_type: str,
    now: datetime | None = None,
) -> None:
    suffix_map = {
        "REFUND_PENDING": "pending",
        "REFUND_COMPLETED": "completed",
        "REFUND_FAILED": "failed",
    }
    suffix = suffix_map.get(event_type)
    if suffix is None:
        return
    ts = now or utc_now()
    _enqueue_outbox_row(
        db,
        event_id=f"refund:{refund_id}:{suffix}",
        event_type=event_type,
        order_id=order_id,
        shipment_id=None,
        recipient_id=customer_id,
        recipient_role="CUSTOMER",
        now=ts,
    )


def enqueue_shipment_transition_outbox(
    db: Session,
    *,
    order_id: int,
    customer_id: str,
    shipment_id: int,
    tracking_event_id: int,
    new_shipment_status: str,
    now: datetime | None = None,
) -> None:
    event_type = _SHIPMENT_STATUS_TO_EVENT.get(new_shipment_status)
    if event_type is None:
        return
    ts = now or utc_now()
    _enqueue_outbox_row(
        db,
        event_id=f"shipment:{shipment_id}:te:{tracking_event_id}:CUSTOMER",
        event_type=event_type,
        order_id=order_id,
        shipment_id=shipment_id,
        recipient_id=customer_id,
        recipient_role="CUSTOMER",
        now=ts,
    )
    if event_type == "SHIPMENT_CANCELLED":
        _enqueue_outbox_row(
            db,
            event_id=f"shipment:{shipment_id}:te:{tracking_event_id}:MERCHANT",
            event_type=event_type,
            order_id=order_id,
            shipment_id=shipment_id,
            recipient_id=DEMO_MERCHANT_ID,
            recipient_role="MERCHANT",
            now=ts,
        )


def build_notification_adapter(settings: NotificationSettings) -> NotificationAdapter:
    if settings.mode == NotificationProviderMode.DISABLED:
        return DisabledNotificationAdapter()
    if settings.mode == NotificationProviderMode.MOCK_DEMO:
        return MockDemoNotificationAdapter()
    if settings.mode == NotificationProviderMode.FIREBASE:
        return FirebaseNotificationAdapter(settings)
    raise RuntimeError(f"Unsupported notification mode without injected adapter: {settings.mode.value}")


class NotificationProcessor:
    """Bounded single-worker outbox & per-device delivery processor (no network calls inside DB tx)."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        settings_provider: Callable[[], NotificationSettings],
        adapter_factory: Callable[[NotificationSettings], NotificationAdapter] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._settings_provider = settings_provider
        self._adapter_factory = adapter_factory or build_notification_adapter
        self._clock = clock or utc_now

    def process_batch(self) -> dict[str, int]:
        settings = self._settings_provider()
        now = self._clock()
        claimed_items: list[tuple[int, int, int, int | None, str, str, str, int, NotificationMessagePayload]] = []
        skipped_disabled = 0
        skipped_no_recipient = 0

        # Phase 1: Short bounded DB transaction to recover leases, materialize deliveries, and claim work.
        with self._session_factory() as db:
            db.execute(
                update(NotificationDelivery)
                .where(
                    NotificationDelivery.status == "PROCESSING",
                    NotificationDelivery.lease_expires_at.is_not(None),
                    NotificationDelivery.lease_expires_at <= now,
                )
                .values(status="RETRY", claim_token=None, next_attempt_at=now, updated_at=now)
            )

            outbox_stmt = (
                select(NotificationOutbox)
                .where(
                    NotificationOutbox.status.in_(("PENDING", "RETRY")),
                    (NotificationOutbox.next_attempt_at.is_(None) | (NotificationOutbox.next_attempt_at <= now)),
                )
                .order_by(NotificationOutbox.id.asc())
                .limit(settings.batch_size)
            )
            outbox_rows = list(db.scalars(outbox_stmt).all())

            if settings.mode == NotificationProviderMode.DISABLED:
                for ob in outbox_rows:
                    ob.status = "SKIPPED_DISABLED"
                    ob.last_error_code = "NOTIFICATION_DISABLED"
                    ob.completed_at = now
                    ob.updated_at = now
                    skipped_disabled += 1
                db.commit()
                return {
                    "selected": len(outbox_rows),
                    "claimed": 0,
                    "sent": 0,
                    "simulated": 0,
                    "retried": 0,
                    "failed": 0,
                    "skipped_disabled": skipped_disabled,
                    "skipped_no_recipient": 0,
                }

            for ob in outbox_rows:
                active_devices = list(
                    db.scalars(
                        select(NotificationDevice).where(
                            NotificationDevice.principal_id == ob.recipient_id,
                            NotificationDevice.principal_role == ob.recipient_role,
                            NotificationDevice.active.is_(True),
                        )
                    ).all()
                )
                existing_deliv_dev_ids = set(
                    db.scalars(
                        select(NotificationDelivery.device_id).where(NotificationDelivery.outbox_id == ob.id)
                    ).all()
                )
                for dev in active_devices:
                    if dev.id not in existing_deliv_dev_ids:
                        db.add(
                            NotificationDelivery(
                                outbox_id=ob.id,
                                device_id=dev.id,
                                target_binding_version=dev.binding_version,
                                status="PENDING",
                                attempt_count=0,
                                created_at=now,
                                updated_at=now,
                            )
                        )
                db.flush()

                deliveries = list(
                    db.scalars(
                        select(NotificationDelivery).where(
                            NotificationDelivery.outbox_id == ob.id,
                            NotificationDelivery.status.in_(("PENDING", "RETRY")),
                            (
                                NotificationDelivery.next_attempt_at.is_(None)
                                | (NotificationDelivery.next_attempt_at <= now)
                            ),
                        )
                    ).all()
                )
                if not deliveries:
                    all_delivs = list(
                        db.scalars(
                            select(NotificationDelivery.status).where(NotificationDelivery.outbox_id == ob.id)
                        ).all()
                    )
                    if not all_delivs:
                        ob.status = "SKIPPED_NO_RECIPIENT"
                        ob.last_error_code = "NO_ACTIVE_DEVICE"
                        ob.completed_at = now
                        ob.updated_at = now
                        skipped_no_recipient += 1
                    continue

                data_dict = json.loads(ob.data_payload)
                channel_id = data_dict.get("channel_id", CHANNEL_CUSTOMER_UPDATES)
                payload = NotificationMessagePayload(
                    notification_id=data_dict["notification_id"],
                    event_id=ob.event_id,
                    event_type=ob.event_type,
                    title=ob.title,
                    body=ob.body,
                    channel_id=channel_id,
                    data={str(k): str(v) for k, v in data_dict.items()},
                )
                lease_until = now + timedelta(seconds=settings.processing_lease_seconds)
                for dlv in deliveries:
                    claim_tok = uuid.uuid4().hex
                    upd = (
                        update(NotificationDelivery)
                        .where(
                            NotificationDelivery.id == dlv.id,
                            NotificationDelivery.status.in_(("PENDING", "RETRY")),
                            (
                                NotificationDelivery.claim_token.is_(None)
                                | (NotificationDelivery.lease_expires_at <= now)
                            ),
                        )
                        .values(
                            status="PROCESSING",
                            claim_token=claim_tok,
                            processing_started_at=now,
                            lease_expires_at=lease_until,
                            updated_at=now,
                        )
                    )
                    if db.execute(upd).rowcount == 1:
                        claimed_items.append(
                            (
                                ob.id,
                                dlv.id,
                                dlv.device_id,
                                dlv.target_binding_version,
                                claim_tok,
                                ob.recipient_id,
                                ob.recipient_role,
                                dlv.attempt_count,
                                payload,
                            )
                        )
            db.commit()

        if not claimed_items:
            return {
                "selected": len(outbox_rows),
                "claimed": 0,
                "sent": 0,
                "simulated": 0,
                "retried": 0,
                "failed": 0,
                "skipped_disabled": skipped_disabled,
                "skipped_no_recipient": skipped_no_recipient,
            }

        adapter = self._adapter_factory(settings)
        counts = {"sent": 0, "simulated": 0, "retried": 0, "failed": 0}
        touched_outbox_ids: set[int] = set()

        # Phase 2 & 3: Revalidate binding, send OUTSIDE DB tx, and commit result via claim_token CAS.
        for ob_id, dlv_id, dev_id, target_ver, claim_tok, exp_pid, exp_role, prev_attempts, base_payload in claimed_items:
            touched_outbox_ids.add(ob_id)
            with self._session_factory() as db:
                dev = db.get(NotificationDevice, dev_id)
                if (
                    dev is None
                    or not dev.active
                    or dev.principal_id != exp_pid
                    or dev.principal_role != exp_role
                    or (target_ver is not None and dev.binding_version != target_ver)
                ):
                    db.execute(
                        update(NotificationDelivery)
                        .where(NotificationDelivery.id == dlv_id, NotificationDelivery.claim_token == claim_tok)
                        .values(
                            status="SKIPPED_UNBOUND",
                            last_error_code="RECIPIENT_BINDING_CHANGED",
                            claim_token=None,
                            completed_at=self._clock(),
                            updated_at=self._clock(),
                        )
                    )
                    db.commit()
                    continue
                token = dev.registration_token
                device_data = dict(base_payload.data)
                device_data["schema_version"] = "2"
                device_data["installation_id"] = dev.installation_id
                device_data["binding_version"] = str(dev.binding_version)
                payload = NotificationMessagePayload(
                    notification_id=base_payload.notification_id,
                    event_id=base_payload.event_id,
                    event_type=base_payload.event_type,
                    title=base_payload.title,
                    body=base_payload.body,
                    channel_id=base_payload.channel_id,
                    data=device_data,
                )

            res = adapter.send(token, payload)
            done_ts = self._clock()

            with self._session_factory() as db:
                next_attempts = prev_attempts + 1
                if res.outcome == NotificationSendOutcome.ACCEPTED:
                    db.execute(
                        update(NotificationDelivery)
                        .where(NotificationDelivery.id == dlv_id, NotificationDelivery.claim_token == claim_tok)
                        .values(
                            status="SENT",
                            attempt_count=next_attempts,
                            provider_message_id=res.provider_message_id,
                            last_error_code=None,
                            claim_token=None,
                            completed_at=done_ts,
                            updated_at=done_ts,
                        )
                    )
                    counts["sent"] += 1
                elif res.outcome == NotificationSendOutcome.SIMULATED:
                    db.execute(
                        update(NotificationDelivery)
                        .where(NotificationDelivery.id == dlv_id, NotificationDelivery.claim_token == claim_tok)
                        .values(
                            status="SIMULATED",
                            attempt_count=next_attempts,
                            provider_message_id=res.provider_message_id,
                            last_error_code=None,
                            claim_token=None,
                            completed_at=done_ts,
                            updated_at=done_ts,
                        )
                    )
                    counts["simulated"] += 1
                elif res.outcome == NotificationSendOutcome.DISABLED:
                    db.execute(
                        update(NotificationDelivery)
                        .where(NotificationDelivery.id == dlv_id, NotificationDelivery.claim_token == claim_tok)
                        .values(
                            status="SKIPPED_DISABLED",
                            last_error_code=res.error_code,
                            claim_token=None,
                            completed_at=done_ts,
                            updated_at=done_ts,
                        )
                    )
                elif res.retryable and next_attempts < settings.max_attempts:
                    delay = min(
                        settings.retry_base_seconds * (2 ** (next_attempts - 1)),
                        settings.retry_max_seconds,
                    )
                    db.execute(
                        update(NotificationDelivery)
                        .where(NotificationDelivery.id == dlv_id, NotificationDelivery.claim_token == claim_tok)
                        .values(
                            status="RETRY",
                            attempt_count=next_attempts,
                            next_attempt_at=done_ts + timedelta(seconds=delay),
                            last_error_code=res.error_code,
                            claim_token=None,
                            updated_at=done_ts,
                        )
                    )
                    counts["retried"] += 1
                else:
                    db.execute(
                        update(NotificationDelivery)
                        .where(NotificationDelivery.id == dlv_id, NotificationDelivery.claim_token == claim_tok)
                        .values(
                            status="FAILED",
                            attempt_count=next_attempts,
                            last_error_code=res.error_code,
                            claim_token=None,
                            completed_at=done_ts,
                            updated_at=done_ts,
                        )
                    )
                    if res.deactivate_token:
                        db.execute(
                            update(NotificationDevice)
                            .where(NotificationDevice.id == dev_id)
                            .values(active=False, deactivated_at=done_ts, updated_at=done_ts)
                        )
                    counts["failed"] += 1
                db.commit()

        # Recompute parent outbox statuses
        with self._session_factory() as db:
            final_ts = self._clock()
            for ob_id in touched_outbox_ids:
                ob = db.get(NotificationOutbox, ob_id)
                if ob is None:
                    continue
                statuses = list(
                    db.scalars(
                        select(NotificationDelivery.status).where(NotificationDelivery.outbox_id == ob_id)
                    ).all()
                )
                if any(s in ("PENDING", "PROCESSING", "RETRY") for s in statuses):
                    ob.status = "RETRY"
                    next_dates = list(
                        db.scalars(
                            select(NotificationDelivery.next_attempt_at).where(
                                NotificationDelivery.outbox_id == ob_id,
                                NotificationDelivery.status == "RETRY",
                                NotificationDelivery.next_attempt_at.is_not(None),
                            )
                        ).all()
                    )
                    ob.next_attempt_at = min(next_dates) if next_dates else final_ts
                elif any(s == "SIMULATED" for s in statuses):
                    ob.status = "SIMULATED"
                    ob.completed_at = final_ts
                elif any(s == "SENT" for s in statuses):
                    ob.status = "SENT"
                    ob.completed_at = final_ts
                elif all(s == "SKIPPED_DISABLED" for s in statuses):
                    ob.status = "SKIPPED_DISABLED"
                    ob.completed_at = final_ts
                else:
                    ob.status = "FAILED"
                    ob.completed_at = final_ts
                ob.updated_at = final_ts
            db.commit()

        return {
            "selected": len(outbox_rows),
            "claimed": len(claimed_items),
            "sent": counts["sent"],
            "simulated": counts["simulated"],
            "retried": counts["retried"],
            "failed": counts["failed"],
            "skipped_disabled": skipped_disabled,
            "skipped_no_recipient": skipped_no_recipient,
        }
