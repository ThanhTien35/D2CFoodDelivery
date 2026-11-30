from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .config import AhaMoveConfigError, ProviderMode, Settings, load_settings
from .database import get_db
from .models import Order
from .delivery_models import Shipment
from .delivery_schemas import CallShipperIn, ReconcileShipmentOut, ShipmentOut, SyncShipmentOut
from .delivery_sync_service import AhaMoveDeliverySyncService
from .delivery_tracking_models import TrackingEvent
from .delivery_adapter import MockDeliveryAdapter, PICKUP_NAME, PICKUP_PHONE, PICKUP_ADDRESS
from .delivery_creation_service import AhaMoveDeliveryCreationService, AhaMoveServiceFactory

router = APIRouter(tags=['Delivery'])
provider = MockDeliveryAdapter()
_DEFAULT_ENV_FILE = Path(__file__).resolve().parent.parent / '.env'


def get_delivery_settings(request: Request) -> Settings:
    for dep_fn, override_fn in request.app.dependency_overrides.items():
        if getattr(dep_fn, '__name__', '') == 'get_provider_settings':
            return override_fn()
    try:
        return load_settings(env_file=_DEFAULT_ENV_FILE)
    except AhaMoveConfigError as exc:
        raise HTTPException(
            status_code=503,
            detail={'code': 'PROVIDER_CONFIGURATION_ERROR', 'message': str(exc)},
        ) from None


def get_ahamove_service_factory() -> AhaMoveServiceFactory | None:
    return None


@router.post('/merchant/orders/{order_id}/call-shipper', response_model=ShipmentOut)
def call_shipper(
    order_id: int,
    payload: CallShipperIn,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_delivery_settings),
    service_factory: AhaMoveServiceFactory | None = Depends(get_ahamove_service_factory),
):
    if settings.provider_mode in (ProviderMode.AHAMOVE_STAGING, ProviderMode.AHAMOVE_PRODUCTION):
        return AhaMoveDeliveryCreationService(settings, service_factory=service_factory).call_shipper(
            db, order_id, payload.delivery_note
        )

    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(404, 'Không tìm thấy đơn hàng')

    existing = db.scalar(select(Shipment).where(Shipment.order_id == order_id))
    if existing is not None:
        return existing  # Idempotent: never book twice for same order

    if order.status != 'READY':
        raise HTTPException(409, 'Chỉ gọi tài xế khi đơn đã READY')

    if not order.address.strip() or not order.phone.strip():
        raise HTTPException(422, 'Thiếu thông tin giao hàng')

    driver = provider.assign_driver(order_id)
    cod = order.total if order.payment_method == 'COD' else 0
    shipment = Shipment(
        order_id=order.id,
        provider='Mock Delivery',
        tracking_code=f'D2C-MOCK-{order.id:06d}',
        status='DRIVER_ASSIGNED',
        pickup_name=PICKUP_NAME,
        pickup_phone=PICKUP_PHONE,
        pickup_address=PICKUP_ADDRESS,
        recipient_name=order.customer_name,
        recipient_phone=order.phone,
        recipient_address=order.address,
        delivery_note=payload.delivery_note.strip(),
        cod_amount=cod,
        driver_name=driver.name,
        driver_phone=driver.phone,
        driver_plate=driver.plate,
        provider_environment=settings.provider_mode.value,
    )
    try:
        db.add(shipment)
        db.flush()
        db.add(TrackingEvent(shipment_id=shipment.id, status="DRIVER_ASSIGNED", message="Đã phân công tài xế"))
        order.status = 'DRIVER_ASSIGNED'
        db.commit()
        db.refresh(shipment)
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(Shipment).where(Shipment.order_id == order_id))
        if existing is not None:
            return existing
        raise
    return shipment


@router.post('/merchant/orders/{order_id}/reconcile-shipment', response_model=ReconcileShipmentOut)
def reconcile_shipment(
    order_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_delivery_settings),
    service_factory: AhaMoveServiceFactory | None = Depends(get_ahamove_service_factory),
):
    if settings.provider_mode in (ProviderMode.MOCK_TEST, ProviderMode.MOCK_DEMO):
        raise HTTPException(409, detail={'code': 'RECONCILIATION_NOT_APPLICABLE_IN_MOCK', 'message': 'Mock mode không hỗ trợ đối soát đối tác'})
    return AhaMoveDeliveryCreationService(settings, service_factory=service_factory).reconcile_shipment(db, order_id)


@router.post('/merchant/orders/{order_id}/sync-shipment', response_model=SyncShipmentOut)
def sync_shipment(
    order_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_delivery_settings),
    service_factory: AhaMoveServiceFactory | None = Depends(get_ahamove_service_factory),
):
    return AhaMoveDeliverySyncService(settings, service_factory=service_factory).sync_shipment(db, order_id)

@router.get('/orders/{order_id}/shipment', response_model=ShipmentOut)
def get_shipment(order_id: int, db: Session = Depends(get_db)):
    shipment = db.scalar(select(Shipment).where(Shipment.order_id == order_id))
    if shipment is None:
        raise HTTPException(404, 'Chưa có yêu cầu giao hàng')
    return shipment

@router.get('/merchant/shipments', response_model=list[ShipmentOut])
def list_shipments(db: Session = Depends(get_db)):
    return db.scalars(select(Shipment).order_by(Shipment.id.desc())).all()
