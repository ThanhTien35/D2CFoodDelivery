package com.example.d2cfooddelivery.model

enum class DiscountType {
    PERCENT,
    FIXED
}

data class Voucher(
    val code: String,
    val description: String,
    val type: DiscountType,
    val value: Int,
    val minSubtotal: Int,
    val maxDiscount: Int? = null,
    val expiresAtMillis: Long,
    val usageLimit: Int
)

data class VoucherResult(
    val voucher: Voucher? = null,
    val discount: Int = 0,
    val message: String = "",
    val valid: Boolean = false
)
