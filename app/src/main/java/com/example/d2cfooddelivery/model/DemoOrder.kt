package com.example.d2cfooddelivery.model

enum class ShippingProvenance {
    REAL_ESTIMATE,
    MOCK,
    UNKNOWN
}

data class DemoOrder(
    val id: String,
    val createdAt: Long,
    val customerName: String,
    val phone: String,
    val address: String,
    val zoneName: String,
    val paymentMethod: String,
    val items: List<CartItem>,
    val subtotal: Int,
    val voucherCode: String?,
    val discount: Int,
    val shippingFee: Int,
    val total: Int,
    val status: String = OrderStatus.PENDING.name,
    val isMock: Boolean = true,
    val shippingProvenance: ShippingProvenance = ShippingProvenance.UNKNOWN,
    val shippingProvider: String? = null,
    val shippingEnvironment: String? = null,
    val quoteId: String? = null,
    val shippingServiceId: String? = null,
    val rejectionReason: String? = null,
    val updatedAt: Long = createdAt,
    val deliverySummary: OrderDeliverySummary? = null,
    val paymentSummary: OrderPaymentSummary? = null
) {
    val orderStatus: OrderStatus
        get() = OrderStatus.entries.find {
            it.name.equals(status.trim(), ignoreCase = true)
        } ?: OrderStatus.UNKNOWN

    val effectiveDisplayStatusLabel: String
        get() {
            val rawShip = deliverySummary?.rawShipmentStatus
            return if (!rawShip.isNullOrBlank()) {
                orderStatusLabel(rawShip)
            } else if (deliverySummary?.needsReconciliation == true) {
                "Cần đối soát vận đơn"
            } else if (deliverySummary?.isCreationInProgress == true) {
                "Đang tạo vận đơn"
            } else {
                orderStatusLabel(status)
            }
        }
}
