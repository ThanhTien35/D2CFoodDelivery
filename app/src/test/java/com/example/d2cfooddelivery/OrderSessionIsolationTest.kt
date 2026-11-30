package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.model.DemoOrder
import com.example.d2cfooddelivery.viewmodel.OrderSessionCoordinator
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class OrderSessionIsolationTest {

    private fun sampleOrder(id: String) = DemoOrder(
        id = id,
        createdAt = 1000L,
        customerName = "Cust",
        phone = "0900000001",
        address = "Addr",
        zoneName = "AHAMOVE",
        paymentMethod = "COD",
        items = emptyList(),
        subtotal = 45000,
        voucherCode = null,
        discount = 0,
        shippingFee = 21000,
        total = 66000,
        status = "READY"
    )

    @Test
    fun `merchant logout clears orders and rejects stale responses from previous session`() {
        val coord = OrderSessionCoordinator()
        val merchantSid = coord.startSession("Merchant", null)
        assertTrue(coord.applyOrders(merchantSid, null, listOf(sampleOrder("1"))))
        assertEquals(1, coord.state.orders.size)

        // Logout -> clears cache immediately
        coord.clearSession()
        assertTrue(coord.state.orders.isEmpty())
        assertNull(coord.findOrderInActiveScope("1"))

        // Switch to Customer
        val custSid = coord.startSession("Customer", "customer-demo")
        assertTrue(coord.state.orders.isEmpty())

        // Stale response from Merchant session must be discarded
        assertFalse(coord.applyOrders(merchantSid, null, listOf(sampleOrder("1"))))
        assertTrue(coord.state.orders.isEmpty())

        // Empty customer response keeps history empty
        assertTrue(coord.applyOrders(custSid, "customer-demo", emptyList()))
        assertTrue(coord.state.orders.isEmpty())
    }

    @Test
    fun `switching between Customer A and Customer B isolates orders`() {
        val coord = OrderSessionCoordinator()
        val sidA = coord.startSession("Customer", "customer-a")
        assertTrue(coord.applyOrders(sidA, "customer-a", listOf(sampleOrder("10"))))
        assertEquals("10", coord.findOrderInActiveScope("10")?.id)

        val sidB = coord.startSession("Customer", "customer-b")
        assertNull(coord.findOrderInActiveScope("10"))
        assertFalse(coord.applyOrders(sidA, "customer-a", listOf(sampleOrder("10"))))
        assertTrue(coord.applyOrders(sidB, "customer-b", listOf(sampleOrder("20"))))
        assertNull(coord.findOrderInActiveScope("10"))
        assertEquals("20", coord.findOrderInActiveScope("20")?.id)
    }
}
