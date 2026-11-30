"""Shipping quotation service and thread-safe in-memory Quote Store.

Manages AhaMove shipping fee estimation and short-lived server-side quote
validation/consumption for Checkout.

Limitations (single-worker in-memory design):
- Quotes are lost on backend restart.
- Quotes are not shared across multiple worker processes.
- `customer_id` is client-supplied (full auth is not yet implemented).
"""
from __future__ import annotations

import math
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Literal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .ahamove_client import AhaMoveClient, AhaMoveInvalidResponseError
from .ahamove_shipping import (
    AhaMovePaymentMethod,
    AhaMoveShippingService,
    AhaMoveShippingValidationError,
    DeliveryPoint,
    ShippingEstimateRequest,
)
from .config import AhaMoveConfigError, ProviderMode, Settings
from .schemas import OrderItemIn
from .services import (
    SHIPPING_FEES,
    compute_cart_fingerprint,
    compute_order_items_and_discount,
    compute_pricing_fingerprint,
    resolve_provider_payment_policy,
)

DEFAULT_QUOTE_TTL_SECONDS = 300.0
MAX_QUOTE_STORE_SIZE = 1000


class QuoteError(Exception):
    """Base error for shipping quote store and validation."""

    def __init__(self, code: str, message: str, status_code: int = 409) -> None:
        self.code = code
        self.status_code = status_code
        super().__init__(message)


class QuoteNotFoundError(QuoteError):
    def __init__(self) -> None:
        super().__init__("QUOTE_NOT_FOUND", "Báo giá vận chuyển không tồn tại", 409)


class QuoteExpiredError(QuoteError):
    def __init__(self) -> None:
        super().__init__("QUOTE_EXPIRED", "Báo giá vận chuyển đã hết hạn, vui lòng báo giá lại", 409)


class QuoteAlreadyUsedError(QuoteError):
    def __init__(self) -> None:
        super().__init__("QUOTE_ALREADY_USED", "Báo giá vận chuyển đã được sử dụng", 409)


class QuoteMismatchError(QuoteError):
    def __init__(self, message: str = "Thông tin đặt hàng không khớp với báo giá") -> None:
        super().__init__("QUOTE_MISMATCH", message, 409)


class QuoteCapacityError(QuoteError):
    def __init__(self) -> None:
        super().__init__(
            "QUOTE_STORE_BUSY",
            "Hệ thống báo giá đang bận, vui lòng thử lại sau",
            503,
        )


@dataclass
class QuoteRecord:
    quote_id: str
    provider_mode: ProviderMode
    provider: str
    environment: str
    is_mock: bool
    service_id: str
    customer_id: str
    pickup_name: str
    pickup_phone: str
    pickup_address: str
    pickup_lat: float | None
    pickup_lng: float | None
    destination_address: str
    destination_lat: float | None
    destination_lng: float | None
    recipient_name: str
    recipient_phone: str
    payment_method: str
    provider_payment_method: str
    cod_amount: int
    item_value: int | None
    subtotal: int
    discount: int
    net_goods_value: int
    customer_total: int
    cart_fingerprint: str
    pricing_fingerprint: str
    shipping_fee: int
    distance_km: float | None
    duration_seconds: int | None
    total_fee: int
    total_price: int | None
    fee_source_field: str
    address_verification_status: str
    created_at_ts: float
    expires_at_ts: float
    quoted_at: datetime
    expires_at: datetime
    state: Literal["ACTIVE", "RESERVED", "CONSUMED"] = "ACTIVE"


