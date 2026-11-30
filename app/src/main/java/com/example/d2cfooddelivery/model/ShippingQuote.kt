package com.example.d2cfooddelivery.model

data class ShippingZone(
    val id: String,
    val name: String,
    val fee: Int
)

data class ShippingQuote(
    val quoteId: String,
    val provider: String,
    val environment: String? = null,
    val zoneId: String? = null,
    val fee: Int,
    val isMock: Boolean,
    val serviceId: String? = null,
    val subtotal: Int? = null,
    val discount: Int? = null,
    val netGoodsValue: Int? = null,
    val total: Int? = null,
    val codAmount: Int? = null,
    val providerPaymentMethod: String? = null,
    val distanceKm: Double? = null,
    val durationSeconds: Int? = null,
    val totalFee: Int? = null,
    val totalPrice: Int? = null,
    val feeSourceField: String? = null,
    val quotedAt: String? = null,
    val expiresAt: String? = null,
    val quotedAtEpochMs: Long? = null,
    val expiresAtEpochMs: Long? = null,
    val addressVerificationStatus: String? = null
) {
    fun isExpired(nowEpochMs: Long = System.currentTimeMillis()): Boolean {
        val exp = expiresAtEpochMs ?: return false
        return nowEpochMs >= exp
    }
}
