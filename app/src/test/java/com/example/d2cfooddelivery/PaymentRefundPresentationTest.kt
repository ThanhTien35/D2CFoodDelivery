package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.model.OrderPaymentSummary
import com.example.d2cfooddelivery.model.PaymentStatus
import com.example.d2cfooddelivery.model.RefundStatus
import com.example.d2cfooddelivery.viewmodel.RefundOperationCoordinator
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PaymentRefundPresentationTest {

    @Test
    fun coordinator_blocksDuplicateConcurrentRefundForSameOrder_andAllowsDifferentOrders() {
        val coordinator = RefundOperationCoordinator()
        val token1 = coordinator.tryBegin(101)
        assertNotNull(token1)
        assertTrue(coordinator.isOrderInFlight(101))

        // Duplicate tap on same order must be rejected
        assertNull(coordinator.tryBegin(101))

        // Different order is allowed independently
        val token2 = coordinator.tryBegin(102)
        assertNotNull(token2)

        assertTrue(coordinator.finish(101, token1!!))
        assertFalse(coordinator.isOrderInFlight(101))
        assertTrue(coordinator.isOrderInFlight(102))
    }

    @Test
    fun coordinator_resetSession_invalidatesInFlightTokens() {
        val coordinator = RefundOperationCoordinator()
        val oldToken = coordinator.tryBegin(205)!!
        coordinator.resetSession()

        assertFalse(coordinator.isOrderInFlight(205))
        // Stale completion from old session must return false
        assertFalse(coordinator.finish(205, oldToken))
    }

    @Test
    fun simulatedLabels_explicitlyIndicateSimulatedNature() {
        val paid = OrderPaymentSummary(
            paymentMethod = "MOCK_PREPAID",
            paymentStatus = PaymentStatus.PAID_SIMULATED,
            paidAmount = 50000,
            paymentIsSimulated = true,
            hasPaymentContractFields = true
        )
        assertTrue(paid.paymentMethodLabel.contains("mô phỏng", ignoreCase = true))
        assertTrue(paid.paymentStatusDisplayLabel.contains("mô phỏng", ignoreCase = true))

        val refunded = paid.copy(
            paymentStatus = PaymentStatus.REFUNDED_SIMULATED,
            refundStatus = RefundStatus.SUCCEEDED,
            refundAmount = 50000,
            refundedAmount = 50000
        )
        assertTrue(refunded.refundStatusDisplayLabel!!.contains("mô phỏng", ignoreCase = true))
        assertEquals(50000, refunded.refundedAmount)
    }
}
