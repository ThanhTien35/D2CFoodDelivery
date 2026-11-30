package com.example.d2cfooddelivery.model

import java.net.URI

enum class ShipmentProvenance {
    AHAMOVE_STAGING,
    AHAMOVE_PRODUCTION,
    LOCAL_MOCK,
    UNKNOWN
}

enum class DeliveryCreationState {
    PREPARING,
    CREATING,
    CREATED,
    CREATED_METADATA_INCOMPLETE,
    PRECHECK_FAILED,
    REJECTED,
    UNKNOWN_OUTCOME,
    RECONCILIATION_CONFLICT,
    UNKNOWN
}

enum class LocalShipmentStatus {
    READY,
    SHIPMENT_CREATED,
    SEARCHING_DRIVER,
    DRIVER_ASSIGNED,
    AT_PICKUP,
    DELIVERING,
    RETURNING,
    RETURNED,
    DELIVERED,
    COMPLETED_UNVERIFIED,
    CANCELLED,
    PROVIDER_UNKNOWN,
    UNKNOWN
}

enum class FeeReconciliationStatus {
    MATCHED,
    MISMATCH,
    UNKNOWN
}

data class DriverMetadata(
    val name: String?,
    val phone: String?,
    val plate: String?,
    val supplierId: String? = null
) {
    val hasAnyDriverField: Boolean
        get() = !name.isNullOrBlank() || !phone.isNullOrBlank() || !plate.isNullOrBlank()

    val hasCompleteDriverInfo: Boolean
        get() = !name.isNullOrBlank() && !phone.isNullOrBlank() && !plate.isNullOrBlank()
}

data class DeliveryShipment(
    val id: Int,
    val orderId: Int,
    val provenance: ShipmentProvenance,
    val provider: String?,
    val providerEnvironment: String?,
    val trackingCode: String,
    val creationAttemptRef: String?,
    val providerOrderId: String?,
    val localStatus: LocalShipmentStatus,
    val rawLocalStatus: String,
    val rawProviderStatus: String?,
    val trustedTrackingUrl: String?,
    val driver: DriverMetadata,
    val pickupName: String,
    val pickupPhone: String,
    val pickupAddress: String,
    val recipientName: String,
    val recipientPhone: String,
    val recipientAddress: String,
    val deliveryNote: String,
    val codAmount: Int,
    val providerFeeSnapshot: Int?,
    val latestProviderFeeSnapshot: Int? = null,
    val feeReconciliationStatus: FeeReconciliationStatus,
    val lastProviderUpdateAt: String? = null,
    val lastSyncedAt: String? = null,
    val syncVersion: Int = 0,
    val createdAt: String,
    val updatedAt: String? = null
)

data class SyncShipmentResult(
    val orderId: Int,
    val shipmentId: Int,
    val providerOrderId: String,
    val previousStatus: LocalShipmentStatus,
    val currentStatus: LocalShipmentStatus,
    val rawProviderStatus: String?,
    val rawSubStatus: String?,
    val changed: Boolean,
    val eventCreated: Boolean,
    val lastSyncedAt: String,
    val syncVersion: Int,
    val driver: DriverMetadata,
    val feeReconciliationStatus: FeeReconciliationStatus,
    val discrepancyCode: String?,
    val shipment: DeliveryShipment
)

data class DeliveryTrackingEvent(
    val id: Int,
    val shipmentId: Int? = null,
    val status: LocalShipmentStatus,
    val rawStatus: String,
    val message: String,
    val createdAt: String
)

data class DeliveryTracking(
    val orderId: Int,
    val trackingCode: String,
    val localStatus: LocalShipmentStatus,
    val rawLocalStatus: String,
    val provenance: ShipmentProvenance,
    val provider: String?,
    val providerOrderId: String?,
    val rawProviderStatus: String?,
    val trustedTrackingUrl: String?,
    val driver: DriverMetadata,
    val events: List<DeliveryTrackingEvent>
)

data class ReconciliationResult(
    val orderId: Int,
    val creationState: DeliveryCreationState,
    val rawCreationState: String,
    val trackingReference: String,
    val providerOrderId: String?,
    val rawProviderStatus: String?,
    val reconciled: Boolean,
    val message: String,
    val shipment: DeliveryShipment?
)

enum class DeliveryErrorCategory {
    PRE_DISPATCH_FAILURE,
    FEE_MISMATCH,
    CREATION_IN_PROGRESS,
    UNKNOWN_CREATION_OUTCOME,
    RECONCILIATION_CONFLICT,
    EXISTING_SHIPMENT,
    MOCK_ISOLATION_BLOCKED,
    CONFIGURATION_OR_TRANSPORT,
    GENERIC_CONFLICT,
    OTHER
}

data class DeliveryError(
    val httpStatus: Int?,
    val code: String?,
    val message: String,
    val category: DeliveryErrorCategory,
    val originalFee: Int? = null,
    val currentFee: Int? = null,
    val trackingReference: String? = null,
    val providerOrderId: String? = null
)

fun orderStatusLabel(rawStatus: String?): String {
    return when (rawStatus?.trim()?.uppercase()) {
        "PENDING" -> "Chờ xác nhận"
        "CONFIRMED" -> "Đã xác nhận"
        "PREPARING" -> "Đang chuẩn bị"
        "READY" -> "Sẵn sàng giao"
        "SHIPMENT_CREATED" -> "Đã tạo vận đơn"
        "SEARCHING_DRIVER" -> "Đang tìm tài xế"
        "DRIVER_ASSIGNED" -> "Tài xế đã nhận đơn"
        "AT_PICKUP" -> "Tài xế đã đến điểm lấy hàng"
        "DELIVERING" -> "Đang giao hàng"
        "RETURNING" -> "Đang hoàn hàng"
        "RETURNED" -> "Đã hoàn hàng"
        "DELIVERED" -> "Đã giao hàng thành công"
        "COMPLETED_UNVERIFIED" -> "Chưa xác nhận giao hàng thành công"
        "REJECTED" -> "Đã từ chối"
        "REFUND_PENDING" -> "Đang chờ hoàn tiền"
        "REFUNDED" -> "Đã hoàn tiền (mô phỏng)"
        "FINDING_DRIVER" -> "Đang tìm tài xế"
        "PICKED_UP" -> "Đã lấy hàng"
        "CANCELLED" -> "Vận đơn đã hủy"
        "PROVIDER_UNKNOWN" -> "Trạng thái chưa xác định"
        else -> "Trạng thái chưa xác định"
    }
}

/**
 * Validates provider_tracking_url strictly according to Backend trust policy:
 * HTTPS only, no userinfo, no explicit non-default port, host must be ahamove.com or *.ahamove.com.
 */
fun validateTrustedTrackingUrl(rawUrl: String?): String? {
    val cleaned = rawUrl?.trim()?.takeIf { it.isNotEmpty() } ?: return null
    return try {
        val uri = URI(cleaned)
        val scheme = uri.scheme?.lowercase() ?: return null
        if (scheme != "https") return null
        if (!uri.rawUserInfo.isNullOrEmpty()) return null
        if (uri.port != -1 && uri.port != 443) return null
        val host = uri.host?.lowercase()?.trimEnd('.') ?: return null
        if (host.isEmpty()) return null
        val isTrustedHost = host == "ahamove.com" || host.endsWith(".ahamove.com")
        if (!isTrustedHost) return null
        cleaned
    } catch (_: Exception) {
        null
    }
}
