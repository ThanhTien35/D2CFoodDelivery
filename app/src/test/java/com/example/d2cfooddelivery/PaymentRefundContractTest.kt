package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.data.toDemoOrder
import com.example.d2cfooddelivery.model.PaymentStatus
import com.example.d2cfooddelivery.model.RefundStatus
import com.example.d2cfooddelivery.network.OrderDto
import com.example.d2cfooddelivery.network.parseApiError
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import retrofit2.HttpException
import retrofit2.Response

class PaymentRefundContractTest {

    private fun baseOrderDto(
        paymentMethod: String = "MOCK_PREPAID",
        status: String = "PENDING",
        paymentStatus: String? = null,
        paidAmount: Int? = null,
        refundStatus: String? = null,
        refundAmount: Int? = null,
        refundedAmount: Int? = null,
        paymentIsSimulated: Boolean? = null,
        refundErrorCode: String? = null,
        refundCompletedAt: String? = null,
        refundActionAllowed: Boolean? = null
    ) = OrderDto(
        id = 42,
        customerId = "customer-demo",
        customerName = "Test Customer",
        phone = "0901234567",
        address = "123 Le Loi",
        zoneId = "near",
        paymentMethod = paymentMethod,
        status = status,
        rejectionReason = null,
        subtotal = 50000,
        discount = 5000,
        shippingFee = 15000,
        total = 60000,
        voucherCode = "TEST5K",
        paymentStatus = paymentStatus,
        paidAmount = paidAmount,
        refundStatus = refundStatus,
        refundAmount = refundAmount,
        refundedAmount = refundedAmount,
        paymentIsSimulated = paymentIsSimulated,
        refundErrorCode = refundErrorCode,
        refundCompletedAt = refundCompletedAt,
        refundActionAllowed = refundActionAllowed,
        createdAt = "2026-11-26T10:00:00Z",
        updatedAt = "2026-11-26T10:01:00Z",
        items = emptyList()
    )

    @Test
    fun codOrder_mapsToUnpaidWithoutRefundAction() {
        val order = baseOrderDto(
            paymentMethod = "COD",
            status = "REJECTED",
            paymentStatus = "UNPAID",
            paidAmount = 0,
            refundStatus = null,
            refundAmount = null,
            refundedAmount = null,
            paymentIsSimulated = false,
            refundActionAllowed = false
        ).toDemoOrder()

        val pay = order.paymentSummary!!
        assertTrue(pay.isCod)
        assertFalse(pay.isPrepaid)
        assertEquals(PaymentStatus.UNPAID, pay.paymentStatus)
        assertEquals(RefundStatus.NONE, pay.refundStatus)
        assertEquals(0, pay.paidAmount)
        assertNull(pay.refundAmount)
        assertNull(pay.refundedAmount)
        assertFalse(pay.paymentIsSimulated)
        assertFalse(pay.canRetryRefund)
        assertEquals(60000, order.total)
    }

    @Test
    fun mockPrepaidAutoRefundSucceeded_mapsAmountsAndPreservesOrderTotal() {
        val order = baseOrderDto(
            paymentMethod = "MOCK_PREPAID",
            status = "REFUNDED",
            paymentStatus = "REFUNDED_SIMULATED",
            paidAmount = 60000,
            refundStatus = "SUCCEEDED",
            refundAmount = 60000,
            refundedAmount = 60000,
            paymentIsSimulated = true,
            refundCompletedAt = "2026-11-26T10:05:00Z",
            refundActionAllowed = false
        ).toDemoOrder()

        val pay = order.paymentSummary!!
        assertEquals(PaymentStatus.REFUNDED_SIMULATED, pay.paymentStatus)
        assertEquals(RefundStatus.SUCCEEDED, pay.refundStatus)
        assertTrue(pay.isRefundSucceeded)
        assertEquals(60000, pay.paidAmount)
        assertEquals(60000, pay.refundAmount)
        assertEquals(60000, pay.refundedAmount)
        assertFalse(pay.canRetryRefund)
        assertEquals(60000, order.total)
    }

