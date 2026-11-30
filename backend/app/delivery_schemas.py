from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field
from .delivery_tracking_schemas import TrackingEventOut

class CallShipperIn(BaseModel):
    delivery_note: str = Field(default='', max_length=500)

class ShipmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    order_id: int
    provider: str
    tracking_code: str
    status: str
    pickup_name: str
    pickup_phone: str
    pickup_address: str
    recipient_name: str
    recipient_phone: str
    recipient_address: str
    delivery_note: str
    cod_amount: int
    driver_name: str | None = None
    driver_phone: str | None = None
    driver_plate: str | None = None
    provider_order_id: str | None = None
    provider_tracking_url: str | None = None
    provider_status: str | None = None
    provider_sub_status: str | None = None
    provider_environment: str | None = None
    provider_fee_snapshot: int | None = None
    latest_provider_fee_snapshot: int | None = None
    provider_supplier_id: str | None = None
    creation_attempt_ref: str | None = None
    fee_reconciliation_status: str | None = None
    last_provider_update_at: datetime | None = None
    last_synced_at: datetime | None = None
    sync_version: int = 0
    created_at: datetime
    updated_at: datetime


class ReconcileShipmentOut(BaseModel):
    order_id: int
    creation_state: str
    tracking_reference: str
    provider_order_id: str | None = None
    provider_status: str | None = None
    reconciled: bool
    message: str
    shipment: ShipmentOut | None = None


class NullableTrackingOut(BaseModel):
    order_id: int
    tracking_code: str
    status: str
    provider: str | None = None
    provider_order_id: str | None = None
    provider_status: str | None = None
    provider_tracking_url: str | None = None
    driver_name: str | None = None
    driver_phone: str | None = None
    driver_plate: str | None = None
    events: list[TrackingEventOut]


class SyncShipmentOut(BaseModel):
    order_id: int
    shipment_id: int
    provider_order_id: str
    previous_status: str
    current_status: str
    raw_provider_status: str | None = None
    raw_sub_status: str | None = None
    changed: bool
    event_created: bool
    last_synced_at: datetime
    sync_version: int
    driver_name: str | None = None
    driver_phone: str | None = None
    driver_plate: str | None = None
    provider_supplier_id: str | None = None
    fee_reconciliation_status: str | None = None
    discrepancy_code: str | None = None
    shipment: ShipmentOut
