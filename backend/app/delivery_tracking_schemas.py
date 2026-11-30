from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

class DeliveryAdvanceIn(BaseModel):
    action: Literal['arrive_pickup', 'pickup', 'deliver']

class TrackingEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    shipment_id: int
    status: str
    message: str
    created_at: datetime

class TrackingOut(BaseModel):
    order_id: int
    tracking_code: str
    status: str
    driver_name: str
    driver_phone: str
    driver_plate: str
    events: list[TrackingEventOut]

class RatingIn(BaseModel):
    customer_id: str = Field(min_length=1, max_length=60)
    stars: int = Field(ge=1, le=5)
    comment: str = Field(default='', max_length=500)

class RatingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    order_id: int
    stars: int
    comment: str
    created_at: datetime

class ReorderItemOut(BaseModel):
    food_id: int
    food_name: str
    size_id: int
    size_name: str
    topping_ids: list[int]
    topping_names: list[str]
    note: str
    quantity: int
    current_unit_price: int

class ReorderOut(BaseModel):
    source_order_id: int
    items: list[ReorderItemOut]
    subtotal: int
    warning: str