    @Test
    fun retryableFailure_allowsManualRetryAndDoesNotFabricateRefundedAmount() {
        val order = baseOrderDto(
            status = "REFUND_PENDING",
            paymentStatus = "REFUND_PENDING",
            paidAmount = 60000,
            refundStatus = "RETRYABLE_FAILURE",
            refundAmount = 60000,
            refundedAmount = 0,
            paymentIsSimulated = true,
            refundErrorCode = "MOCK_TRANSIENT_FAILURE",
            refundActionAllowed = true
        ).toDemoOrder()

        val pay = order.paymentSummary!!
        assertEquals(RefundStatus.RETRYABLE_FAILURE, pay.refundStatus)
        assertTrue(pay.canRetryRefund)
        assertFalse(pay.isPermanentFailure)
        assertFalse(pay.needsReconciliation)
        assertEquals(0, pay.refundedAmount)
    }

    @Test
    fun permanentFailure_andUnknownOutcome_neverAllowBlindRetry() {
        val perm = baseOrderDto(
            status = "REFUND_PENDING",
            paymentStatus = "REFUND_FAILED",
            paidAmount = 60000,
            refundStatus = "PERMANENT_FAILURE",
            refundAmount = 60000,
            refundedAmount = 0,
            refundErrorCode = "MOCK_PERMANENT_FAILURE",
            refundActionAllowed = false
        ).toDemoOrder().paymentSummary!!

        assertTrue(perm.isPermanentFailure)
        assertFalse(perm.canRetryRefund)

        val unknown = baseOrderDto(
            status = "REFUND_PENDING",
            paymentStatus = "REFUND_PENDING",
            paidAmount = 60000,
            refundStatus = "UNKNOWN_OUTCOME",
            refundAmount = 60000,
            refundedAmount = 0,
            refundErrorCode = "MOCK_UNKNOWN_OUTCOME",
            refundActionAllowed = false
        ).toDemoOrder().paymentSummary!!

        assertTrue(unknown.needsReconciliation)
        assertFalse(unknown.canRetryRefund)
    }

    @Test
    fun legacyUnverified_andUnknownWireStatus_failClosedSafely() {
        val legacy = baseOrderDto(
            paymentMethod = "MOCK_PREPAID",
            status = "REJECTED",
            paymentStatus = "LEGACY_UNVERIFIED",
            paidAmount = null,
            refundStatus = null,
            paymentIsSimulated = true,
            refundActionAllowed = false
        ).toDemoOrder().paymentSummary!!

        assertTrue(legacy.isLegacyUnverified)
        assertNull(legacy.paidAmount)
        assertFalse(legacy.canRetryRefund)

        val futureWire = baseOrderDto(
            paymentStatus = "FUTURE_NEW_STATUS",
            refundStatus = "FUTURE_REFUND_STATE",
            refundActionAllowed = true
        ).toDemoOrder().paymentSummary!!

        assertEquals(PaymentStatus.UNKNOWN, futureWire.paymentStatus)
        assertEquals(RefundStatus.UNKNOWN, futureWire.refundStatus)
        assertFalse(futureWire.isRefundSucceeded)
        assertFalse(futureWire.canRetryRefund)
    }

    @Test
    fun apiErrorFormatter_mapsRefundErrorCodes() {
        val codes = listOf(
            "PAYMENT_CAPTURE_NOT_VERIFIED",
            "REFUND_PERMANENT_FAILURE",
            "REFUND_RECONCILIATION_REQUIRED",
            "REFUND_IN_PROGRESS",
            "REFUND_RETRY_BACKOFF",
            "CONCURRENT_REFUND_CLAIM",
            "INCONSISTENT_PAYMENT_REFUND"
        )
        codes.forEach { code ->
            val body = """{"detail":{"code":"$code"}}"""
                .toResponseBody("application/json".toMediaType())
            val ex = HttpException(Response.error<Any>(409, body))
            val parsed = parseApiError(ex)
            assertEquals(code, parsed.code)
            assertTrue("Expected localized non-blank message for $code", parsed.message.isNotBlank())
        }
    }
}
