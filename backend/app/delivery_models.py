from datetime import datetime
from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column
from .database import Base
from .models import utc_now


class Shipment(Base):
    __tablename__ = 'shipments'
    __table_args__ = (
        Index(
            'uq_shipments_env_provider_order_id',
            'provider_environment',
            'provider_order_id',
            unique=True,
            sqlite_where=text('provider_order_id IS NOT NULL'),
        ),
        Index(
            'uq_shipments_creation_attempt_ref',
            'creation_attempt_ref',
            unique=True,
            sqlite_where=text('creation_attempt_ref IS NOT NULL'),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey('orders.id'), unique=True, index=True)
    provider: Mapped[str] = mapped_column(String(60), default='Mock Delivery')
    tracking_code: Mapped[str] = mapped_column(String(60), unique=True)
    status: Mapped[str] = mapped_column(String(32), default='DRIVER_ASSIGNED')
    pickup_name: Mapped[str] = mapped_column(String(120))
    pickup_phone: Mapped[str] = mapped_column(String(20))
    pickup_address: Mapped[str] = mapped_column(Text)
    recipient_name: Mapped[str] = mapped_column(String(120))
    recipient_phone: Mapped[str] = mapped_column(String(20))
    recipient_address: Mapped[str] = mapped_column(Text)
    delivery_note: Mapped[str] = mapped_column(Text, default='')
    cod_amount: Mapped[int] = mapped_column(Integer)
    driver_name: Mapped[str | None] = mapped_column(String(120), nullable=True, default=None)
    driver_phone: Mapped[str | None] = mapped_column(String(20), nullable=True, default=None)
    driver_plate: Mapped[str | None] = mapped_column(String(30), nullable=True, default=None)
    provider_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    provider_tracking_url: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    provider_status: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    provider_sub_status: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    provider_environment: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    provider_fee_snapshot: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    latest_provider_fee_snapshot: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    provider_supplier_id: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    creation_attempt_ref: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    fee_reconciliation_status: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    provider_event_time: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    last_provider_update_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=None)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=None)
    sync_version: Mapped[int] = mapped_column(Integer, default=0)
    sync_pending: Mapped[bool] = mapped_column(Boolean, default=False)
    sync_requested_generation: Mapped[int] = mapped_column(Integer, default=0)
    sync_processed_generation: Mapped[int] = mapped_column(Integer, default=0)
    sync_requested_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=None)
    next_sync_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=None)
    sync_failure_count: Mapped[int] = mapped_column(Integer, default=0)
    last_sync_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)


class DeliveryCreationAttempt(Base):
    """Durable pre-dispatch attempt record preventing duplicate provider Create Order calls."""

    __tablename__ = 'delivery_creation_attempts'

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey('orders.id'), unique=True, index=True)
    tracking_reference: Mapped[str] = mapped_column(String(64), unique=True)
    state: Mapped[str] = mapped_column(String(32), default='PREPARING')
    provider_environment: Mapped[str] = mapped_column(String(32))
    provider_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    delivery_note: Mapped[str] = mapped_column(Text, default='')
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    provider_fee_snapshot: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    fee_reconciliation_status: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)
