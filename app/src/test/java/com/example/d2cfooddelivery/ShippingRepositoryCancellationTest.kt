package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.data.ShippingRepository
import com.example.d2cfooddelivery.network.CreateOrderRequest
import com.example.d2cfooddelivery.network.FoodDto
import com.example.d2cfooddelivery.network.FoodDeliveryApi
import com.example.d2cfooddelivery.network.OrderDto
import com.example.d2cfooddelivery.network.OrderItemRequest
import com.example.d2cfooddelivery.network.ShippingDto
import com.example.d2cfooddelivery.network.ShippingQuoteRequest
import com.example.d2cfooddelivery.network.ShippingQuoteResponse
import com.example.d2cfooddelivery.network.StatusUpdateRequest
import com.example.d2cfooddelivery.network.VoucherDto
import java.io.IOException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.runBlocking
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.assertTrue
import org.junit.Test
import retrofit2.HttpException
import retrofit2.Response

class ShippingRepositoryCancellationTest {

    private fun sampleRequest() = ShippingQuoteRequest(
        customerId = "customer-demo",
        customerName = "Nguyen Van A",
        phone = "0901234567",
        address = "227 Nguyen Van Cu",
        paymentMethod = "COD",
        items = listOf(OrderItemRequest(1, 1, emptyList(), "", 1))
    )

    private fun fakeApi(onCreateQuote: suspend (ShippingQuoteRequest) -> ShippingQuoteResponse): FoodDeliveryApi =
        object : FoodDeliveryApi {
            override suspend fun getFoods(): List<FoodDto> = error("unused")
            override suspend fun getFood(foodId: Int): FoodDto = error("unused")
            override suspend fun getVouchers(): List<VoucherDto> = error("unused")
            override suspend fun getShippingQuote(zoneId: String): ShippingDto =
                error("legacy getShippingQuote must never be called as fallback")
            override suspend fun createShippingQuote(request: ShippingQuoteRequest): ShippingQuoteResponse =
                onCreateQuote(request)
            override suspend fun createOrder(request: CreateOrderRequest): OrderDto = error("unused")
            override suspend fun getOrders(customerId: String?): List<OrderDto> = error("unused")
            override suspend fun getOrder(orderId: Int): OrderDto = error("unused")
            override suspend fun updateOrderStatus(orderId: Int, request: StatusUpdateRequest): OrderDto = error("unused")
            override suspend fun reconcileOrderRefund(orderId: Int): OrderDto = error("unused")
        }

    @Test(expected = CancellationException::class)
    fun fetchShippingQuote_propagatesCancellationException() = runBlocking {
        val api = fakeApi { throw CancellationException("cancelled by user") }
        ShippingRepository.fetchShippingQuote(sampleRequest(), api)
        Unit
    }

    @Test
    fun fetchShippingQuote_returnsFailureOnNetworkIoExceptionWithoutFakeQuote() = runBlocking {
        val api = fakeApi { throw IOException("network unreachable") }
        val result = ShippingRepository.fetchShippingQuote(sampleRequest(), api)
        assertTrue(result.isFailure)
        assertTrue(result.exceptionOrNull() is IOException)
    }

    @Test
    fun fetchShippingQuote_returnsFailureOnProviderHttpErrorWithoutMockFallback() = runBlocking {
        val errorResp = Response.error<ShippingQuoteResponse>(
            502,
            """{"detail":{"code":"PROVIDER_API_ERROR","message":"Rejected"}}"""
                .toResponseBody("application/json".toMediaType())
        )
        val api = fakeApi { throw HttpException(errorResp) }
        val result = ShippingRepository.fetchShippingQuote(sampleRequest(), api)
        assertTrue(result.isFailure)
        assertTrue(result.exceptionOrNull() is HttpException)
    }
}
