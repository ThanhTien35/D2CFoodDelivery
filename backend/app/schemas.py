from datetime import datetime
import math
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from typing import Literal


def _validate_coord_pair(lat: float | None, lng: float | None) -> None:
    if (lat is None) != (lng is None):
        raise ValueError('Phải cung cấp đủ cả lat và lng hoặc để trống cả hai')
    if lat is not None and lng is not None:
        if not math.isfinite(lat) or not math.isfinite(lng):
            raise ValueError('Tọa độ phải là số hữu hạn')
        if lat < -90.0 or lat > 90.0 or lng < -180.0 or lng > 180.0:
            raise ValueError('Tọa độ nằm ngoài phạm vi hợp lệ')
        if lat == 0.0 and lng == 0.0:
            raise ValueError('Không chấp nhận tọa độ mặc định (0, 0)')


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class SizeOut(ORMModel):
    id: int
    name: str
    extra_price: int


class ToppingOut(ORMModel):
    id: int
    name: str
    price: int


class FoodOut(ORMModel):
    id: int
    name: str
    category: str
    emoji: str
    base_price: int
    available: bool
    sizes: list[SizeOut]
    toppings: list[ToppingOut]


class VoucherOut(ORMModel):
    code: str
    kind: str
    value: int
    min_subtotal: int
    max_discount: int | None
    expires_at: datetime
    usage_limit: int
    used_count: int


class ShippingOut(BaseModel):
    zone_id: str
    provider: str = 'Mock Delivery'
    fee: int
    is_mock: bool = True


class OrderItemIn(BaseModel):
    food_id: int = Field(gt=0)
    size_id: int = Field(gt=0)
    topping_ids: list[int] = Field(default_factory=list)
    note: str = Field(default='', max_length=500)
    quantity: int = Field(ge=1, le=99)


class ShippingQuoteIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    customer_id: str = Field(min_length=1, max_length=60)
    customer_name: str = Field(min_length=1, max_length=120)
    phone: str = Field(pattern=r'^(0[0-9]{9}|84[0-9]{9})$')
    address: str = Field(min_length=1, max_length=500)
    lat: float | None = None
    lng: float | None = None
    payment_method: Literal['COD', 'MOCK_PREPAID'] = 'COD'
    items: list[OrderItemIn] | None = Field(default=None, min_length=1, max_length=50)
    voucher_code: str | None = None
    zone_id: Literal['near', 'middle', 'far'] | None = None

    @field_validator('customer_id', 'customer_name', 'address')
    @classmethod
    def strip_nonempty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError('Không được để trống hoặc chỉ chứa khoảng trắng')
        return cleaned

    @model_validator(mode='after')
    def check_coords(self):
        _validate_coord_pair(self.lat, self.lng)
        return self


class ShippingQuoteOut(BaseModel):
    quote_id: str
    provider: str
    environment: str
    is_mock: bool
    service_id: str
    subtotal: int
    discount: int
    net_goods_value: int
    shipping_fee: int
    total: int
    cod_amount: int
    provider_payment_method: str
    distance_km: float | None
    duration_seconds: int | None
    total_fee: int
    total_price: int | None
    fee_source_field: str
    quoted_at: datetime
    expires_at: datetime
    address_verification_status: str


class OrderCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    customer_id: str = Field(min_length=1, max_length=60)
    customer_name: str = Field(min_length=1, max_length=120)
    phone: str = Field(pattern=r'^(0[0-9]{9}|84[0-9]{9})$')
    address: str = Field(min_length=1, max_length=500)
    zone_id: Literal['near', 'middle', 'far'] | None = None
    quote_id: str | None = Field(default=None, min_length=1, max_length=64)
    lat: float | None = None
    lng: float | None = None
    payment_method: Literal['COD', 'MOCK_PREPAID']
    voucher_code: str | None = None
    items: list[OrderItemIn] = Field(min_length=1, max_length=50)

    @field_validator('customer_id', 'customer_name', 'address')
    @classmethod
    def strip_nonempty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError('Không được để trống hoặc chỉ chứa khoảng trắng')
        return cleaned

    @model_validator(mode='after')
    def check_coords(self):
        _validate_coord_pair(self.lat, self.lng)
        return self


class OrderItemOut(ORMModel):
    id: int
    food_id: int
    food_name: str
    size_id: int
    size_name: str
    toppings: list[ToppingOut]
    note: str
    quantity: int
    unit_price: int
    line_total: int


class OrderOut(ORMModel):
    id: int
    customer_id: str
    customer_name: str
    phone: str
    address: str
    zone_id: str
    payment_method: str
    status: str
    rejection_reason: str | None
    subtotal: int
    discount: int
    shipping_fee: int
    total: int
    voucher_code: str | None
    shipping_provider: str | None = None
    shipping_environment: str | None = None
    quote_id: str | None = None
    shipping_service_id: str | None = None
    delivery_distance_km: float | None = None
    cod_amount_snapshot: int | None = None
    provider_payment_method_snapshot: str | None = None
    item_value_snapshot: int | None = None
    shipment_status: str | None = None
    shipment_provider: str | None = None
    shipment_environment: str | None = None
    provider_order_id: str | None = None
    delivery_creation_state: str | None = None
    has_shipment: bool = False
    delivery_action_blocked: bool = False
    payment_status: str | None = None
    paid_amount: int | None = None
    refund_status: str | None = None
    refund_amount: int | None = None
    refunded_amount: int | None = None
    payment_is_simulated: bool = True
    refund_error_code: str | None = None
    refund_completed_at: datetime | None = None
    refund_action_allowed: bool = False
    created_at: datetime
    updated_at: datetime
    items: list[OrderItemOut]


class StatusUpdate(BaseModel):
    action: Literal['accept', 'prepare', 'ready', 'reject', 'refund']
    reason: str | None = Field(default=None, max_length=500)
