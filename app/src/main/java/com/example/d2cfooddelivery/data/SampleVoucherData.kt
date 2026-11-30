package com.example.d2cfooddelivery.data

import com.example.d2cfooddelivery.model.DiscountType
import com.example.d2cfooddelivery.model.Voucher
import java.util.GregorianCalendar

object SampleVoucherData {

    private val expiry = GregorianCalendar(
        2027, 11, 31, 23, 59, 59
    ).timeInMillis

    val vouchers = listOf(
        Voucher(
            code = "WELCOME10",
            description = "Giảm 10%, tối đa 30.000đ",
            type = DiscountType.PERCENT,
            value = 10,
            minSubtotal = 50000,
            maxDiscount = 30000,
            expiresAtMillis = expiry,
            usageLimit = 100
        ),
        Voucher(
            code = "SAVE20K",
            description = "Giảm 20.000đ cho đơn từ 100.000đ",
            type = DiscountType.FIXED,
            value = 20000,
            minSubtotal = 100000,
            expiresAtMillis = expiry,
            usageLimit = 50
        )
    )

    fun findByCode(code: String): Voucher? {
        return vouchers.find {
            it.code.equals(code.trim(), ignoreCase = true)
        }
    }
}
