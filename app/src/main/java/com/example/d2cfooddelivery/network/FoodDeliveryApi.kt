package com.example.d2cfooddelivery.network

import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

interface FoodDeliveryApi {

    @GET("foods")
    suspend fun getFoods(): List<FoodDto>

    @GET("foods/{foodId}")
    suspend fun getFood(
        @Path("foodId") foodId: Int
    ): FoodDto

    @GET("vouchers")
    suspend fun getVouchers(): List<VoucherDto>

    @GET("shipping/quote")
    suspend fun getShippingQuote(
        @Query("zone_id") zoneId: String
    ): ShippingDto

    @POST("shipping/quote")
    suspend fun createShippingQuote(
        @Body request: ShippingQuoteRequest
    ): ShippingQuoteResponse

    @POST("orders")
    suspend fun createOrder(
        @Body request: CreateOrderRequest
    ): OrderDto

    @GET("orders")
    suspend fun getOrders(
        @Query("customer_id") customerId: String? = null
    ): List<OrderDto>

    @GET("orders/{orderId}")
    suspend fun getOrder(
        @Path("orderId") orderId: Int
    ): OrderDto

    @PATCH("merchant/orders/{orderId}/status")
    suspend fun updateOrderStatus(
        @Path("orderId") orderId: Int,
        @Body request: StatusUpdateRequest
    ): OrderDto

    @POST("merchant/orders/{orderId}/refund/reconcile")
    suspend fun reconcileOrderRefund(
        @Path("orderId") orderId: Int
    ): OrderDto
}
