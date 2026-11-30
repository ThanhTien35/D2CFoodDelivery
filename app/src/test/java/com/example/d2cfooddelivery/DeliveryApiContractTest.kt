package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.network.CallShipperRequest
import com.example.d2cfooddelivery.network.DeliveryApi
import com.example.d2cfooddelivery.network.TrackingApi
import com.google.gson.JsonParser
import kotlinx.coroutines.runBlocking
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import okio.Buffer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory

class DeliveryApiContractTest {

    private fun <T> buildRecordingApi(
        serviceClass: Class<T>,
        responseJson: String,
        recordedRequests: MutableList<Pair<String, String>>
    ): T {
        val interceptor = Interceptor { chain ->
            val req = chain.request()
            val buf = Buffer()
            req.body?.writeTo(buf)
            recordedRequests.add("${req.method} ${req.url.encodedPath}" to buf.readUtf8())
            Response.Builder()
                .request(req)
                .protocol(Protocol.HTTP_1_1)
                .code(200)
                .message("OK")
                .body(responseJson.toResponseBody("application/json".toMediaType()))
                .build()
        }
        val client = OkHttpClient.Builder().addInterceptor(interceptor).build()
        return Retrofit.Builder()
            .baseUrl("http://localhost/")
            .client(client)
            .addConverterFactory(GsonConverterFactory.create())
            .build()
            .create(serviceClass)
    }

    @Test
    fun `callShipper uses exact endpoint and sends only delivery_note without money or provider overrides`() = runBlocking {
        val recorded = mutableListOf<Pair<String, String>>()
        val sampleShipmentJson = """
            {
              "id": 1, "order_id": 42, "provider": "AhaMove", "tracking_code": "D2C-42-REF",
              "status": "SEARCHING_DRIVER", "pickup_name": "S", "pickup_phone": "0900000001",
              "pickup_address": "A", "recipient_name": "C", "recipient_phone": "0900000002",
              "recipient_address": "B", "delivery_note": "Note", "cod_amount": 45000,
              "driver_name": null, "driver_phone": null, "driver_plate": null,
              "provider_order_id": "26ID", "provider_status": "ASSIGNING",
              "provider_environment": "AHAMOVE_STAGING", "provider_fee_snapshot": 21000,
              "fee_reconciliation_status": "MATCHED", "created_at": "2026-11-26T05:15:09"
            }
        """.trimIndent()
        val api = buildRecordingApi(DeliveryApi::class.java, sampleShipmentJson, recorded)

        val dto = api.callShipper(42, CallShipperRequest("Test note"))

        assertEquals("POST /merchant/orders/42/call-shipper", recorded[0].first)
        val bodyObj = JsonParser.parseString(recorded[0].second).asJsonObject
        assertEquals(setOf("delivery_note"), bodyObj.keySet())
        assertEquals("Test note", bodyObj.get("delivery_note").asString)
        assertFalse(bodyObj.has("cod_amount"))
        assertFalse(bodyObj.has("shipping_fee"))
        assertFalse(bodyObj.has("provider_environment"))
        assertEquals("26ID", dto.providerOrderId)
        assertNull(dto.driverName)
    }

    @Test
    fun `reconcileShipment uses exact endpoint with no arbitrary tracking reference body`() = runBlocking {
        val recorded = mutableListOf<Pair<String, String>>()
        val reconJson = """
            {
              "order_id": 42, "creation_state": "CREATED", "tracking_reference": "D2C-42-REF",
              "provider_order_id": "26ID", "provider_status": "ASSIGNING",
              "reconciled": true, "message": "OK", "shipment": null
            }
        """.trimIndent()
        val api = buildRecordingApi(DeliveryApi::class.java, reconJson, recorded)

        val res = api.reconcileShipment(42)

        assertEquals("POST /merchant/orders/42/reconcile-shipment", recorded[0].first)
        assertEquals("", recorded[0].second)
        assertTrue(res.reconciled)
        assertEquals("CREATED", res.creationState)
        assertEquals("D2C-42-REF", res.trackingReference)
    }

    @Test
    fun `getShipment and tracking use exact endpoints and snake_case fields`() = runBlocking {
        val recorded = mutableListOf<Pair<String, String>>()
        val sampleShipmentJson = """
            {
              "id": 1, "order_id": 7, "provider": "AhaMove", "tracking_code": "D2C-7-REF",
              "status": "SEARCHING_DRIVER", "pickup_name": "S", "pickup_phone": "0900000001",
              "pickup_address": "A", "recipient_name": "C", "recipient_phone": "0900000002",
              "recipient_address": "B", "delivery_note": "", "cod_amount": 0,
              "created_at": "2026-11-26T05:15:09"
            }
        """.trimIndent()
        val deliveryApi = buildRecordingApi(DeliveryApi::class.java, sampleShipmentJson, recorded)
        deliveryApi.getShipment(7)
        assertEquals("GET /orders/7/shipment", recorded[0].first)

        val trackingRecorded = mutableListOf<Pair<String, String>>()
        val sampleTrackingJson = """
            {
              "order_id": 7, "tracking_code": "D2C-7-REF", "status": "SEARCHING_DRIVER",
              "provider": "AhaMove", "provider_order_id": "26ID7", "provider_status": "ASSIGNING",
              "provider_tracking_url": "https://expressstg.ahamove.com/s/ABC",
              "driver_name": null, "driver_phone": null, "driver_plate": null,
              "events": []
            }
        """.trimIndent()
        val trackingApi = buildRecordingApi(TrackingApi::class.java, sampleTrackingJson, trackingRecorded)
        val trk = trackingApi.tracking(7)
        assertEquals("GET /orders/7/tracking", trackingRecorded[0].first)
        assertEquals("26ID7", trk.providerOrderId)
        assertNull(trk.driverName)
    }
}
