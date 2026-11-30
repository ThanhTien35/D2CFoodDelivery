package com.example.d2cfooddelivery.util

import com.example.d2cfooddelivery.model.DiscountType
import com.example.d2cfooddelivery.model.Voucher
import com.example.d2cfooddelivery.model.VoucherResult

data class CheckoutSummary(
    val subtotal: Int,
    val discount: Int,
    val shippingFee: Int,
    val total: Int
)

object CheckoutCalculator {

    fun validateVoucher(
        code: String,
        subtotal: Int,
        usedCount: Int,
        voucher: Voucher?,
        now: Long = System.currentTimeMillis()
    ): VoucherResult {

        if (code.isBlank()) {
            return VoucherResult(
                message = "Vui lòng nhập mã giảm giá"
            )
        }

        if (voucher == null) {
            return VoucherResult(
                message = "Mã giảm giá không tồn tại"
            )
        }

        if (now > voucher.expiresAtMillis) {
            return VoucherResult(
                message = "Mã giảm giá đã hết hạn"
            )
        }

        if (usedCount >= voucher.usageLimit) {
            return VoucherResult(
                message = "Mã giảm giá đã hết lượt sử dụng"
            )
        }

        if (subtotal < voucher.minSubtotal) {
            return VoucherResult(
                message = "Đơn hàng chưa đạt giá trị tối thiểu"
            )
        }

        val rawDiscount = when (voucher.type) {
            DiscountType.PERCENT ->
                subtotal.toLong() * voucher.value / 100

            DiscountType.FIXED ->
                voucher.value.toLong()
        }

        val discount = rawDiscount
            .coerceAtLeast(0L)
            .coerceAtMost(
                (voucher.maxDiscount ?: Int.MAX_VALUE).toLong()
            )
            .coerceAtMost(subtotal.toLong())
            .toInt()

        return VoucherResult(
            voucher = voucher,
            discount = discount,
            message = "Áp dụng mã thành công",
            valid = true
        )
    }

    fun calculate(
        subtotal: Int,
        discount: Int,
        shippingFee: Int
    ): CheckoutSummary {
        require(subtotal >= 0)
        require(shippingFee >= 0)

        val safeDiscount = discount.coerceIn(0, subtotal)

        val total = subtotal.toLong() -
            safeDiscount + shippingFee

        require(total <= Int.MAX_VALUE)

        return CheckoutSummary(
            subtotal = subtotal,
            discount = safeDiscount,
            shippingFee = shippingFee,
            total = total.toInt()
        )
    }
}
