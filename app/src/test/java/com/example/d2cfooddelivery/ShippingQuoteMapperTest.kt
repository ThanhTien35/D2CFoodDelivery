package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.data.parseIsoUtcTimestampMillis
import com.example.d2cfooddelivery.data.toDemoOrder
import com.example.d2cfooddelivery.data.toDomain
import com.example.d2cfooddelivery.network.OrderDto
import com.example.d2cfooddelivery.network.ShippingQuoteResponse
import com.google.gson.Gson
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ShippingQuoteMapperTest {

    private val gson = Gson()

    @Test
    fun mapsRealAhaMoveQuoteWithUtcFractionalZTimestamp() {
        val json = """
            {
              "quote_id": "q_OkfgGS7XRaaPlx0vo8Rtwzrr",
              "provider": "AhaMove",
              "environment": "AHAMOVE_STAGING",
              "is_mock": false,
              "service_id": "SGN-BIKE",
              "subtotal": 140000,
              "discount": 14000,
              "net_goods_value": 126000,
              "shipping_fee": 20000,
              "total": 146000,
              "cod_amount": 126000,
              "provider_payment_method": "CASH_BY_RECIPIENT",
              "distance_km": 2.49,
              "duration_seconds": 810,
              "total_fee": 20000,
              "total_price": 20000,
              "fee_source_field": "total_fee",
              "quoted_at": "2026-11-26T03:55:16.185475Z",
              "expires_at": "2026-11-26T04:00:16.185475Z",
              "address_verification_status": "ADDRESS_ONLY_UNVERIFIED"
            }
        """.trimIndent()

        val quote = gson.fromJson(json, ShippingQuoteResponse::class.java).toDomain()
        assertEquals("q_OkfgGS7XRaaPlx0vo8Rtwzrr", quote.quoteId)
        assertEquals("AhaMove", quote.provider)
        assertEquals("AHAMOVE_STAGING", quote.environment)
        assertFalse(quote.isMock)
        assertEquals("SGN-BIKE", quote.serviceId)
        assertEquals(140000, quote.subtotal)
        assertEquals(14000, quote.discount)
        assertEquals(126000, quote.netGoodsValue)
        assertEquals(20000, quote.fee)
        assertEquals(146000, quote.total)
        assertEquals(126000, quote.codAmount)
        assertEquals("CASH_BY_RECIPIENT", quote.providerPaymentMethod)
        assertEquals(2.49, quote.distanceKm!!, 0.001)
        assertEquals(810, quote.durationSeconds)
        assertEquals("ADDRESS_ONLY_UNVERIFIED", quote.addressVerificationStatus)
        assertNotNull(quote.quotedAtEpochMs)
        assertNotNull(quote.expiresAtEpochMs)
        assertEquals(300_000L, quote.expiresAtEpochMs!! - quote.quotedAtEpochMs!!)
        assertFalse(quote.isExpired(quote.quotedAtEpochMs!! + 1000L))
        assertTrue(quote.isExpired(quote.expiresAtEpochMs!!))
    }

    @Test
    fun mapsMockPrepaidQuoteWithPlus00Offset() {
        val json = """
            {
              "quote_id": "q_mock_abc",
              "provider": "Mock Delivery",
              "environment": "MOCK_DEMO",
              "is_mock": true,
              "service_id": "MOCK-NEAR",
              "subtotal": 90000,
              "discount": 0,
              "net_goods_value": 90000,
              "shipping_fee": 15000,
              "total": 105000,
              "cod_amount": 0,
              "provider_payment_method": "CASH",
              "distance_km": null,
              "duration_seconds": null,
              "total_fee": 15000,
              "total_price": 15000,
              "fee_source_field": "SHIPPING_FEES",
              "quoted_at": "2026-11-26T03:55:16+00:00",
              "expires_at": "2026-11-26T04:00:16+00:00",
              "address_verification_status": "COORDINATES_PROVIDED"
            }
        """.trimIndent()

        val quote = gson.fromJson(json, ShippingQuoteResponse::class.java).toDomain()
        assertTrue(quote.isMock)
        assertEquals("Mock Delivery", quote.provider)
        assertEquals("MOCK_DEMO", quote.environment)
        assertEquals(0, quote.codAmount)
        assertEquals("CASH", quote.providerPaymentMethod)
        assertNull(quote.distanceKm)
        assertNull(quote.durationSeconds)
        assertEquals(300_000L, quote.expiresAtEpochMs!! - quote.quotedAtEpochMs!!)
    }

    @Test(expected = IllegalArgumentException::class)
    fun rejectsMalformedResponseMissingQuoteId() {
        val json = """
            {
              "provider": "AhaMove",
              "environment": "AHAMOVE_STAGING",
              "is_mock": false,
              "service_id": "SGN-BIKE",
              "subtotal": 50000,
              "discount": 0,
              "net_goods_value": 50000,
              "shipping_fee": 20000,
              "total": 70000,
              "cod_amount": 50000,
              "provider_payment_method": "CASH_BY_RECIPIENT",
              "total_fee": 20000,
              "fee_source_field": "total_fee",
              "quoted_at": "2026-11-26T03:55:16Z",
              "expires_at": "2026-11-26T04:00:16Z",
              "address_verification_status": "ADDRESS_ONLY_UNVERIFIED"
            }
        """.trimIndent()
        gson.fromJson(json, ShippingQuoteResponse::class.java).toDomain()
    }

    @Test(expected = IllegalArgumentException::class)
    fun rejectsMalformedResponseMissingRequiredFinancialOrMockFields() {
        val json = """{"quote_id": "q_1", "shipping_fee": 20000}"""
        gson.fromJson(json, ShippingQuoteResponse::class.java).toDomain()
    }

    @Test
    fun parseIsoUtcTimestampMillis_supportsValidFormatsAndRejectsInvalid() {
        val zMs = parseIsoUtcTimestampMillis("2026-11-26T03:55:16.185475Z")
        val offsetMs = parseIsoUtcTimestampMillis("2026-11-26T10:55:16.185+07:00")
        assertNotNull(zMs)
        assertEquals(zMs, offsetMs)
        assertNull(parseIsoUtcTimestampMillis("not-a-timestamp"))
        assertNull(parseIsoUtcTimestampMillis(""))
    }

    @Test
    fun orderDtoToDemoOrder_mapsProvenanceFromShippingEnvironment() {
        val realOrderJson = """
            {
              "id": 1,
              "customer_id": "c1",
              "customer_name": "A",
              "phone": "0901234567",
              "address": "Addr",
              "zone_id": "",
              "payment_method": "COD",
              "status": "PENDING",
              "rejection_reason": null,
              "subtotal": 140000,
              "discount": 14000,
              "shipping_fee": 20000,
              "total": 146000,
              "voucher_code": "WELCOME10",
              "shipping_provider": "AhaMove",
              "shipping_environment": "AHAMOVE_STAGING",
              "quote_id": "q_123",
              "shipping_service_id": "SGN-BIKE",
              "delivery_distance_km": 2.49,
              "cod_amount_snapshot": 126000,
              "provider_payment_method_snapshot": "CASH_BY_RECIPIENT",
              "item_value_snapshot": 126000,
              "created_at": "2026-11-26T03:55:16Z",
              "updated_at": "2026-11-26T03:55:16Z",
              "items": []
            }
        """.trimIndent()
        val realOrder = gson.fromJson(realOrderJson, OrderDto::class.java).toDemoOrder()
        assertFalse(realOrder.isMock)

        val mockOrderJson = realOrderJson.replace("AHAMOVE_STAGING", "MOCK_DEMO").replace("AhaMove", "Mock Delivery")
        val mockOrder = gson.fromJson(mockOrderJson, OrderDto::class.java).toDemoOrder()
        assertTrue(mockOrder.isMock)
    }
}
