package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.model.DeliveryCreationState
import com.example.d2cfooddelivery.model.DeliveryError
import com.example.d2cfooddelivery.model.DeliveryErrorCategory
import com.example.d2cfooddelivery.model.DeliveryShipment
import com.example.d2cfooddelivery.model.DeliveryTracking
import com.example.d2cfooddelivery.model.DemoOrder
import com.example.d2cfooddelivery.model.DriverMetadata
import com.example.d2cfooddelivery.model.FeeReconciliationStatus
import com.example.d2cfooddelivery.model.LocalShipmentStatus
import com.example.d2cfooddelivery.model.OrderDeliverySummary
import com.example.d2cfooddelivery.model.ReconciliationResult
import com.example.d2cfooddelivery.model.ShipmentProvenance
import com.example.d2cfooddelivery.model.ShippingProvenance
import com.example.d2cfooddelivery.model.SyncShipmentResult
import com.example.d2cfooddelivery.viewmodel.DeliveryPhase
import com.example.d2cfooddelivery.viewmodel.DeliveryUiCoordinator
import com.example.d2cfooddelivery.viewmodel.isMockDriverAllowed
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class DeliveryUiStateTest {

    private fun sampleOrder(
        id: Int = 1,
        status: String = "READY",
        provenance: ShippingProvenance = ShippingProvenance.REAL_ESTIMATE,
        provider: String? = "AhaMove",
        env: String? = "AHAMOVE_STAGING"
    ) = DemoOrder(
        id = id.toString(),
        createdAt = 1000L,
        customerName = "Test Customer",
        phone = "0900000001",
        address = "227 Nguyen Van Cu",
        zoneName = "AHAMOVE",
        paymentMethod = "COD",
        items = emptyList(),
        subtotal = 45000,
        voucherCode = null,
        discount = 0,
        shippingFee = 21000,
        total = 66000,
        status = status,
        isMock = provenance != ShippingProvenance.REAL_ESTIMATE,
        shippingProvenance = provenance,
        shippingProvider = provider,
        shippingEnvironment = env
    )

    private fun sampleShipment(
        orderId: Int = 1,
        provenance: ShipmentProvenance = ShipmentProvenance.AHAMOVE_STAGING,
        status: LocalShipmentStatus = LocalShipmentStatus.SEARCHING_DRIVER,
        rawStatus: String = "SEARCHING_DRIVER",
        rawProviderStatus: String? = "ASSIGNING",
        providerOrderId: String? = "26TEST1",
        feeRecon: FeeReconciliationStatus = FeeReconciliationStatus.MATCHED,
        providerFee: Int? = 21000
    ) = DeliveryShipment(
        id = 1,
        orderId = orderId,
        provenance = provenance,
        provider = if (provenance == ShipmentProvenance.LOCAL_MOCK) "Mock Delivery" else "AhaMove",
        providerEnvironment = if (provenance == ShipmentProvenance.LOCAL_MOCK) "MOCK_DEMO" else "AHAMOVE_STAGING",
        trackingCode = if (provenance == ShipmentProvenance.LOCAL_MOCK) "D2C-MOCK-000001" else "D2C-1-REF",
        creationAttemptRef = if (provenance == ShipmentProvenance.LOCAL_MOCK) null else "D2C-1-REF",
        providerOrderId = providerOrderId,
        localStatus = status,
        rawLocalStatus = rawStatus,
        rawProviderStatus = rawProviderStatus,
        trustedTrackingUrl = null,
        driver = DriverMetadata(null, null, null, null),
        pickupName = "Store",
        pickupPhone = "0900000000",
        pickupAddress = "Pickup",
        recipientName = "Customer",
        recipientPhone = "0900000001",
        recipientAddress = "Dropoff",
        deliveryNote = "",
        codAmount = 45000,
        providerFeeSnapshot = providerFee,
        feeReconciliationStatus = feeRecon,
        createdAt = "2026-11-26T05:15:09"
    )

    @Test
    fun `existing shipment loads cleanly, blocks new create, and shows searching driver with null driver fields`() {
        val coord = DeliveryUiCoordinator()
        val order = sampleOrder(1, "READY")
        val token = coord.beginLoadShipment(1, order)!!
        assertEquals(DeliveryPhase.LOADING_EXISTING, coord.state.phase)

        val ship = sampleShipment(1)
        coord.onLoadShipmentSuccess(1, token, ship)
        assertEquals(DeliveryPhase.SEARCHING_DRIVER, coord.state.phase)
        assertNotNull(coord.state.shipment)
        assertNull(coord.beginCallShipper(1))
    }

    @Test
    fun `ready state allows explicit dispatch and blocks double tap`() {
        val coord = DeliveryUiCoordinator()
        val order = sampleOrder(1, "READY")
        val loadToken = coord.beginLoadShipment(1, order)!!
        coord.onLoadShipmentError(1, loadToken, DeliveryError(404, null, "Not found", DeliveryErrorCategory.OTHER))
        assertEquals(DeliveryPhase.READY_FOR_DISPATCH, coord.state.phase)

        val callToken1 = coord.beginCallShipper(1)
        assertNotNull(callToken1)
        assertEquals(DeliveryPhase.SUBMITTING, coord.state.phase)
        assertNull(coord.beginCallShipper(1))
        assertNull(coord.beginReconcile(1))
    }

    @Test
    fun `switching order resets state and rejects stale responses`() {
        val coord = DeliveryUiCoordinator()
        val tokenOrder1 = coord.beginLoadShipment(1, sampleOrder(1))!!
        coord.selectOrder(2, sampleOrder(2))
        assertEquals(2, coord.state.orderId)
        assertNull(coord.state.shipment)

        // Stale response for order 1 must be ignored
        coord.onLoadShipmentSuccess(1, tokenOrder1, sampleShipment(1))
        assertEquals(2, coord.state.orderId)
        assertNull(coord.state.shipment)
    }

    @Test
    fun `cancellation and transport timeout preserve uncertainty and GET 404 does not clear it`() {
        val coord = DeliveryUiCoordinator()
        val loadToken = coord.beginLoadShipment(1, sampleOrder(1))!!
        coord.onLoadShipmentError(1, loadToken, DeliveryError(404, null, "Not found", DeliveryErrorCategory.OTHER))

        val callToken = coord.beginCallShipper(1)!!
        coord.onCallShipperCancelled(1, callToken)
        assertTrue(coord.state.hasUncertainOutcome)
        assertEquals(DeliveryPhase.UNKNOWN_OUTCOME, coord.state.phase)
        assertNull(coord.beginCallShipper(1))

        // GET /shipment 404 must NOT clear uncertainty
        val reloadToken = coord.beginLoadShipment(1, sampleOrder(1))!!
        coord.onLoadShipmentError(1, reloadToken, DeliveryError(404, null, "Not found", DeliveryErrorCategory.OTHER))
        assertTrue(coord.state.hasUncertainOutcome)
        assertEquals(DeliveryPhase.UNKNOWN_OUTCOME, coord.state.phase)
        assertNull(coord.beginCallShipper(1))
    }

    @Test
    fun `reconciliation outcomes update state safely without unlocking duplicate create`() {
        val coord = DeliveryUiCoordinator()
        val loadToken = coord.beginLoadShipment(1, sampleOrder(1))!!
        coord.onLoadShipmentError(1, loadToken, DeliveryError(404, null, "Not found", DeliveryErrorCategory.OTHER))
        val callToken = coord.beginCallShipper(1)!!
        coord.onCallShipperError(
            1,
            callToken,
            DeliveryError(504, "PROVIDER_TIMEOUT", "Timeout", DeliveryErrorCategory.CONFIGURATION_OR_TRANSPORT)
        )
        assertEquals(DeliveryPhase.UNKNOWN_OUTCOME, coord.state.phase)

        // Insufficient evidence
        val recToken1 = coord.beginReconcile(1)!!
        coord.onReconcileSuccess(
            1,
            recToken1,
            ReconciliationResult(1, DeliveryCreationState.UNKNOWN_OUTCOME, "UNKNOWN_OUTCOME", "D2C-1-REF", null, null, false, "INSUFFICIENT_CORROBORATING_METADATA", null)
        )
        assertEquals(DeliveryPhase.INSUFFICIENT_EVIDENCE, coord.state.phase)
        assertTrue(coord.state.hasUncertainOutcome)
        assertNull(coord.beginCallShipper(1))

        // Conflict
        val recToken2 = coord.beginReconcile(1)!!
        coord.onReconcileSuccess(
            1,
            recToken2,
            ReconciliationResult(1, DeliveryCreationState.RECONCILIATION_CONFLICT, "RECONCILIATION_CONFLICT", "D2C-1-REF", null, null, false, "Conflict", null)
        )
        assertEquals(DeliveryPhase.RECONCILIATION_CONFLICT, coord.state.phase)
        assertNull(coord.beginCallShipper(1))

        // Success
        val recToken3 = coord.beginReconcile(1)!!
        val ship = sampleShipment(1)
        coord.onReconcileSuccess(
            1,
            recToken3,
            ReconciliationResult(1, DeliveryCreationState.CREATED, "CREATED", "D2C-1-REF", "26TEST1", "ASSIGNING", true, "OK", ship)
        )
        assertEquals(DeliveryPhase.SEARCHING_DRIVER, coord.state.phase)
        assertFalse(coord.state.hasUncertainOutcome)
        assertNotNull(coord.state.shipment)
    }

    @Test
    fun `pre-create fee mismatch blocks continuation and preserves fees`() {
        val coord = DeliveryUiCoordinator()
        val order = sampleOrder(1, "READY")
        val loadToken = coord.beginLoadShipment(1, order)!!
        coord.onLoadShipmentError(1, loadToken, DeliveryError(404, null, "Not found", DeliveryErrorCategory.OTHER))
        val callToken = coord.beginCallShipper(1)!!
        coord.onCallShipperError(
            1,
            callToken,
            DeliveryError(409, "SHIPPING_FEE_CHANGED", "Fee changed", DeliveryErrorCategory.FEE_MISMATCH, originalFee = 21000, currentFee = 25000)
        )
        assertEquals(DeliveryPhase.FEE_MISMATCH_PRE_CREATE, coord.state.phase)
        assertEquals(21000, coord.state.error?.originalFee)
        assertEquals(25000, coord.state.error?.currentFee)
        assertEquals(66000, coord.state.order?.total)
    }

    @Test
    fun `mock driver guard blocks real, unknown, and conflicting provenance while allowing explicit local mock`() {
        val ahamoveOrder = sampleOrder(1, "DRIVER_ASSIGNED", ShippingProvenance.REAL_ESTIMATE, "AhaMove", "AHAMOVE_STAGING")
        val ahamoveShip = sampleShipment(1, ShipmentProvenance.AHAMOVE_STAGING, LocalShipmentStatus.DRIVER_ASSIGNED)
        assertFalse(isMockDriverAllowed(ahamoveOrder, ahamoveShip, null))

        val unknownShip = sampleShipment(2, ShipmentProvenance.UNKNOWN, LocalShipmentStatus.DRIVER_ASSIGNED, providerOrderId = null)
        assertFalse(isMockDriverAllowed(null, unknownShip, null))

        val mockOrder = sampleOrder(3, "DRIVER_ASSIGNED", ShippingProvenance.MOCK, "Mock Delivery", "MOCK_DEMO")
        val mockShip = sampleShipment(3, ShipmentProvenance.LOCAL_MOCK, LocalShipmentStatus.DRIVER_ASSIGNED, providerOrderId = null)
        assertTrue(isMockDriverAllowed(mockOrder, mockShip, null))

        // Conflicting: mock order + AhaMove tracking
        val ahamoveTracking = DeliveryTracking(
            orderId = 3,
            trackingCode = "D2C-3-REF",
            localStatus = LocalShipmentStatus.DRIVER_ASSIGNED,
            rawLocalStatus = "DRIVER_ASSIGNED",
            provenance = ShipmentProvenance.UNKNOWN,
            provider = "AhaMove",
            providerOrderId = "26TRK",
            rawProviderStatus = "ACCEPTED",
            trustedTrackingUrl = null,
            driver = DriverMetadata(null, null, null),
            events = emptyList()
        )
        assertFalse(isMockDriverAllowed(mockOrder, null, ahamoveTracking))
    }

    @Test
    fun `fresh coordinator recovers durable UNKNOWN_OUTCOME and PREPARING from OrderDeliverySummary even on GET 404`() {
        val unknownSummary = OrderDeliverySummary(
            hasSummaryData = true,
            hasShipment = false,
            deliveryActionBlocked = true,
            shipmentStatus = null,
            rawShipmentStatus = null,
            shipmentProvider = "AhaMove",
            shipmentEnvironment = "AHAMOVE_STAGING",
            providerOrderId = null,
            creationState = DeliveryCreationState.UNKNOWN_OUTCOME,
            rawCreationState = "UNKNOWN_OUTCOME",
            provenance = ShipmentProvenance.AHAMOVE_STAGING
        )
        val order = sampleOrder(10, "READY").copy(deliverySummary = unknownSummary)
        val freshCoord = DeliveryUiCoordinator()
        val loadToken = freshCoord.beginLoadShipment(10, order)!!
        freshCoord.onLoadShipmentError(10, loadToken, DeliveryError(404, null, "Not found", DeliveryErrorCategory.OTHER))

        assertTrue(freshCoord.state.hasUncertainOutcome)
        assertEquals(DeliveryPhase.UNKNOWN_OUTCOME, freshCoord.state.phase)
        assertNull(freshCoord.beginCallShipper(10))
    }

    @Test
    fun `manual sync blocks double tap, preserves shipment on error, and updates driver reassignment`() {
        val coord = DeliveryUiCoordinator()
        val order = sampleOrder(1, "READY")
        val loadToken = coord.beginLoadShipment(1, order)!!
        val initialShip = sampleShipment(1).copy(
            driver = DriverMetadata("Old Driver", null, null, "SUP-OLD")
        )
        coord.onLoadShipmentSuccess(1, loadToken, initialShip)

        val syncToken = coord.beginSyncShipment(1)!!
        assertEquals(DeliveryPhase.SYNCING, coord.state.phase)
        assertNull(coord.beginSyncShipment(1))

        // Sync error preserves existing Shipment
        coord.onSyncShipmentError(1, syncToken, DeliveryError(503, "PROVIDER_UNAVAILABLE", "Down", DeliveryErrorCategory.CONFIGURATION_OR_TRANSPORT))
        assertNotNull(coord.state.shipment)
        assertEquals("Old Driver", coord.state.shipment?.driver?.name)

        // Successful sync clearing driver on reassignment
        val syncToken2 = coord.beginSyncShipment(1)!!
        val reassignedShip = sampleShipment(1).copy(driver = DriverMetadata(null, null, null, null))
        coord.onSyncShipmentSuccess(
            1,
            syncToken2,
            SyncShipmentResult(
                orderId = 1,
                shipmentId = 1,
                providerOrderId = "26TEST1",
                previousStatus = LocalShipmentStatus.DRIVER_ASSIGNED,
                currentStatus = LocalShipmentStatus.SEARCHING_DRIVER,
                rawProviderStatus = "ASSIGNING",
                rawSubStatus = null,
                changed = true,
                eventCreated = true,
                lastSyncedAt = "2026-11-26T06:00:00",
                syncVersion = 2,
                driver = DriverMetadata(null, null, null, null),
                feeReconciliationStatus = FeeReconciliationStatus.MATCHED,
                discrepancyCode = null,
                shipment = reassignedShip
            )
        )
        assertEquals(DeliveryPhase.SEARCHING_DRIVER, coord.state.phase)
        assertNull(coord.state.shipment?.driver?.name)
        assertNull(coord.state.shipment?.driver?.supplierId)
    }
}
