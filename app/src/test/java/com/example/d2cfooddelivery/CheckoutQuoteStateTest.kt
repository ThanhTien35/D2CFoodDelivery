package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.model.ShippingQuote
import com.example.d2cfooddelivery.network.OrderItemRequest
import com.example.d2cfooddelivery.network.ParsedApiError
import com.example.d2cfooddelivery.viewmodel.CheckoutQuoteCoordinator
import com.example.d2cfooddelivery.viewmodel.CheckoutQuoteSnapshot
import com.example.d2cfooddelivery.viewmodel.CheckoutQuoteState
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class CheckoutQuoteStateTest {

    private class FakeClock(var nowMs: Long = 1_000_000L)

    private fun baseSnapshot(
        customerName: String = "Nguyen Van A",
        phone: String = "0901234567",
        address: String = "227 Nguyen Van Cu, Quan 5",
        paymentMethod: String = "COD",
        voucherCode: String? = "WELCOME10",
        items: List<OrderItemRequest> = listOf(
            OrderItemRequest(foodId = 1, sizeId = 2, toppingIds = listOf(1), note = "It cay", quantity = 2)
        )
    ) = CheckoutQuoteSnapshot(
        customerId = "customer-demo",
        customerName = customerName,
        phone = phone,
        address = address,
        lat = null,
        lng = null,
        paymentMethod = paymentMethod,
        voucherCode = voucherCode,
        items = items
    )

    private fun sampleQuote(
        quoteId: String = "q_real_1",
        fee: Int = 20000,
        expiresAtEpochMs: Long = 1_300_000L
    ) = ShippingQuote(
        quoteId = quoteId,
        provider = "AhaMove",
        environment = "AHAMOVE_STAGING",
        zoneId = null,
        fee = fee,
        isMock = false,
        serviceId = "SGN-BIKE",
        subtotal = 140000,
        discount = 14000,
        netGoodsValue = 126000,
        total = 126000 + fee,
        codAmount = 126000,
        providerPaymentMethod = "CASH_BY_RECIPIENT",
        quotedAtEpochMs = 1_000_000L,
        expiresAtEpochMs = expiresAtEpochMs,
        addressVerificationStatus = "ADDRESS_ONLY_UNVERIFIED"
    )

    @Test
    fun initialAndLoadingAndErrorStates_disallowOrderSubmission() {
        val clock = FakeClock()
        val coordinator = CheckoutQuoteCoordinator { clock.nowMs }
        val snap = baseSnapshot()

        // 1. Initial state
        assertTrue(coordinator.state is CheckoutQuoteState.Idle)
        assertFalse(coordinator.canSubmitOrder(snap, storeAccepting = true))

        // 2. Loading state
        val reqId = coordinator.beginQuoteRequest(snap)
        assertTrue(coordinator.state is CheckoutQuoteState.Loading)
        assertFalse(coordinator.canSubmitOrder(snap, storeAccepting = true))

        // 4. Error state
        coordinator.onQuoteError(
            reqId,
            snap.fingerprint(),
            ParsedApiError(httpStatus = 504, code = "PROVIDER_TIMEOUT", message = "Timeout")
        )
        assertTrue(coordinator.state is CheckoutQuoteState.Error)
        assertFalse(coordinator.canSubmitOrder(snap, storeAccepting = true))
    }

    @Test
    fun validQuoteAllowsSubmit_andExactExpirationBoundaryDisallowsSubmit() {
        val clock = FakeClock(1_000_000L)
        val coordinator = CheckoutQuoteCoordinator { clock.nowMs }
        val snap = baseSnapshot()

        val reqId = coordinator.beginQuoteRequest(snap)
        coordinator.onQuoteSuccess(reqId, snap.fingerprint(), sampleQuote(expiresAtEpochMs = 1_300_000L))

        // 3. Valid quote allows submit
        assertTrue(coordinator.state is CheckoutQuoteState.Success)
        assertTrue(coordinator.canSubmitOrder(snap, storeAccepting = true))

        // 1ms before expiry -> still valid
        clock.nowMs = 1_299_999L
        assertFalse(coordinator.checkExpiration())
        assertTrue(coordinator.canSubmitOrder(snap, storeAccepting = true))

        // 5 & 6. Exact expiration boundary (now == expiresAtEpochMs) -> expired
        clock.nowMs = 1_300_000L
        assertFalse(coordinator.canSubmitOrder(snap, storeAccepting = true))
        assertTrue(coordinator.checkExpiration())
        val st = coordinator.state as CheckoutQuoteState.StaleOrExpired
        assertTrue(st.isExpired)
        assertTrue(coordinator.tryAcquireOrderSubmission(snap, storeAccepting = true).isFailure)
    }

    @Test
    fun inputChangesInvalidateQuoteAcrossAllBoundFields() {
        val clock = FakeClock(1_000_000L)
        val mutations = listOf(
            baseSnapshot(address = "999 Le Loi"), // 7. address
            baseSnapshot(customerName = "Tran Thi B"), // 8. name
            baseSnapshot(phone = "0988888888"), // 9. phone
            baseSnapshot(items = listOf(OrderItemRequest(1, 2, listOf(1), "It cay", 3))), // 10. quantity
            baseSnapshot(items = listOf(OrderItemRequest(1, 1, listOf(1, 2), "It cay", 2))), // 11. size/topping
            baseSnapshot(voucherCode = null), // 12. voucher
            baseSnapshot(paymentMethod = "MOCK_PREPAID") // 13. payment method
        )

        for (mutated in mutations) {
            val coordinator = CheckoutQuoteCoordinator { clock.nowMs }
            val initial = baseSnapshot()
            val reqId = coordinator.beginQuoteRequest(initial)
            coordinator.onQuoteSuccess(reqId, initial.fingerprint(), sampleQuote())
            assertTrue(coordinator.canSubmitOrder(initial, storeAccepting = true))

            coordinator.invalidateForInputChange(mutated)
            assertTrue(coordinator.state is CheckoutQuoteState.StaleOrExpired)
            assertFalse(coordinator.canSubmitOrder(mutated, storeAccepting = true))
            assertFalse(coordinator.canSubmitOrder(initial, storeAccepting = true))
        }
    }

    @Test
    fun staleResponseAndStaleErrorProtection_andPendingResponseAfterInvalidation() {
        val clock = FakeClock(1_000_000L)
        val coordinator = CheckoutQuoteCoordinator { clock.nowMs }

        val snapA = baseSnapshot(address = "Addr A")
        val snapB = baseSnapshot(address = "Addr B")

        val reqA = coordinator.beginQuoteRequest(snapA)
        val reqB = coordinator.beginQuoteRequest(snapB)

        val quoteB = sampleQuote(quoteId = "q_B", fee = 25000)
        val quoteA = sampleQuote(quoteId = "q_A", fee = 15000)

        // Request B finishes first
        coordinator.onQuoteSuccess(reqB, snapB.fingerprint(), quoteB)
        assertEquals("q_B", (coordinator.state as CheckoutQuoteState.Success).quote.quoteId)

        // 14. Request A finishes AFTER B -> MUST NOT overwrite quote B
        coordinator.onQuoteSuccess(reqA, snapA.fingerprint(), quoteA)
        assertEquals("q_B", (coordinator.state as CheckoutQuoteState.Success).quote.quoteId)

        // 15. Error from old request A -> MUST NOT overwrite quote B
        coordinator.onQuoteError(
            reqA,
            snapA.fingerprint(),
            ParsedApiError(httpStatus = 504, code = "PROVIDER_TIMEOUT", message = "Old timeout")
        )
        assertEquals("q_B", (coordinator.state as CheckoutQuoteState.Success).quote.quoteId)

        // 16. Pending request C invalidated by input change -> late response C MUST NOT restore quote
        val snapC = baseSnapshot(address = "Addr C")
        val reqC = coordinator.beginQuoteRequest(snapC)
        val snapD = baseSnapshot(address = "Addr D")
        coordinator.invalidateForInputChange(snapD)
        coordinator.onQuoteSuccess(reqC, snapC.fingerprint(), sampleQuote(quoteId = "q_C"))
        assertFalse(coordinator.state is CheckoutQuoteState.Success)
    }

    @Test
    fun doubleSubmissionProtection_blocksConcurrentSubmission_andHandlesQuotePriceChanged() {
        val clock = FakeClock(1_000_000L)
        val coordinator = CheckoutQuoteCoordinator { clock.nowMs }
        val snap = baseSnapshot()
        val reqId = coordinator.beginQuoteRequest(snap)
        coordinator.onQuoteSuccess(reqId, snap.fingerprint(), sampleQuote())

        // 17. First acquire succeeds, second acquire while submitting fails
        val first = coordinator.tryAcquireOrderSubmission(snap, storeAccepting = true)
        assertTrue(first.isSuccess)
        assertTrue(coordinator.isSubmittingOrder)

        val second = coordinator.tryAcquireOrderSubmission(snap, storeAccepting = true)
        assertTrue(second.isFailure)

        // QUOTE_PRICE_CHANGED releases lock and invalidates quote
        coordinator.onOrderFailure(
            ParsedApiError(httpStatus = 409, code = "QUOTE_PRICE_CHANGED", message = "Giá đơn hàng đã thay đổi")
        )
        assertFalse(coordinator.isSubmittingOrder)
        assertTrue(coordinator.state is CheckoutQuoteState.StaleOrExpired)
        assertFalse(coordinator.canSubmitOrder(snap, storeAccepting = true))
    }
}
