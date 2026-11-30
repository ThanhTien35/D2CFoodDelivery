from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .config import ProviderMode, Settings
from .database import get_db
from .models import Food, FoodSize, FoodTopping, Order
from .delivery_models import DeliveryCreationAttempt, Shipment
from .delivery_routes import get_delivery_settings
from .delivery_schemas import NullableTrackingOut
from .delivery_tracking_models import TrackingEvent, OrderRating
from .delivery_tracking_schemas import (DeliveryAdvanceIn, TrackingEventOut, RatingIn, RatingOut, ReorderOut, ReorderItemOut)

router = APIRouter(tags=['Delivery Tracking / Rating / Reorder'])
TRANSITIONS = {
    ('DRIVER_ASSIGNED', 'arrive_pickup'): ('AT_PICKUP', 'Tài xế đã đến cửa hàng'),
    ('AT_PICKUP', 'pickup'): ('DELIVERING', 'Tài xế đã lấy hàng và đang giao'),
    ('DELIVERING', 'deliver'): ('DELIVERED', 'Giao hàng thành công'),
}

_ACTIVE_OR_AMBIGUOUS_ATTEMPT_STATES = frozenset({
    'PREPARING',
    'CREATING',
    'UNKNOWN_OUTCOME',
    'RECONCILIATION_CONFLICT',
    'CREATED',
    'CREATED_METADATA_INCOMPLETE',
})

def find_shipment(db, order_id):
    shipment = db.scalar(select(Shipment).where(Shipment.order_id == order_id))
    if shipment is None:
        raise HTTPException(404, 'Chưa có chuyến giao hàng')
    return shipment

@router.patch('/mock-driver/orders/{order_id}/advance', response_model=NullableTrackingOut)
def advance_delivery(
    order_id: int,
    payload: DeliveryAdvanceIn,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_delivery_settings),
):
    if settings.provider_mode not in (ProviderMode.MOCK_TEST, ProviderMode.MOCK_DEMO):
        raise HTTPException(
            403,
            detail={'code': 'MOCK_ADVANCE_NOT_ALLOWED', 'message': 'Chỉ cho phép giả lập tài xế trong chế độ Mock'},
        )
    shipment = find_shipment(db, order_id)
    order = db.get(Order, order_id)

    is_explicit_mock_shipment = (
        shipment.provider == 'Mock Delivery'
        and (shipment.provider_environment is None or shipment.provider_environment in ('MOCK_TEST', 'MOCK_DEMO'))
        and shipment.provider_order_id is None
        and shipment.creation_attempt_ref is None
        and shipment.tracking_code.startswith('D2C-MOCK-')
    )
    if not is_explicit_mock_shipment:
        raise HTTPException(
            403,
            detail={'code': 'MOCK_ADVANCE_NOT_ALLOWED', 'message': 'Không được phép giả lập tiến trình cho vận đơn đối tác hoặc không rõ nguồn gốc'},
        )
    if order is not None and order.shipping_provider == 'AhaMove':
        raise HTTPException(
            403,
            detail={'code': 'MOCK_ADVANCE_NOT_ALLOWED', 'message': 'Không được phép giả lập tiến trình cho đơn AhaMove'},
        )
    attempt = db.scalar(select(DeliveryCreationAttempt).where(DeliveryCreationAttempt.order_id == order_id))
    if attempt is not None and attempt.state in _ACTIVE_OR_AMBIGUOUS_ATTEMPT_STATES:
        raise HTTPException(
            403,
            detail={'code': 'MOCK_ADVANCE_NOT_ALLOWED', 'message': 'Đơn hàng có yêu cầu tạo vận đơn thực tế, không được giả lập'},
        )

    transition = TRANSITIONS.get((shipment.status, payload.action))
    if transition is None:
        raise HTTPException(409, 'Chuyển trạng thái giao hàng không hợp lệ')
    status, message = transition
    shipment.status = status
    if order is not None:
        order.status = status
    db.add(TrackingEvent(shipment_id=shipment.id, status=status, message=message))
    db.commit()
    return get_tracking(order_id, db)

