"""SQLAlchemy models for durable FCM device registrations, transactional outbox, and per-device deliveries."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .models import utc_now


class NotificationDevice(Base):
    __tablename__ = "notification_devices"
    __table_args__ = (
        Index("ix_notif_devices_recipient_active", "principal_id", "principal_role", "active"),
        Index("ix_notif_devices_install_active", "installation_id", "active"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    installation_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    registration_token: Mapped[str] = mapped_column(String(512), nullable=False, unique=True)
    principal_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    principal_role: Mapped[str] = mapped_column(String(20), nullable=False)  # CUSTOMER | MERCHANT
    platform: Mapped[str] = mapped_column(String(20), nullable=False, default="ANDROID")
    binding_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now, onupdate=utc_now)
    last_registered_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)
    deactivated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class NotificationInstallationBinding(Base):
    """Durable installation high-water mark & logout tombstone for atomic version enforcement."""
    __tablename__ = "notification_installation_bindings"

    installation_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    high_water_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    active_device_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("notification_devices.id", ondelete="SET NULL"), nullable=True
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now, onupdate=utc_now)


class NotificationOutbox(Base):
    __tablename__ = "notification_outbox"
    __table_args__ = (
        Index("ix_notif_outbox_status_next", "status", "next_attempt_at"),
        Index("ix_notif_outbox_recipient", "recipient_id", "recipient_role"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    event_id: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    order_id: Mapped[int] = mapped_column(Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    shipment_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("shipments.id", ondelete="SET NULL"), nullable=True)
    recipient_id: Mapped[str] = mapped_column(String(64), nullable=False)
    recipient_role: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    body: Mapped[str] = mapped_column(String(300), nullable=False)
    data_payload: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING", index=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    processing_started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    claim_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now, onupdate=utc_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)


class NotificationDelivery(Base):
    __tablename__ = "notification_deliveries"
    __table_args__ = (
        UniqueConstraint("outbox_id", "device_id", name="uq_notif_delivery_outbox_device"),
        Index("ix_notif_delivery_status_next", "status", "next_attempt_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    outbox_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("notification_outbox.id", ondelete="CASCADE"), nullable=False, index=True
    )
    device_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("notification_devices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_binding_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING", index=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    processing_started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    claim_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now, onupdate=utc_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
