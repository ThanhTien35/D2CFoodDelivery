from datetime import datetime, timezone
import hashlib
import json
from typing import TYPE_CHECKING
from fastapi import HTTPException
from sqlalchemy import exists, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .config import ProviderMode
from .delivery_models import DeliveryCreationAttempt, Shipment
from .models import Food, FoodSize, FoodTopping, Order, OrderItem, Voucher, utc_now
from .payment_models import PaymentTransaction, RefundTransaction
from .schemas import OrderCreate, OrderItemIn, OrderOut, StatusUpdate

if TYPE_CHECKING:
    from .shipping_quote_service import QuoteRecord

SHIPPING_FEES = {'near': 15000, 'middle': 25000, 'far': 40000}


def shipping_fee(zone_id: str) -> int:
    if zone_id not in SHIPPING_FEES:
        raise HTTPException(422, 'Khu vực giao hàng không hợp lệ')
    return SHIPPING_FEES[zone_id]


def calculate_discount(db: Session, code: str | None, subtotal: int) -> tuple[int, Voucher | None]:
    if not code or not code.strip():
        return 0, None
    normalized = code.strip().upper()
    voucher = db.get(Voucher, normalized)
    if voucher is None:
        raise HTTPException(422, 'Voucher không tồn tại')
    if voucher.expires_at < datetime.now(timezone.utc).replace(tzinfo=None):
        raise HTTPException(422, 'Voucher đã hết hạn')
    if voucher.used_count >= voucher.usage_limit:
        raise HTTPException(422, 'Voucher đã hết lượt')
    if subtotal < voucher.min_subtotal:
        raise HTTPException(422, 'Chưa đạt giá trị đơn tối thiểu')
    if voucher.kind == 'PERCENT':
        discount = subtotal * voucher.value // 100
    elif voucher.kind == 'FIXED':
        discount = voucher.value
    else:
        raise HTTPException(500, 'Loại voucher không hợp lệ')
    if voucher.max_discount is not None:
        discount = min(discount, voucher.max_discount)
    return min(max(discount, 0), subtotal), voucher


