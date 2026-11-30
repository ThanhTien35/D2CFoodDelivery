from sqlalchemy import Integer, String, JSON
from sqlalchemy.orm import Mapped, mapped_column
from .database import Base

class StoreSettings(Base):
    __tablename__ = 'store_settings'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    status: Mapped[str] = mapped_column(String(10), default='OPEN')
    busy_until: Mapped[str | None] = mapped_column(String(40), nullable=True, default=None)
    # Keys 0..6 represent Monday..Sunday. A null interval means closed that day.
    weekly_hours: Mapped[dict] = mapped_column(JSON)
    # ISO local dates: YYYY-MM-DD
    closed_dates: Mapped[list] = mapped_column(JSON)
    # Mapping YYYY-MM-DD -> {"open": "HH:MM", "close": "HH:MM"}
    custom_hours: Mapped[dict] = mapped_column(JSON, default=dict)
