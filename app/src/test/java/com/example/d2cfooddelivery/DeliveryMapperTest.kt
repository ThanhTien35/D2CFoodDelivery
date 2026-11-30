package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.data.resolveShipmentProvenance
import com.example.d2cfooddelivery.data.toDemoOrder
import com.example.d2cfooddelivery.data.toDomain
import com.example.d2cfooddelivery.model.DeliveryCreationState
import com.example.d2cfooddelivery.model.FeeReconciliationStatus
import com.example.d2cfooddelivery.model.LocalShipmentStatus
import com.example.d2cfooddelivery.model.ShipmentProvenance
import com.example.d2cfooddelivery.model.ShippingProvenance
import com.example.d2cfooddelivery.model.validateTrustedTrackingUrl
import com.example.d2cfooddelivery.network.OrderDto
import com.example.d2cfooddelivery.network.ReconcileShipmentResponseDto
import com.example.d2cfooddelivery.network.ShipmentDto
import com.example.d2cfooddelivery.network.TrackingDto
import com.example.d2cfooddelivery.network.TrackingEventDto
import com.google.gson.Gson
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class DeliveryMapperTest {

    private val gson = Gson()

    @Test
    fun `parses real ASSIGNING response with all driver fields null and matched fee`() {
        val json = """
            {
              "id": 1,
              "order_id": 10,
              "provider": "AhaMove",
              "tracking_code": "D2C-10-ABC123",
              "status": "SEARCHING_DRIVER",
              "pickup_name": "Store",
              "pickup_phone": "0900000001",
              "pickup_address": "Pickup Addr",
              "recipient_name": "Customer",
              "recipient_phone": "0900000002",
              "recipient_address": "Dropoff Addr",
              "delivery_note": "Note",
              "cod_amount": 45000,
              "driver_name": null,
              "driver_phone": null,
              "driver_plate": null,
              "provider_order_id": "26TEST01",
              "provider_tracking_url": "https://expressstg.ahamove.com/s/TEST123",
              "provider_status": "ASSIGNING",
              "provider_environment": "AHAMOVE_STAGING",
              "provider_fee_snapshot": 21000,
              "provider_supplier_id": null,
              "creation_attempt_ref": "D2C-10-ABC123",
              "fee_reconciliation_status": "MATCHED",
              "last_provider_update_at": "2026-11-26T05:15:09",
              "created_at": "2026-11-26T05:15:09",
              "updated_at": "2026-11-26T05:15:09"
            }
        """.trimIndent()

        val domain = gson.fromJson(json, ShipmentDto::class.java).toDomain()

        assertEquals(ShipmentProvenance.AHAMOVE_STAGING, domain.provenance)
        assertEquals(LocalShipmentStatus.SEARCHING_DRIVER, domain.localStatus)
        assertEquals("ASSIGNING", domain.rawProviderStatus)
        assertEquals("26TEST01", domain.providerOrderId)
        assertEquals("https://expressstg.ahamove.com/s/TEST123", domain.trustedTrackingUrl)
        assertEquals(21000, domain.providerFeeSnapshot)
        assertEquals(FeeReconciliationStatus.MATCHED, domain.feeReconciliationStatus)
        assertNull(domain.driver.name)
        assertNull(domain.driver.phone)
        assertNull(domain.driver.plate)
        assertNull(domain.driver.supplierId)
        assertFalse(domain.driver.hasAnyDriverField)
        assertFalse(domain.driver.hasCompleteDriverInfo)
    }

    @Test
    fun `parses partial driver info and never maps supplier_id to driver phone`() {
        val dto = ShipmentDto(
            id = 2,
            orderId = 11,
            provider = "AhaMove",
            trackingCode = "D2C-11-XYZ",
            status = "DRIVER_ASSIGNED",
            pickupName = "Store",
            pickupPhone = "0900000001",
            pickupAddress = "Pickup",
            recipientName = "Cust",
            recipientPhone = "0900000002",
            recipientAddress = "Dropoff",
            deliveryNote = "",
            codAmount = 45000,
            driverName = "Nguyen Tai Xe",
            driverPhone = null,
            driverPlate = "  ",
            providerOrderId = "26TEST02",
            providerStatus = "ACCEPTED",
            providerEnvironment = "AHAMOVE_STAGING",
            providerFeeSnapshot = null,
            providerSupplierId = "84901234567",
            feeReconciliationStatus = "UNKNOWN",
            createdAt = "2026-11-26T05:15:09"
        )

        val domain = dto.toDomain()
        assertEquals("Nguyen Tai Xe", domain.driver.name)
        assertNull(domain.driver.phone)
        assertNull(domain.driver.plate)
        assertEquals("84901234567", domain.driver.supplierId)
        assertTrue(domain.driver.hasAnyDriverField)
        assertFalse(domain.driver.hasCompleteDriverInfo)
        assertNull(domain.providerFeeSnapshot)
        assertEquals(FeeReconciliationStatus.UNKNOWN, domain.feeReconciliationStatus)
    }

    @Test
    fun `preserves fee mismatch without mutating COD`() {
        val dto = ShipmentDto(
            id = 3,
            orderId = 12,
            provider = "AhaMove",
            trackingCode = "D2C-12-FEE",
            status = "SEARCHING_DRIVER",
            pickupName = "Store",
            pickupPhone = "0900000001",
            pickupAddress = "Pickup",
            recipientName = "Cust",
            recipientPhone = "0900000002",
            recipientAddress = "Dropoff",
            deliveryNote = "",
            codAmount = 45000,
            providerOrderId = "26TEST03",
            providerEnvironment = "AHAMOVE_STAGING",
            providerFeeSnapshot = 25000,
            feeReconciliationStatus = "MISMATCH",
            createdAt = "2026-11-26T05:15:09"
        )

        val domain = dto.toDomain()
        assertEquals(25000, domain.providerFeeSnapshot)
        assertEquals(FeeReconciliationStatus.MISMATCH, domain.feeReconciliationStatus)
        assertEquals(45000, domain.codAmount)
    }

    @Test
    fun `local mock recognized only with mock provenance and unknown never classified as mock`() {
        val mockDto = ShipmentDto(
            id = 4,
            orderId = 13,
            provider = "Mock Delivery",
            trackingCode = "D2C-MOCK-000013",
            status = "DRIVER_ASSIGNED",
            pickupName = "Store",
            pickupPhone = "0900000001",
            pickupAddress = "Pickup",
            recipientName = "Cust",
            recipientPhone = "0900000002",
            recipientAddress = "Dropoff",
            deliveryNote = "",
            codAmount = 45000,
            providerEnvironment = "MOCK_DEMO",
            createdAt = "2026-11-26T05:15:09"
        )
        assertEquals(ShipmentProvenance.LOCAL_MOCK, mockDto.toDomain().provenance)

        val unknownJson = """
            {
              "id": 5,
              "order_id": 14,
              "tracking_code": "D2C-14-UNK",
              "status": "SOMETHING_NEW",
              "pickup_name": "Store",
              "pickup_phone": "0900000001",
              "pickup_address": "Pickup",
              "recipient_name": "Cust",
              "recipient_phone": "0900000002",
              "recipient_address": "Dropoff",
              "delivery_note": "",
              "cod_amount": 0,
              "created_at": "2026-11-26T05:15:09"
            }
        """.trimIndent()
        val unknownDomain = gson.fromJson(unknownJson, ShipmentDto::class.java).toDomain()
        assertNull(unknownDomain.provider)
        assertNull(unknownDomain.providerOrderId)
        assertEquals(ShipmentProvenance.UNKNOWN, unknownDomain.provenance)
        assertEquals(LocalShipmentStatus.UNKNOWN, unknownDomain.localStatus)
    }

    @Test
    fun `COMPLETED_UNVERIFIED is never mapped to DELIVERED and ASSIGNING never to DRIVER_ASSIGNED`() {
        val unverifiedDto = ShipmentDto(
            id = 6,
            orderId = 15,
            provider = "AhaMove",
            trackingCode = "D2C-15-COMP",
            status = "COMPLETED_UNVERIFIED",
            pickupName = "Store",
            pickupPhone = "0900000001",
            pickupAddress = "Pickup",
            recipientName = "Cust",
            recipientPhone = "0900000002",
            recipientAddress = "Dropoff",
            deliveryNote = "",
            codAmount = 45000,
            providerOrderId = "26TEST06",
            providerStatus = "COMPLETED",
            providerEnvironment = "AHAMOVE_STAGING",
            createdAt = "2026-11-26T05:15:09"
        )
        val domain = unverifiedDto.toDomain()
        assertEquals(LocalShipmentStatus.COMPLETED_UNVERIFIED, domain.localStatus)
        assertEquals("COMPLETED", domain.rawProviderStatus)

        val trackingAssigning = TrackingDto(
            orderId = 15,
            trackingCode = "D2C-15-COMP",
            status = "ASSIGNING",
            provider = "AhaMove",
            providerOrderId = "26TEST06",
            providerStatus = "ASSIGNING",
            events = emptyList()
        ).toDomain()
        assertEquals(LocalShipmentStatus.UNKNOWN, trackingAssigning.localStatus)
        assertEquals("ASSIGNING", trackingAssigning.rawProviderStatus)
    }

    @Test
    fun `real estimate order does not imply real shipment`() {
        val orderDto = OrderDto(
            id = 16,
            customerId = "cust1",
            customerName = "Cust",
            phone = "0900000002",
            address = "Addr",
            zoneId = "AHAMOVE",
            paymentMethod = "COD",
            status = "READY",
            rejectionReason = null,
            subtotal = 45000,
            discount = 0,
            shippingFee = 21000,
            total = 66000,
            voucherCode = null,
            shippingProvider = "AhaMove",
            shippingEnvironment = "AHAMOVE_STAGING",
            quoteId = "q_123",
            shippingServiceId = "SGN-BIKE",
            createdAt = "2026-11-26T05:15:09",
            updatedAt = "2026-11-26T05:15:09",
            items = emptyList()
        )
        val demoOrder = orderDto.toDemoOrder()
        assertEquals(ShippingProvenance.REAL_ESTIMATE, demoOrder.shippingProvenance)
        assertEquals(66000, demoOrder.total)
    }

    @Test
    fun `tracking response preserves nullable driver fields, history, and validates tracking URLs`() {
        val dto = TrackingDto(
            orderId = 20,
            trackingCode = "D2C-20-TRK",
            status = "SEARCHING_DRIVER",
            provider = "AhaMove",
            providerOrderId = "26TRK20",
            providerStatus = "ASSIGNING",
            providerTrackingUrl = "https://expressstg.ahamove.com/s/OK123",
            driverName = null,
            driverPhone = null,
            driverPlate = null,
            events = listOf(
                TrackingEventDto(
                    id = 1,
                    shipmentId = 1,
                    status = "SEARCHING_DRIVER",
                    message = "Đã tạo vận đơn AhaMove (ASSIGNING)",
                    createdAt = "2026-11-26T05:15:09"
                )
            )
        )
        val domain = dto.toDomain()
        assertEquals("https://expressstg.ahamove.com/s/OK123", domain.trustedTrackingUrl)
        assertEquals("ASSIGNING", domain.rawProviderStatus)
        assertNull(domain.driver.name)
        assertEquals(1, domain.events.size)

        assertNull(validateTrustedTrackingUrl(null))
        assertNull(validateTrustedTrackingUrl("http://expressstg.ahamove.com/s/INSECURE"))
        assertNull(validateTrustedTrackingUrl("https://ahamove.com.evil.example/s/BAD"))
        assertNull(validateTrustedTrackingUrl("https://evil-ahamove.com/s/BAD"))
        assertNull(validateTrustedTrackingUrl("https://user:pass@expressstg.ahamove.com/s/BAD"))
        assertNull(validateTrustedTrackingUrl("https://expressstg.ahamove.com:8443/s/BAD"))
        assertEquals(
            "https://ahamove.com/s/GOOD",
            validateTrustedTrackingUrl("https://ahamove.com/s/GOOD")
        )
    }

    @Test
    fun `reconcile response maps creation state and optional shipment`() {
        val dto = ReconcileShipmentResponseDto(
            orderId = 21,
            creationState = "UNKNOWN_OUTCOME",
            trackingReference = "D2C-21-REC",
            providerOrderId = null,
            providerStatus = null,
            reconciled = false,
            message = "INSUFFICIENT_CORROBORATING_METADATA",
            shipment = null
        )
        val result = dto.toDomain()
        assertEquals(DeliveryCreationState.UNKNOWN_OUTCOME, result.creationState)
        assertFalse(result.reconciled)
        assertNull(result.shipment)
    }

    @Test
    fun `conflicting provenance metadata resolves to UNKNOWN and never LOCAL_MOCK`() {
        assertEquals(
            ShipmentProvenance.UNKNOWN,
            resolveShipmentProvenance(
                provider = "AhaMove",
                environment = "MOCK_DEMO",
                providerOrderId = null,
                trackingCode = "D2C-MOCK-000001"
            )
        )
        assertEquals(
            ShipmentProvenance.UNKNOWN,
            resolveShipmentProvenance(
                provider = "Mock Delivery",
                environment = "MOCK_DEMO",
                providerOrderId = "26REALID",
                trackingCode = "D2C-MOCK-000001"
            )
        )
        assertEquals(
            ShipmentProvenance.UNKNOWN,
            resolveShipmentProvenance(
                provider = "Mock Delivery",
                environment = "AHAMOVE_STAGING",
                providerOrderId = "26REALID",
                trackingCode = "D2C-1-ABC"
            )
        )
    }
}