def compute_cart_fingerprint(
    items: list[OrderItemIn] | None,
    voucher_code: str | None,
) -> str:
    """Compute canonical server-side SHA256 fingerprint of cart items + voucher."""
    normalized_items = [
        [
            line.food_id,
            line.size_id,
            sorted(line.topping_ids),
            line.note.strip(),
            line.quantity,
        ]
        for line in (items or [])
    ]
    payload = {
        'items': normalized_items,
        'voucher': voucher_code.strip().upper() if voucher_code and voucher_code.strip() else None,
    }
    raw = json.dumps(payload, separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def resolve_provider_payment_policy(payment_method: str, net_goods_value: int) -> tuple[str, int]:
    """Map D2C payment_method to AhaMove payment_method and COD amount."""
    if payment_method == 'COD':
        return 'CASH_BY_RECIPIENT', net_goods_value
    return 'CASH', 0


def compute_pricing_fingerprint(
    *,
    snapshots: list[OrderItem],
    subtotal: int,
    discount: int,
    voucher: Voucher | None,
    cod_amount: int,
    item_value: int | None,
    provider_payment_method: str,
) -> str:
    """Compute canonical SHA256 fingerprint of DB-resolved item/voucher/COD pricing."""
    items_payload = [
        [
            snap.food_id,
            snap.size_id,
            [[t['id'], t['price']] for t in snap.toppings],
            snap.quantity,
            snap.unit_price,
            snap.line_total,
        ]
        for snap in snapshots
    ]
    voucher_payload = (
        [
            voucher.code,
            voucher.kind,
            voucher.value,
            voucher.max_discount,
            voucher.min_subtotal,
        ]
        if voucher is not None
        else None
    )
    payload = {
        'items': items_payload,
        'voucher': voucher_payload,
        'subtotal': subtotal,
        'discount': discount,
        'net_goods_value': max(subtotal - discount, 0),
        'cod_amount': cod_amount,
        'item_value': item_value,
        'provider_payment_method': provider_payment_method,
    }
    raw = json.dumps(payload, separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def compute_order_items_and_discount(
    db: Session,
    items: list[OrderItemIn],
    voucher_code: str | None,
) -> tuple[list[OrderItem], int, int, Voucher | None]:
    """Validate items against DB, build OrderItem snapshots, and compute subtotal/discount."""
    snapshots = []
    subtotal = 0
    for line in items:
        food = db.get(Food, line.food_id)
        if food is None or not food.available:
            raise HTTPException(422, f'Món {line.food_id} không khả dụng')
        size = db.get(FoodSize, line.size_id)
        if size is None or size.food_id != food.id:
            raise HTTPException(422, 'Size không thuộc món đã chọn')
        if len(set(line.topping_ids)) != len(line.topping_ids):
            raise HTTPException(422, 'Topping bị trùng')
        toppings = []
        for topping_id in line.topping_ids:
            topping = db.get(FoodTopping, topping_id)
            if topping is None or topping.food_id != food.id:
                raise HTTPException(422, 'Topping không thuộc món đã chọn')
            toppings.append(topping)
        unit = food.base_price + size.extra_price + sum(t.price for t in toppings)
        line_total = unit * line.quantity
        subtotal += line_total
        snapshots.append(OrderItem(
            food_id=food.id, food_name=food.name, size_id=size.id,
            size_name=size.name,
            toppings=[{'id': t.id, 'name': t.name, 'price': t.price} for t in toppings],
            note=line.note.strip(), quantity=line.quantity,
            unit_price=unit, line_total=line_total,
        ))
    discount, voucher = calculate_discount(db, voucher_code, subtotal)
    return snapshots, subtotal, discount, voucher


def create_order(
    db: Session,
    data: OrderCreate,
    *,
    provider_mode: ProviderMode,
    quote: 'QuoteRecord | None' = None,
    on_committed: object = None,
) -> Order:
    """Persist a new order inside a single transaction.

    ``provider_mode`` is mandatory (no implicit Mock default).
    If ``on_committed`` callable is provided, it is invoked immediately after
    ``db.commit()`` succeeds and BEFORE ``db.refresh(order)`` so a post-commit
    refresh/serialization failure can never release a consumed quote.
    """
    snapshots, subtotal, discount, voucher = compute_order_items_and_discount(
        db, data.items, data.voucher_code
    )

    net_goods_value = max(subtotal - discount, 0)
    is_ahamove = provider_mode in (ProviderMode.AHAMOVE_STAGING, ProviderMode.AHAMOVE_PRODUCTION)
    if is_ahamove and quote is None:
        raise HTTPException(422, detail={'code': 'QUOTE_REQUIRED', 'message': 'Yêu cầu quote_id hợp lệ khi đặt đơn'})

    if quote is not None:
        fee = quote.shipping_fee
        zone_value = data.zone_id or ''
        expected_provider_pm, expected_cod = resolve_provider_payment_policy(
            data.payment_method, net_goods_value
        )
        expected_item_val = net_goods_value if (not quote.is_mock or data.items) else None
        current_fp = compute_pricing_fingerprint(
            snapshots=snapshots,
            subtotal=subtotal,
            discount=discount,
            voucher=voucher,
            cod_amount=expected_cod,
            item_value=expected_item_val,
            provider_payment_method=expected_provider_pm,
        )
        total = net_goods_value + fee
        if (
            subtotal != quote.subtotal
            or discount != quote.discount
            or net_goods_value != quote.net_goods_value
            or total != quote.customer_total
            or current_fp != quote.pricing_fingerprint
        ):
            raise HTTPException(
                409,
                detail={
                    'code': 'QUOTE_PRICE_CHANGED',
                    'message': 'Giá đơn hàng đã thay đổi. Vui lòng cập nhật báo giá trước khi đặt hàng.',
                },
            )
        cod_snapshot = quote.cod_amount
        provider_pm_snapshot = quote.provider_payment_method
        item_val_snapshot = quote.item_value
    elif data.zone_id is not None:
        fee = shipping_fee(data.zone_id)
        zone_value = data.zone_id
        total = net_goods_value + fee
        cod_snapshot = total if data.payment_method == 'COD' else 0
        provider_pm_snapshot = None
        item_val_snapshot = None
    else:
        raise HTTPException(422, detail={'code': 'SHIPPING_REQUIRED', 'message': 'Thiếu quote_id hoặc zone_id'})

    order = Order(
        customer_id=data.customer_id.strip(), customer_name=data.customer_name.strip(),
        phone=data.phone, address=data.address.strip(), zone_id=zone_value,
        payment_method=data.payment_method, status='PENDING',
        subtotal=subtotal, discount=discount, shipping_fee=fee,
        total=total,
        voucher_code=voucher.code if voucher else None,
        shipping_provider=quote.provider if quote else 'Mock Delivery',
        shipping_environment=quote.environment if quote else provider_mode.value,
        quote_id=quote.quote_id if quote else None,
        shipping_service_id=quote.service_id if quote else (f'MOCK-{zone_value.upper()}' if zone_value else None),
        delivery_lat=quote.destination_lat if quote else data.lat,
        delivery_lng=quote.destination_lng if quote else data.lng,
        delivery_distance_km=quote.distance_km if quote else None,
        pickup_name_snapshot=quote.pickup_name if quote else None,
        pickup_phone_snapshot=quote.pickup_phone if quote else None,
        pickup_address_snapshot=quote.pickup_address if quote else None,
        pickup_lat_snapshot=quote.pickup_lat if quote else None,
        pickup_lng_snapshot=quote.pickup_lng if quote else None,
        cod_amount_snapshot=cod_snapshot,
        provider_payment_method_snapshot=provider_pm_snapshot,
        item_value_snapshot=item_val_snapshot,
        items=snapshots,
    )

    committed = False
    try:
        now = utc_now()
        if voucher is not None:
            upd = (
                update(Voucher)
                .where(Voucher.code == voucher.code, Voucher.used_count < Voucher.usage_limit)
                .values(used_count=Voucher.used_count + 1)
            )
            res = db.execute(upd)
            if res.rowcount != 1:
                db.rollback()
                raise HTTPException(422, 'Voucher đã hết lượt')
            order.voucher_consumed_at = now
        db.add(order)
        db.flush()
        if order.payment_method == 'MOCK_PREPAID':
            db.add(
                PaymentTransaction(
                    order_id=order.id,
                    method='MOCK_PREPAID',
                    provider='MOCK_PAYMENT',
                    is_simulated=True,
                    status='PAID_SIMULATED',
                    captured_amount=order.total,
                    idempotency_key=f'pay:order:{order.id}',
                    captured_at=now,
                    created_at=now,
                    updated_at=now,
                )
            )
        from .notification_service import enqueue_order_created_outbox
        enqueue_order_created_outbox(db, order)
        db.commit()
        committed = True
        if callable(on_committed):
            on_committed()
    except IntegrityError:
        if not committed:
            db.rollback()
            raise HTTPException(
                409,
                detail={'code': 'QUOTE_ALREADY_USED', 'message': 'Báo giá vận chuyển đã được sử dụng'},
            )
        raise
    except Exception:
        if not committed:
            db.rollback()
        raise

    # Post-commit refresh: transaction is already durable; never rollback if refresh fails
    db.refresh(order)
    return order


_ACTIVE_DISPATCH_ATTEMPT_STATES = (
    'PREPARING',
    'CREATING',
    'UNKNOWN_OUTCOME',
    'RECONCILIATION_CONFLICT',
    'CREATED',
    'CREATED_METADATA_INCOMPLETE',
)


def change_status(db: Session, order: Order, update_req: StatusUpdate) -> Order:
    transitions = {
        ('PENDING', 'accept'): 'PREPARING',
        ('CONFIRMED', 'prepare'): 'PREPARING',
        ('PREPARING', 'prepare'): 'PREPARING',
        ('PREPARING', 'ready'): 'READY',
        ('PENDING', 'reject'): 'REJECTED',
        ('REFUND_PENDING', 'refund'): 'REFUNDED',
    }
    expected_status = order.status
    next_status = transitions.get((expected_status, update_req.action))
    if next_status is None:
        raise HTTPException(409, 'Chuyển trạng thái không hợp lệ')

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
                'code': 'ORDER_LOCKED_FOR_DELIVERY',
                'message': 'Đơn hàng đang tạo vận đơn hoặc chờ đối soát, không thể thay đổi trạng thái',
            },
        )
    real_shipment = db.scalar(
        select(Shipment).where(
            Shipment.order_id == order.id,
            (Shipment.provider != 'Mock Delivery') | (Shipment.provider_order_id.is_not(None)),
        )
    )
    if real_shipment is not None:
        raise HTTPException(
            409,
            detail={
                'code': 'ORDER_LOCKED_FOR_DELIVERY',
                'message': 'Đơn hàng đã có vận đơn thực tế, không thể thay đổi trạng thái qua endpoint này',
            },
        )

    rejection_reason_val = order.rejection_reason
    if update_req.action == 'reject':
        if not update_req.reason or not update_req.reason.strip():
            raise HTTPException(422, 'Phải nhập lý do từ chối')
        rejection_reason_val = update_req.reason.strip()
        if order.payment_method == 'MOCK_PREPAID':
            next_status = 'REFUND_PENDING'
    elif update_req.action == 'refund':
        if order.payment_method != 'MOCK_PREPAID':
            raise HTTPException(409, 'Chỉ đơn thanh toán trước mới có thể hoàn tiền')

    no_active_attempt = ~exists(
        select(DeliveryCreationAttempt.id).where(
            DeliveryCreationAttempt.order_id == order.id,
            DeliveryCreationAttempt.state.in_(_ACTIVE_DISPATCH_ATTEMPT_STATES),
        )
    )
    no_real_shipment = ~exists(
        select(Shipment.id).where(
            Shipment.order_id == order.id,
            (Shipment.provider != 'Mock Delivery') | (Shipment.provider_order_id.is_not(None)),
        )
    )
    stmt = (
        update(Order)
        .where(
            Order.id == order.id,
            Order.status == expected_status,
            no_active_attempt,
            no_real_shipment,
        )
        .values(status=next_status, rejection_reason=rejection_reason_val)
    )
    res = db.execute(stmt)
    if res.rowcount != 1:
        db.rollback()
        raise HTTPException(
            409,
            detail={
                'code': 'CONCURRENT_STATUS_OR_DISPATCH_CONFLICT',
                'message': 'Trạng thái đơn hàng đã thay đổi hoặc đang được xử lý tạo vận đơn',
            },
        )
    from .notification_service import enqueue_order_status_outbox
    enqueue_order_status_outbox(db, order, next_status)
    db.commit()
    db.expire(order)
    db.refresh(order)
    return order


