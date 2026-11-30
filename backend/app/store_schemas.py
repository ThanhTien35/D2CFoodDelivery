from typing import Literal
from pydantic import BaseModel, Field, model_validator

class HoursInterval(BaseModel):
    open: str = Field(pattern=r'^([01][0-9]|2[0-3]):[0-5][0-9]$')
    close: str = Field(pattern=r'^([01][0-9]|2[0-3]):[0-5][0-9]$')

    @model_validator(mode='after')
    def check_interval(self):
        if self.open >= self.close:
            raise ValueError('Giờ đóng phải sau giờ mở trong cùng ngày')
        return self

VALID_BUSY_DURATIONS = {15, 30, 60, 1440}

class StoreWrite(BaseModel):
    status: Literal['OPEN', 'BUSY', 'CLOSED']
    weekly_hours: dict[str, HoursInterval | None]
    busy_duration_minutes: int | None = None
    custom_hours: dict[str, HoursInterval] | None = None

    @model_validator(mode='after')
    def check_week(self):
        from datetime import date
        if set(self.weekly_hours) != {str(x) for x in range(7)}:
            raise ValueError('Phải khai báo đủ ngày 0..6 (Thứ Hai..Chủ Nhật)')
        if self.status == 'BUSY':
            if self.busy_duration_minutes is None:
                raise ValueError('Trạng thái BUSY bắt buộc phải chọn thời lượng')
            if self.busy_duration_minutes not in VALID_BUSY_DURATIONS:
                raise ValueError('Thời lượng BUSY không hợp lệ (chỉ chấp nhận 15, 30, 60, 1440 phút)')
        if self.custom_hours is not None:
            for d_str in self.custom_hours:
                try:
                    date.fromisoformat(d_str)
                except ValueError:
                    raise ValueError(f'Ngày lịch tùy chỉnh không hợp lệ: {d_str}')
        return self


class CustomHoursWrite(BaseModel):
    date: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')
    open: str = Field(pattern=r'^([01][0-9]|2[0-3]):[0-5][0-9]$')
    close: str = Field(pattern=r'^([01][0-9]|2[0-3]):[0-5][0-9]$')

    @model_validator(mode='after')
    def check_custom(self):
        from datetime import date
        try:
            date.fromisoformat(self.date)
        except ValueError:
            raise ValueError('Ngày không hợp lệ')
        if self.open >= self.close:
            raise ValueError('Giờ đóng phải sau giờ mở trong cùng ngày')
        return self

class ClosureWrite(BaseModel):
    date: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')

    @model_validator(mode='after')
    def valid_date(self):
        from datetime import date
        try:
            date.fromisoformat(self.date)
        except ValueError:
            raise ValueError('Ngày không hợp lệ')
        return self

class StoreOut(BaseModel):
    status: str
    busy_until: str | None = None
    weekly_hours: dict
    closed_dates: list[str]
    custom_hours: dict[str, HoursInterval] = Field(default_factory=dict)
    is_accepting_orders: bool
    reason: str
    timezone: str
    local_time: str
