package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.data.DeliveryRepository
import com.example.d2cfooddelivery.model.DeliveryErrorCategory
import com.example.d2cfooddelivery.model.LocalShipmentStatus
import com.example.d2cfooddelivery.network.CallShipperRequest
import com.example.d2cfooddelivery.network.DeliveryApi
import com.example.d2cfooddelivery.network.ReconcileShipmentResponseDto
import com.example.d2cfooddelivery.network.ShipmentDto
import com.example.d2cfooddelivery.network.SyncShipmentResponseDto
import com.example.d2cfooddelivery.network.TrackingApi
import com.example.d2cfooddelivery.network.TrackingDto
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.runBlocking
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import retrofit2.HttpException
import retrofit2.Response
import java.io.IOException

class DeliveryRepositoryTest {

    private fun httpError(status: Int, jsonBody: String): HttpException {
        val body = jsonBody.toResponseBody("application/json".toMediaType())
        return HttpException(Response.error<Any>(status, body))
    }

    @Test
    fun `callShipper invokes API once without automatic retry on failure`() = runBlocking {
        var calls = 0
        val fakeApi = object : DeliveryApi {
            override suspend fun callShipper(orderId: Int, request: CallShipperRequest): ShipmentDto {
                calls++
                throw httpError(
                    409,
                    """{"detail":{"code":"SHIPPING_FEE_CHANGED","message":"Phí thay đổi","original_fee":21000,"current_fee":25000}}"""
                )
            }

            override suspend fun reconcileShipment(orderId: Int): ReconcileShipmentResponseDto =
                error("not used")

            override suspend fun syncShipment(orderId: Int): SyncShipmentResponseDto =
                error("not used")

            override suspend fun getShipment(orderId: Int): ShipmentDto = error("not used")
            override suspend fun getShipments(): List<ShipmentDto> = error("not used")
        }

        val res = DeliveryRepository.callShipper(1, "note", api = fakeApi)
        assertTrue(res.isFailure)
        assertEquals(1, calls)
        val classified = DeliveryRepository.classifyDeliveryError(res.exceptionOrNull()!!)
        assertEquals(DeliveryErrorCategory.FEE_MISMATCH, classified.category)
        assertEquals("SHIPPING_FEE_CHANGED", classified.code)
        assertEquals(21000, classified.originalFee)
        assertEquals(25000, classified.currentFee)
    }

    @Test
    fun `classifies structured delivery error codes and generic 409 without assuming duplicate`() {
        val inProgress = DeliveryRepository.classifyDeliveryError(
            httpError(409, """{"detail":{"code":"SHIPMENT_CREATION_IN_PROGRESS","tracking_reference":"D2C-1-REF"}}""")
        )
        assertEquals(DeliveryErrorCategory.CREATION_IN_PROGRESS, inProgress.category)
        assertEquals("D2C-1-REF", inProgress.trackingReference)

        val reconReq = DeliveryRepository.classifyDeliveryError(
            httpError(409, """{"detail":{"code":"RECONCILIATION_REQUIRED","tracking_reference":"D2C-1-UNK","provider_order_id":"26ID"}}""")
        )
        assertEquals(DeliveryErrorCategory.UNKNOWN_CREATION_OUTCOME, reconReq.category)
        assertEquals("26ID", reconReq.providerOrderId)

        val reconConflict = DeliveryRepository.classifyDeliveryError(
            httpError(409, """{"detail":{"code":"RECONCILIATION_CONFLICT","message":"Conflict"}}""")
        )
        assertEquals(DeliveryErrorCategory.RECONCILIATION_CONFLICT, reconConflict.category)

        val generic409 = DeliveryRepository.classifyDeliveryError(
            httpError(409, """{"detail":"Generic conflict"}""")
        )
        assertEquals(DeliveryErrorCategory.GENERIC_CONFLICT, generic409.category)

        val networkErr = DeliveryRepository.classifyDeliveryError(IOException("timeout"))
        assertEquals(DeliveryErrorCategory.CONFIGURATION_OR_TRANSPORT, networkErr.category)
        assertEquals("NETWORK_ERROR", networkErr.code)
    }

    @Test
    fun `getShipment 404 never falls back to callShipper`() = runBlocking {
        var callShipperCalls = 0
        val fakeApi = object : DeliveryApi {
            override suspend fun callShipper(orderId: Int, request: CallShipperRequest): ShipmentDto {
                callShipperCalls++
                error("must not be called")
            }

            override suspend fun reconcileShipment(orderId: Int): ReconcileShipmentResponseDto =
                error("not used")

            override suspend fun syncShipment(orderId: Int): SyncShipmentResponseDto =
                error("not used")

            override suspend fun getShipment(orderId: Int): ShipmentDto {
                throw httpError(404, """{"detail":"Chưa có yêu cầu giao hàng"}""")
            }

            override suspend fun getShipments(): List<ShipmentDto> = error("not used")
        }

        val res = DeliveryRepository.getShipment(5, api = fakeApi)
        assertTrue(res.isFailure)
        assertEquals(0, callShipperCalls)
    }

    @Test(expected = CancellationException::class)
    fun `propagates CancellationException without wrapping in Result`() {
        runBlocking {
            val fakeApi = object : DeliveryApi {
                override suspend fun callShipper(orderId: Int, request: CallShipperRequest): ShipmentDto {
                    throw CancellationException("cancelled")
                }

                override suspend fun reconcileShipment(orderId: Int): ReconcileShipmentResponseDto =
                    error("not used")

                override suspend fun syncShipment(orderId: Int): SyncShipmentResponseDto =
                    error("not used")

                override suspend fun getShipment(orderId: Int): ShipmentDto = error("not used")
                override suspend fun getShipments(): List<ShipmentDto> = error("not used")
            }
            DeliveryRepository.callShipper(1, "", api = fakeApi)
        }
    }

    @Test
    fun `getTracking maps nullable response cleanly`() = runBlocking {
        val fakeTracking = object : TrackingApi {
            override suspend fun tracking(orderId: Int): TrackingDto = TrackingDto(
                orderId = orderId,
                trackingCode = "D2C-9-TRK",
                status = "SEARCHING_DRIVER",
                provider = "AhaMove",
                providerOrderId = "26TRK9",
                providerStatus = "ASSIGNING",
                events = emptyList()
            )

            override suspend fun advance(orderId: Int, request: com.example.d2cfooddelivery.network.AdvanceDeliveryRequest): TrackingDto =
                error("not used")

            override suspend fun rate(orderId: Int, request: com.example.d2cfooddelivery.network.RatingRequest) =
                error("not used")

            override suspend fun rating(orderId: Int, customerId: String) = error("not used")
            override suspend fun reorder(orderId: Int, customerId: String) = error("not used")
        }

        val res = DeliveryRepository.getTracking(9, api = fakeTracking)
        assertTrue(res.isSuccess)
        val tracking = res.getOrThrow()
        assertEquals(LocalShipmentStatus.SEARCHING_DRIVER, tracking.localStatus)
        assertEquals("26TRK9", tracking.providerOrderId)
    }
}
