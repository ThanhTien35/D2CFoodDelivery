from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, Field, field_validator, model_validator

class FoodWrite(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    category: str = Field(min_length=1, max_length=80)
    emoji: str = Field(default='🍽️', min_length=1, max_length=12)
    base_price: int = Field(ge=0, le=100_000_000)
    available: bool = True

    @field_validator('name', 'category')
    @classmethod
    def strip_nonempty(cls, value):
        value = value.strip()
        if not value:
            raise ValueError('Không được để trống')
        return value

class AvailabilityWrite(BaseModel):
    available: bool

class SizeWrite(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    extra_price: int = Field(ge=0, le=100_000_000)

class ToppingWrite(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    price: int = Field(ge=0, le=100_000_000)

class VoucherWrite(BaseModel):
    code: str = Field(min_length=3, max_length=32, pattern=r'^[A-Z0-9_-]+$')
    kind: Literal['PERCENT', 'FIXED']
    value: int = Field(gt=0, le=100_000_000)
    min_subtotal: int = Field(ge=0, le=100_000_000)
    max_discount: int | None = Field(default=None, ge=0)
    expires_at: datetime
    usage_limit: int = Field(ge=1)

    @model_validator(mode='after')
    def validate_values(self):
        if self.kind == 'PERCENT' and self.value > 100:
            raise ValueError('Phần trăm giảm tối đa là 100')
        if self.expires_at.replace(tzinfo=timezone.utc) <= datetime.now(timezone.utc):
            raise ValueError('Voucher phải có hạn dùng trong tương lai')
        return self

class VoucherEdit(BaseModel):
    kind: Literal['PERCENT', 'FIXED']
    value: int = Field(gt=0, le=100_000_000)
    min_subtotal: int = Field(ge=0, le=100_000_000)
    max_discount: int | None = Field(default=None, ge=0)
    expires_at: datetime
    usage_limit: int = Field(ge=1)

    @model_validator(mode='after')
    def validate_values(self):
        if self.kind == 'PERCENT' and self.value > 100:
            raise ValueError('Phần trăm giảm tối đa là 100')
        return self
