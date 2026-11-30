"""Mock provider. Replace with a real delivery provider only after API credentials exist."""
from dataclasses import dataclass

PICKUP_NAME = 'D2C Food Delivery - Demo Store'
PICKUP_PHONE = '0900000000'  # Demo placeholder, not a real merchant phone
PICKUP_ADDRESS = 'Dia chi cua hang DEMO - can cau hinh truoc khi dung that'

@dataclass(frozen=True)
class DriverAssignment:
    name: str
    phone: str
    plate: str

class MockDeliveryAdapter:
    DRIVERS = (
        DriverAssignment('Tai xe Demo 01', '0900000001', '59-A1 123.45'),
        DriverAssignment('Tai xe Demo 02', '0900000002', '59-B2 234.56'),
        DriverAssignment('Tai xe Demo 03', '0900000003', '59-C3 345.67'),
    )

    def assign_driver(self, order_id: int) -> DriverAssignment:
        return self.DRIVERS[(order_id - 1) % len(self.DRIVERS)]


def map_ahamove_status_to_local(
    provider_status: str | None,
    dropoff_statuses: tuple[str | None, ...] = (),
    sub_status: str | None = None,
) -> str:
    """Map AhaMove v3 order status/sub_status conservatively to local Shipment status.

    Never maps ASSIGNING -> DRIVER_ASSIGNED and never maps COMPLETED -> DELIVERED
    unless drop-off status evidence confirms all drop-offs completed.
    """
    normalized = (provider_status or '').strip().upper()
    norm_sub = (sub_status or '').strip().upper()
    if normalized == 'IDLE':
        return 'SHIPMENT_CREATED'
    if normalized == 'ASSIGNING':
        return 'SEARCHING_DRIVER'
    if normalized == 'ACCEPTED':
        if norm_sub == 'ARRIVED':
            return 'AT_PICKUP'
        return 'DRIVER_ASSIGNED'
    if normalized == 'IN PROCESS':
        if norm_sub == 'RETURNED':
            return 'RETURNED'
        if norm_sub == 'IN_RETURN':
            return 'RETURNING'
        return 'DELIVERING'
    if normalized == 'COMPLETED':
        if norm_sub == 'RETURNED':
            return 'RETURNED'
        if norm_sub == 'IN_RETURN':
            return 'COMPLETED_UNVERIFIED'
        if dropoff_statuses and all((s or '').strip().upper() == 'COMPLETED' for s in dropoff_statuses):
            return 'DELIVERED'
        return 'COMPLETED_UNVERIFIED'
    if normalized == 'CANCELLED':
        return 'CANCELLED'
    return 'PROVIDER_UNKNOWN'
