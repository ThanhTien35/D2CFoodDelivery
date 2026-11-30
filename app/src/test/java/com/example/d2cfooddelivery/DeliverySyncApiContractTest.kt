package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.data.DeliveryRepository
import com.example.d2cfooddelivery.model.DeliveryErrorCategory
import com.example.d2cfooddelivery.model.LocalShipmentStatus
import com.example.d2cfooddelivery.network.CallShipperRequest
import com.example.d2cfooddelivery.network.DeliveryApi
import com.example.d2cfooddelivery.network.ReconcileShipmentResponseDto
import com.example.d2cfooddelivery.network.ShipmentDto
import com.example.d2cfooddelivery.network.SyncShipmentResponseDto
import kotlinx.coroutines.CancellationException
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
import retrofit2.HttpException
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory

class DeliverySyncApiContractTest {

    @Test
    fun `syncShipment hits exact endpoint with empty body and parses SyncShipmentResponseDto`() = runBlocking {
        val recorded = mutableListOf<Pair<String, String>>()
        val responseJson = """
            {
              "order_id": 1,
              "shipment_id": 1,
              "provider_order_id": "26SYNC",
              "previous_status": "SEARCHING_DRIVER",
              "current_status": "DRIVER_ASSIGNED",
              "raw_provider_status": "ACCEPTED",
              "raw_sub_status": "BOARDED",
              "changed": true,
              "event_created": true,
              "last_synced_at": "2026-11-26T06:00:00",
              "sync_version": 2,
              "driver_name": "Tai Xe A",
              "driver_phone": null,
              "driver_plate": null,
              "provider_supplier_id": "SUP-1",
              "fee_reconciliation_status": "MATCHED",
              "discrepancy_code": null,
              "shipment": {
                "id": 1, "order_id": 1, "provider": "AhaMove", "tracking_code": "D2C-1-REF",
                "status": "DRIVER_ASSIGNED", "pickup_name": "S", "pickup_phone": "0900000001",
                "pickup_address": "A", "recipient_name": "C", "recipient_phone": "0900000002",
                "recipient_address": "B", "delivery_note": "", "cod_amount": 45000,
                "driver_name": "Tai Xe A", "driver_phone": null, "driver_plate": null,
                "provider_order_id": "26SYNC", "provider_status": "ACCEPTED",
                "provider_sub_status": "BOARDED", "provider_environment": "AHAMOVE_STAGING",
                "provider_fee_snapshot": 21000, "latest_provider_fee_snapshot": 21000,
                "provider_supplier_id": "SUP-1", "fee_reconciliation_status": "MATCHED",
                "last_synced_at": "2026-11-26T06:00:00", "sync_version": 2,
                "created_at": "2026-11-26T05:15:09"
              }
            }
        """.trimIndent()
        val interceptor = Interceptor { chain ->
            val req = chain.request()
            val buf = Buffer()
            req.body?.writeTo(buf)
            recorded.add("${req.method} ${req.url.encodedPath}" to buf.readUtf8())
            Response.Builder()
                .request(req)
                .protocol(Protocol.HTTP_1_1)
                .code(200)
                .message("OK")
                .body(responseJson.toResponseBody("application/json".toMediaType()))
                .build()
        }
        val api = Retrofit.Builder()
            .baseUrl("http://localhost/")
            .client(OkHttpClient.Builder().addInterceptor(interceptor).build())
            .addConverterFactory(GsonConverterFactory.create())
            .build()
            .create(DeliveryApi::class.java)

        val res = DeliveryRepository.syncShipment(1, api = api).getOrThrow()

        assertEquals("POST /merchant/orders/1/sync-shipment", recorded[0].first)
        assertEquals("", recorded[0].second)
        assertTrue(res.changed)
        assertTrue(res.eventCreated)
        assertEquals(LocalShipmentStatus.DRIVER_ASSIGNED, res.currentStatus)
        assertEquals("Tai Xe A", res.driver.name)
        assertNull(res.driver.phone)
        assertNull(res.driver.plate)
        assertEquals(2, res.syncVersion)
    }

    @Test
    fun `syncShipment never retries on failure and propagates CancellationException`() = runBlocking {
        var calls = 0
        val fakeApi = object : DeliveryApi {
            override suspend fun callShipper(orderId: Int, request: CallShipperRequest): ShipmentDto = error("unused")
            override suspend fun reconcileShipment(orderId: Int): ReconcileShipmentResponseDto = error("unused")
            override suspend fun syncShipment(orderId: Int): SyncShipmentResponseDto {
                calls++
                throw HttpException(
                    retrofit2.Response.error<Any>(
                        409,
                        """{"detail":{"code":"STALE_PROVIDER_EVENT"}}""".toResponseBody("application/json".toMediaType())
                    )
                )
            }
            override suspend fun getShipment(orderId: Int): ShipmentDto = error("unused")
            override suspend fun getShipments(): List<ShipmentDto> = error("unused")
        }

        val res = DeliveryRepository.syncShipment(1, api = fakeApi)
        assertTrue(res.isFailure)
        assertEquals(1, calls)
        assertEquals(
            DeliveryErrorCategory.RECONCILIATION_CONFLICT,
            DeliveryRepository.classifyDeliveryError(res.exceptionOrNull()!!).category
        )

        var cancelled = false
        val cancelApi = object : DeliveryApi {
            override suspend fun callShipper(orderId: Int, request: CallShipperRequest): ShipmentDto = error("unused")
            override suspend fun reconcileShipment(orderId: Int): ReconcileShipmentResponseDto = error("unused")
            override suspend fun syncShipment(orderId: Int): SyncShipmentResponseDto {
                throw CancellationException("cancel")
            }
            override suspend fun getShipment(orderId: Int): ShipmentDto = error("unused")
            override suspend fun getShipments(): List<ShipmentDto> = error("unused")
        }
        try {
            DeliveryRepository.syncShipment(1, api = cancelApi)
        } catch (_: CancellationException) {
            cancelled = true
        }
        assertTrue(cancelled)
        assertFalse(false)
    }
}