class QuoteStore:
    """Thread-safe, bounded, TTL-aware in-memory quote store with reservation protection."""

    def __init__(
        self,
        ttl_seconds: float = DEFAULT_QUOTE_TTL_SECONDS,
        max_size: int = MAX_QUOTE_STORE_SIZE,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._ttl_seconds = ttl_seconds
        self._max_size = max_size
        self._clock = clock or time.time
        self._lock = threading.Lock()
        self._quotes: dict[str, QuoteRecord] = {}

    @property
    def ttl_seconds(self) -> float:
        return self._ttl_seconds

    def now(self) -> float:
        return self._clock()

    def _cleanup_expired_locked(self, now: float) -> None:
        # Never remove an actively RESERVED quote during cleanup
        expired_ids = [
            qid
            for qid, rec in self._quotes.items()
            if rec.state != "RESERVED" and now >= rec.expires_at_ts
        ]
        for qid in expired_ids:
            del self._quotes[qid]

    def _evict_one_non_reserved_locked(self) -> bool:
        for preferred_state in ("CONSUMED", "ACTIVE"):
            for qid, rec in self._quotes.items():
                if rec.state == preferred_state:
                    del self._quotes[qid]
                    return True
        return False

    def put(self, record: QuoteRecord) -> None:
        with self._lock:
            now = self._clock()
            self._cleanup_expired_locked(now)
            while len(self._quotes) >= self._max_size:
                if not self._evict_one_non_reserved_locked():
                    raise QuoteCapacityError()
            self._quotes[record.quote_id] = record

    def reserve(
        self,
        *,
        quote_id: str,
        provider_mode: ProviderMode,
        customer_id: str,
        recipient_name: str,
        recipient_phone: str,
        address: str,
        lat: float | None,
        lng: float | None,
        payment_method: str,
        cart_fingerprint: str,
    ) -> QuoteRecord:
        with self._lock:
            now = self._clock()
            record = self._quotes.get(quote_id)
            if record is None:
                raise QuoteNotFoundError()
            if record.state != "ACTIVE":
                raise QuoteAlreadyUsedError()
            if now >= record.expires_at_ts:
                del self._quotes[quote_id]
                raise QuoteExpiredError()
            if record.provider_mode != provider_mode:
                raise QuoteMismatchError("Báo giá không thuộc môi trường nhà cung cấp hiện tại")
            if record.customer_id != customer_id:
                raise QuoteMismatchError("Báo giá không thuộc khách hàng hiện tại")
            if record.recipient_name != recipient_name:
                raise QuoteMismatchError("Tên người nhận đã thay đổi, vui lòng báo giá lại")
            if record.recipient_phone != recipient_phone:
                raise QuoteMismatchError("Số điện thoại người nhận đã thay đổi, vui lòng báo giá lại")
            if record.destination_address != address:
                raise QuoteMismatchError("Địa chỉ giao hàng đã thay đổi, vui lòng báo giá lại")
            if record.destination_lat != lat or record.destination_lng != lng:
                raise QuoteMismatchError("Tọa độ giao hàng đã thay đổi, vui lòng báo giá lại")
            if record.payment_method != payment_method:
                raise QuoteMismatchError("Phương thức thanh toán đã thay đổi, vui lòng báo giá lại")
            if record.cart_fingerprint != cart_fingerprint:
                raise QuoteMismatchError("Giỏ hàng hoặc voucher đã thay đổi, vui lòng báo giá lại")

            record.state = "RESERVED"
            return record

    def confirm_consumed(self, quote_id: str) -> None:
        with self._lock:
            record = self._quotes.get(quote_id)
            if record is None:
                return
            if record.state == "RESERVED":
                record.state = "CONSUMED"

    def release_reservation(self, quote_id: str) -> None:
        with self._lock:
            record = self._quotes.get(quote_id)
            if record is None or record.state != "RESERVED":
                return
            if self._clock() >= record.expires_at_ts:
                del self._quotes[quote_id]
            else:
                record.state = "ACTIVE"

    def count(self) -> int:
        with self._lock:
            self._cleanup_expired_locked(self._clock())
            return len(self._quotes)


def _validate_pickup_settings(settings: Settings) -> DeliveryPoint:
    if not settings.store_pickup_name or not settings.store_pickup_phone or not settings.store_pickup_address:
        raise AhaMoveConfigError(
            "STORE_PICKUP_NAME, STORE_PICKUP_PHONE, and STORE_PICKUP_ADDRESS are required for shipping quotes"
        )
    if not settings.ahamove_service_group:
        raise AhaMoveConfigError("AHAMOVE_SERVICE_GROUP is required for AhaMove shipping quotes")
    return DeliveryPoint(
        address=settings.store_pickup_address,
        name=settings.store_pickup_name,
        mobile=settings.store_pickup_phone,
        lat=settings.store_pickup_lat,
        lng=settings.store_pickup_lng,
    )


def _compute_verification_status(lat: float | None, lng: float | None) -> str:
    if lat is not None and lng is not None:
        return "COORDINATES_PROVIDED"
    return "ADDRESS_ONLY_UNVERIFIED"


class ShippingQuoteService:
    """Orchestrates shipping estimation across AhaMove or explicit Mock modes."""

    def __init__(
        self,
        settings: Settings,
        quote_store: QuoteStore,
        ahamove_service_factory: Callable[[Settings], tuple[AhaMoveClient | None, AhaMoveShippingService]] | None = None,
    ) -> None:
        self._settings = settings
        self._store = quote_store
        self._factory = ahamove_service_factory

    def create_quote(
        self,
        *,
        db: Session,
        customer_id: str,
        customer_name: str,
        phone: str,
        address: str,
        lat: float | None,
        lng: float | None,
        payment_method: str,
        items: list[OrderItemIn] | None,
        voucher_code: str | None = None,
        zone_id: str | None = None,
    ) -> QuoteRecord:
        mode = self._settings.provider_mode
        now_ts = self._store.now()
        expires_ts = now_ts + self._store.ttl_seconds
        quoted_at = datetime.fromtimestamp(now_ts, tz=timezone.utc)
        expires_at = datetime.fromtimestamp(expires_ts, tz=timezone.utc)
        verification_status = _compute_verification_status(lat, lng)

        clean_cid = customer_id.strip()
        clean_name = customer_name.strip()
        clean_phone = phone.strip()
        clean_addr = address.strip()
        fingerprint = compute_cart_fingerprint(items, voucher_code)

        if mode in (ProviderMode.MOCK_TEST, ProviderMode.MOCK_DEMO):
            chosen_zone = zone_id or "near"
            if chosen_zone not in SHIPPING_FEES:
                raise QuoteError("INVALID_ZONE", "Khu vực giao hàng không hợp lệ", 422)
            fee = SHIPPING_FEES[chosen_zone]
            snapshots, subtotal, discount, voucher = (
                compute_order_items_and_discount(db, items, voucher_code)
                if items
                else ([], 0, 0, None)
            )
            net_goods = max(subtotal - discount, 0)
            provider_pm, cod_val = resolve_provider_payment_policy(payment_method, net_goods)
            item_val = net_goods if items else None
            customer_total = net_goods + fee
            pricing_fp = compute_pricing_fingerprint(
                snapshots=snapshots,
                subtotal=subtotal,
                discount=discount,
                voucher=voucher,
                cod_amount=cod_val,
                item_value=item_val,
                provider_payment_method=provider_pm,
            )
            record = QuoteRecord(
                quote_id=f"q_mock_{secrets.token_urlsafe(12)}",
                provider_mode=mode,
                provider="Mock Delivery",
                environment=mode.value,
                is_mock=True,
                service_id=f"MOCK-{chosen_zone.upper()}",
                customer_id=clean_cid,
                pickup_name=self._settings.store_pickup_name or "Mock Pickup",
                pickup_phone=self._settings.store_pickup_phone or "0900000000",
                pickup_address=self._settings.store_pickup_address or "Mock Store Address",
                pickup_lat=self._settings.store_pickup_lat,
                pickup_lng=self._settings.store_pickup_lng,
                destination_address=clean_addr,
                destination_lat=lat,
                destination_lng=lng,
                recipient_name=clean_name,
                recipient_phone=clean_phone,
                payment_method=payment_method,
                provider_payment_method=provider_pm,
                cod_amount=cod_val,
                item_value=item_val,
                subtotal=subtotal,
                discount=discount,
                net_goods_value=net_goods,
                customer_total=customer_total,
                cart_fingerprint=fingerprint,
                pricing_fingerprint=pricing_fp,
                shipping_fee=fee,
                distance_km=None,
                duration_seconds=None,
                total_fee=fee,
                total_price=fee,
                fee_source_field="SHIPPING_FEES",
                address_verification_status=verification_status,
                created_at_ts=now_ts,
                expires_at_ts=expires_ts,
                quoted_at=quoted_at,
                expires_at=expires_at,
            )
            self._store.put(record)
            return record

        # AHAMOVE_STAGING or AHAMOVE_PRODUCTION
        if not items:
            raise HTTPException(
                422,
                detail={"code": "ITEMS_REQUIRED", "message": "Bắt buộc truyền danh sách món khi báo giá"},
            )
        self._settings.validate_ahamove_credentials()
        pickup = _validate_pickup_settings(self._settings)
        dropoff = DeliveryPoint(
            address=clean_addr,
            name=clean_name,
            mobile=clean_phone,
            lat=lat,
            lng=lng,
        )

        # Server-authoritative item_value and COD estimation from DB items & voucher
        snapshots, subtotal, discount, voucher = compute_order_items_and_discount(db, items, voucher_code)
        net_goods_value = max(subtotal - discount, 0)
        provider_pm, estimate_cod = resolve_provider_payment_policy(payment_method, net_goods_value)
        ahamove_pm: AhaMovePaymentMethod
        if provider_pm == "CASH_BY_RECIPIENT":
            ahamove_pm = "CASH_BY_RECIPIENT"
        elif provider_pm == "BALANCE":
            ahamove_pm = "BALANCE"
        elif provider_pm == "CASH":
            ahamove_pm = "CASH"
        else:
            raise AhaMoveShippingValidationError(f"Unsupported provider payment_method: {provider_pm}")

        est_req = ShippingEstimateRequest(
            pickup=pickup,
            dropoff=dropoff,
            service_group=self._settings.ahamove_service_group,
            payment_method=ahamove_pm,
            cod_amount=estimate_cod if estimate_cod > 0 else None,
            item_value=net_goods_value if net_goods_value > 0 else None,
        )

        # Call external AhaMove API outside QuoteStore lock
        if self._factory is not None:
            client, svc = self._factory(self._settings)
            try:
                est_result = svc.estimate(est_req)
            finally:
                if client is not None:
                    client.close()
        else:
            with AhaMoveClient(self._settings) as client:
                svc = AhaMoveShippingService(client, self._settings)
                est_result = svc.estimate(est_req)

        if est_result.total_price is not None and est_result.total_price != est_result.total_fee:
            raise AhaMoveInvalidResponseError(
                "Ambiguous shipping fee: provider total_fee and total_price differ"
            )

        fee_vnd = est_result.total_fee
        if not isinstance(fee_vnd, int) or isinstance(fee_vnd, bool) or not math.isfinite(fee_vnd) or fee_vnd < 0:
            raise AhaMoveInvalidResponseError("Invalid shipping fee returned by provider")

        customer_total = net_goods_value + fee_vnd
        pricing_fp = compute_pricing_fingerprint(
            snapshots=snapshots,
            subtotal=subtotal,
            discount=discount,
            voucher=voucher,
            cod_amount=estimate_cod,
            item_value=net_goods_value,
            provider_payment_method=provider_pm,
        )

        record = QuoteRecord(
            quote_id=f"q_{secrets.token_urlsafe(18)}",
            provider_mode=mode,
            provider=est_result.provider,
            environment=mode.value,
            is_mock=False,
            service_id=est_result.service_id,
            customer_id=clean_cid,
            pickup_name=pickup.name,
            pickup_phone=pickup.mobile,
            pickup_address=pickup.address,
            pickup_lat=pickup.lat,
            pickup_lng=pickup.lng,
            destination_address=dropoff.address,
            destination_lat=dropoff.lat,
            destination_lng=dropoff.lng,
            recipient_name=dropoff.name,
            recipient_phone=dropoff.mobile,
            payment_method=payment_method,
            provider_payment_method=provider_pm,
            cod_amount=estimate_cod,
            item_value=net_goods_value,
            subtotal=subtotal,
            discount=discount,
            net_goods_value=net_goods_value,
            customer_total=customer_total,
            cart_fingerprint=fingerprint,
            pricing_fingerprint=pricing_fp,
            shipping_fee=fee_vnd,
            distance_km=est_result.distance_km,
            duration_seconds=est_result.duration_seconds,
            total_fee=est_result.total_fee,
            total_price=est_result.total_price,
            fee_source_field=est_result.fee_source_field,
            address_verification_status=verification_status,
            created_at_ts=now_ts,
            expires_at_ts=expires_ts,
            quoted_at=quoted_at,
            expires_at=expires_at,
        )
        self._store.put(record)
        return record