def attach_order_delivery_summaries(db: Session, orders: list[Order]) -> list[OrderOut]:
    """Attach Shipment, DeliveryCreationAttempt, and Payment/Refund summaries using batched queries (no N+1)."""
    if not orders:
        return []
    order_ids = [o.id for o in orders]
    shipments = db.scalars(select(Shipment).where(Shipment.order_id.in_(order_ids))).all()
    attempts = db.scalars(
        select(DeliveryCreationAttempt).where(DeliveryCreationAttempt.order_id.in_(order_ids))
    ).all()
    payments = db.scalars(select(PaymentTransaction).where(PaymentTransaction.order_id.in_(order_ids))).all()
    refunds = db.scalars(select(RefundTransaction).where(RefundTransaction.order_id.in_(order_ids))).all()
    ship_by_order = {s.order_id: s for s in shipments}
    att_by_order = {a.order_id: a for a in attempts}
    pay_by_order = {p.order_id: p for p in payments}
    ref_by_order = {r.order_id: r for r in refunds}

    results: list[OrderOut] = []
    for order in orders:
        out = OrderOut.model_validate(order)
        ship = ship_by_order.get(order.id)
        att = att_by_order.get(order.id)
        pay = pay_by_order.get(order.id)
        ref = ref_by_order.get(order.id)
        has_ship = ship is not None
        blocked = has_ship or (att is not None and att.state in _ACTIVE_DISPATCH_ATTEMPT_STATES)

        if order.payment_method == 'COD':
            payment_status = 'UNPAID'
            paid_amount = 0
            payment_is_simulated = False
        elif pay is not None:
            payment_status = pay.status
            paid_amount = pay.captured_amount
            payment_is_simulated = pay.is_simulated
        else:
            payment_status = 'LEGACY_UNVERIFIED'
            paid_amount = None
            payment_is_simulated = True

        refund_status = ref.status if ref is not None else None
        refund_amount = ref.refund_amount if ref is not None else None
        refunded_amount = ref.refund_amount if (ref is not None and ref.status == 'SUCCEEDED') else (0 if ref is not None else None)
        refund_action_allowed = ref is not None and ref.status in ('PENDING', 'RETRYABLE_FAILURE')

        results.append(
            out.model_copy(
                update={
                    'shipment_status': ship.status if ship is not None else None,
                    'shipment_provider': ship.provider if ship is not None else None,
                    'shipment_environment': ship.provider_environment if ship is not None else None,
                    'provider_order_id': (
                        (ship.provider_order_id if ship is not None else None)
                        or (att.provider_order_id if att is not None else None)
                    ),
                    'delivery_creation_state': att.state if att is not None else None,
                    'has_shipment': has_ship,
                    'delivery_action_blocked': blocked,
                    'payment_status': payment_status,
                    'paid_amount': paid_amount,
                    'refund_status': refund_status,
                    'refund_amount': refund_amount,
                    'refunded_amount': refunded_amount,
                    'payment_is_simulated': payment_is_simulated,
                    'refund_error_code': ref.last_error_code if ref is not None else None,
                    'refund_completed_at': ref.completed_at if ref is not None else None,
                    'refund_action_allowed': refund_action_allowed,
                }
            )
        )
    return results
