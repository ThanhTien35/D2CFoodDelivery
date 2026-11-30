package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.data.toDemoOrder
import com.example.d2cfooddelivery.model.DeliveryCreationState
import com.example.d2cfooddelivery.model.LocalShipmentStatus
import com.example.d2cfooddelivery.model.OrderStatus
import com.example.d2cfooddelivery.model.ShipmentProvenance
import com.example.d2cfooddelivery.network.OrderDto
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class OrderDeliverySummaryTest {

    private fun baseOrderDto(
        status: String = "READY",
        shipmentStatus: String? = null,
        shipmentProvider: String? = null,
        shipmentEnv: String? = null,
        providerOrderId: String? = null,
        creationState: String? = null,
        hasShipment: Boolean? = null,
        blocked: Boolean? = null
    ) = OrderDto(
        id = 1,
        customerId = "customer-demo",
        customerName = "Test",
        phone = "0900000001",
        address = "227 Nguyen Van Cu",
        zoneId = "AHAMOVE",
        paymentMethod = "COD",
        status = status,
        rejectionReason = null,
        subtotal = 45000,
        discount = 0,
        shippingFee = 21000,
        total = 66000,
        voucherCode = null,
        shippingProvider = shipmentProvider,
        shippingEnvironment = shipmentEnv,
        shipmentStatus = shipmentStatus,
        shipmentProvider = shipmentProvider,
        shipmentEnvironment = shipmentEnv,
        providerOrderId = providerOrderId,
        deliveryCreationState = creationState,
        hasShipment = hasShipment,
        deliveryActionBlocked = blocked,
        createdAt = "2026-11-26T05:15:09",
        updatedAt = "2026-11-26T05:15:09",
        items = emptyList()
    )

    @Test
    fun `READY order with SEARCHING_DRIVER shipment displays searching driver and blocks new dispatch`() {
        val order = baseOrderDto(
            status = "READY",
            shipmentStatus = "SEARCHING_DRIVER",
            shipmentProvider = "AhaMove",
            shipmentEnv = "AHAMOVE_STAGING",
            providerOrderId = "26STG1",
            creationState = "CREATED",
            hasShipment = true,
            blocked = true
        ).toDemoOrder()

        val summary = order.deliverySummary!!
        assertTrue(summary.hasSummaryData)
        assertTrue(summary.canViewExistingShipment)
        assertTrue(summary.isEffectiveDispatchBlocked)
        assertEquals(LocalShipmentStatus.SEARCHING_DRIVER, summary.shipmentStatus)
        assertEquals(ShipmentProvenance.AHAMOVE_STAGING, summary.provenance)
        assertEquals("Đang tìm tài xế", order.effectiveDisplayStatusLabel)
        assertEquals(OrderStatus.READY, order.orderStatus)
    }

    @Test
    fun `UNKNOWN_OUTCOME and RECONCILIATION_CONFLICT without shipment block dispatch and require reconciliation`() {
        val unknown = baseOrderDto(
            status = "READY",
            creationState = "UNKNOWN_OUTCOME",
            hasShipment = false,
            blocked = true
        ).toDemoOrder()
        assertTrue(unknown.deliverySummary!!.needsReconciliation)
        assertTrue(unknown.deliverySummary!!.isEffectiveDispatchBlocked)
        assertFalse(unknown.deliverySummary!!.canViewExistingShipment)
        assertEquals("Cần đối soát vận đơn", unknown.effectiveDisplayStatusLabel)

        val conflict = baseOrderDto(
            status = "READY",
            creationState = "RECONCILIATION_CONFLICT",
            hasShipment = false,
            blocked = true
        ).toDemoOrder()
        assertTrue(conflict.deliverySummary!!.needsReconciliation)
        assertTrue(conflict.deliverySummary!!.isEffectiveDispatchBlocked)
    }

    @Test
    fun `missing summary fields fail closed and unknown status never falls back to PENDING`() {
        val missing = baseOrderDto(status = "WEIRD_FUTURE_STATUS").toDemoOrder()
        assertNotNull(missing.deliverySummary)
        assertFalse(missing.deliverySummary!!.hasSummaryData)
        assertTrue(missing.deliverySummary!!.isEffectiveDispatchBlocked)
        assertEquals(OrderStatus.UNKNOWN, missing.orderStatus)

        val returned = baseOrderDto(status = "RETURNED").toDemoOrder()
        assertEquals(OrderStatus.RETURNED, returned.orderStatus)
        assertEquals("Đã hoàn hàng", returned.effectiveDisplayStatusLabel)

        val unverified = baseOrderDto(status = "COMPLETED_UNVERIFIED").toDemoOrder()
        assertEquals(OrderStatus.COMPLETED_UNVERIFIED, unverified.orderStatus)
        assertEquals("Chưa xác nhận giao hàng thành công", unverified.effectiveDisplayStatusLabel)
    }

    @Test
    fun `PRECHECK_FAILED without shipment preserves safe dispatch eligibility`() {
        val precheckFailed = baseOrderDto(
            status = "READY",
            creationState = "PRECHECK_FAILED",
            hasShipment = false,
            blocked = false
        ).toDemoOrder()
        assertFalse(precheckFailed.deliverySummary!!.isEffectiveDispatchBlocked)
        assertEquals(DeliveryCreationState.PRECHECK_FAILED, precheckFailed.deliverySummary!!.creationState)
    }
}
