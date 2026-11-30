package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.data.toDemoOrder
import com.example.d2cfooddelivery.model.LocalShipmentStatus
import com.example.d2cfooddelivery.network.OrderDto
import com.example.d2cfooddelivery.viewmodel.OrderSessionCoordinator
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class OrderRefreshReliabilityTest {

    private fun sampleOrder(
        id: Int = 1,
        status: String = "READY",
        shipmentStatus: String? = "SEARCHING_DRIVER"
    ) = OrderDto(
        id = id,
        customerId = "customer-demo",
        customerName = "Cust",
        phone = "0900000001",
        address = "Addr",
        zoneId = "AHAMOVE",
        paymentMethod = "COD",
        status = status,
        rejectionReason = null,
        subtotal = 45000,
        discount = 0,
        shippingFee = 21000,
        total = 66000,
        voucherCode = null,
        shippingProvider = "AhaMove",
        shippingEnvironment = "AHAMOVE_STAGING",
        shipmentStatus = shipmentStatus,
        shipmentProvider = "AhaMove",
        shipmentEnvironment = "AHAMOVE_STAGING",
        providerOrderId = "26U91ETY",
        deliveryCreationState = null,
        hasShipment = true,
        deliveryActionBlocked = true,
        createdAt = "2026-11-26T10:00:00",
        updatedAt = "2026-11-26T10:00:00",
        items = emptyList()
    ).toDemoOrder()

    @Test
    fun `R01 R03 merchant refresh updates shipment CANCELLED while preserving READY order`() {
        val coord = OrderSessionCoordinator()
        coord.startSession("Merchant", null)

        val (s1, g1) = coord.beginRefresh()
        assertTrue(coord.applyOrders(s1, null, listOf(sampleOrder(1, "READY", "SEARCHING_DRIVER")), g1))
        assertEquals(LocalShipmentStatus.SEARCHING_DRIVER, coord.state.orders.first().deliverySummary?.shipmentStatus)

        val (s2, g2) = coord.beginRefresh()
        assertTrue(coord.applyOrders(s2, null, listOf(sampleOrder(1, "READY", "CANCELLED")), g2))
        val updated = coord.state.orders.first()
        assertEquals("READY", updated.status)
        assertEquals(LocalShipmentStatus.CANCELLED, updated.deliverySummary?.shipmentStatus)
        assertTrue(updated.deliverySummary?.canViewExistingShipment == true)
    }

    @Test
    fun `R04 older refresh response cannot overwrite newer result or apply error`() {
        val coord = OrderSessionCoordinator()
        coord.startSession("Merchant", null)
        val (_, g1) = coord.beginRefresh()
        val (s2, g2) = coord.beginRefresh()

        assertTrue(coord.applyOrders(s2, null, listOf(sampleOrder(1, "READY", "CANCELLED")), g2))
        // Stale g1 arrives late
        assertFalse(coord.applyOrders(s2, null, listOf(sampleOrder(1, "READY", "SEARCHING_DRIVER")), g1))
        assertFalse(coord.shouldApplyError(s2, g1))
        assertEquals(LocalShipmentStatus.CANCELLED, coord.state.orders.first().deliverySummary?.shipmentStatus)
    }

    @Test
    fun `R05 previous session response cannot alter current session orders or errors`() {
        val coord = OrderSessionCoordinator()
        val merchantSid = coord.startSession("Merchant", null)
        val (_, merchantGen) = coord.beginRefresh()

        coord.clearSession()
        val customerSid = coord.startSession("Customer", "customer-demo")
        assertTrue(customerSid != merchantSid)

        assertFalse(coord.applyOrders(merchantSid, null, listOf(sampleOrder()), merchantGen))
        assertFalse(coord.shouldApplyError(merchantSid, merchantGen))
        assertTrue(coord.state.orders.isEmpty())
    }
}