@router.get('/orders/{order_id}/tracking', response_model=NullableTrackingOut)
def get_tracking(order_id: int, db: Session = Depends(get_db)):
    shipment = find_shipment(db, order_id)
    events = db.scalars(select(TrackingEvent).where(TrackingEvent.shipment_id == shipment.id).order_by(TrackingEvent.id)).all()
    return NullableTrackingOut(
        order_id=order_id,
        tracking_code=shipment.tracking_code,
        status=shipment.status,
        provider=shipment.provider,
        provider_order_id=shipment.provider_order_id,
        provider_status=shipment.provider_status,
        provider_tracking_url=shipment.provider_tracking_url,
        driver_name=shipment.driver_name,
        driver_phone=shipment.driver_phone,
        driver_plate=shipment.driver_plate,
        events=[TrackingEventOut.model_validate(x) for x in events],
    )

@router.post('/orders/{order_id}/rating', response_model=RatingOut, status_code=201)
def rate_order(order_id: int, payload: RatingIn, db: Session = Depends(get_db)):
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(404, 'Không tìm thấy đơn')
    if order.customer_id != payload.customer_id:
        raise HTTPException(403, 'Không phải khách hàng của đơn')
    if order.status != 'DELIVERED':
        raise HTTPException(409, 'Chỉ đánh giá đơn đã giao')
    if db.scalar(select(OrderRating).where(OrderRating.order_id == order_id)):
        raise HTTPException(409, 'Đơn đã được đánh giá')
    rating = OrderRating(order_id=order_id, customer_id=payload.customer_id,
        stars=payload.stars, comment=payload.comment.strip())
    db.add(rating)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Đơn đã được đánh giá')
    db.refresh(rating)
    return rating

@router.get('/orders/{order_id}/rating', response_model=RatingOut)
def get_rating(order_id: int, customer_id: str, db: Session = Depends(get_db)):
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(404, 'Không tìm thấy đơn')
    if order.customer_id != customer_id:
        raise HTTPException(403, 'Không phải khách hàng của đơn')
    rating = db.scalar(select(OrderRating).where(OrderRating.order_id == order_id))
    if rating is None:
        raise HTTPException(404, 'Đơn chưa được đánh giá')
    return rating

@router.get('/orders/{order_id}/reorder', response_model=ReorderOut)
def reorder_preview(order_id: int, customer_id: str, db: Session = Depends(get_db)):
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(404, 'Không tìm thấy đơn')
    if order.customer_id != customer_id:
        raise HTTPException(403, 'Không phải khách hàng của đơn')
    items = []
    subtotal = 0
    for old in order.items:
        food = db.get(Food, old.food_id)
        size = db.get(FoodSize, old.size_id)
        if food is None or not food.available or size is None or size.food_id != food.id:
            raise HTTPException(409, f'Món hoặc size không còn bán: {old.food_name}')
        topping_ids = []
        topping_names = []
        topping_cost = 0
        for snapshot in old.toppings:
            topping = db.get(FoodTopping, snapshot['id'])
            if topping is None or topping.food_id != food.id:
                raise HTTPException(409, f'Topping không còn bán: {snapshot["name"]}')
            topping_ids.append(topping.id)
            topping_names.append(topping.name)
            topping_cost += topping.price
        unit_price = food.base_price + size.extra_price + topping_cost
        subtotal += unit_price * old.quantity
        items.append(ReorderItemOut(food_id=food.id, food_name=food.name,
            size_id=size.id, size_name=size.name, topping_ids=topping_ids,
            topping_names=topping_names, note=old.note, quantity=old.quantity,
            current_unit_price=unit_price))
    return ReorderOut(source_order_id=order_id, items=items, subtotal=subtotal,
        warning='Giá hiện tại có thể khác đơn cũ; voucher và phí ship sẽ tính lại khi Checkout.')
