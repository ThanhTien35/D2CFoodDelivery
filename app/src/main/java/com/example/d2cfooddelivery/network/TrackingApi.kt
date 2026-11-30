package com.example.d2cfooddelivery.network

import com.google.gson.annotations.SerializedName
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

data class TrackingEventDto(
    val id: Int,
    @SerializedName("shipment_id") val shipmentId: Int? = null,
    val status: String,
    val message: String,
    @SerializedName("created_at") val createdAt: String
)

data class TrackingDto(
    @SerializedName("order_id") val orderId: Int,
    @SerializedName("tracking_code") val trackingCode: String,
    val status: String,
    val provider: String? = null,
    @SerializedName("provider_order_id") val providerOrderId: String? = null,
    @SerializedName("provider_status") val providerStatus: String? = null,
    @SerializedName("provider_tracking_url") val providerTrackingUrl: String? = null,
    @SerializedName("driver_name") val driverName: String? = null,
    @SerializedName("driver_phone") val driverPhone: String? = null,
    @SerializedName("driver_plate") val driverPlate: String? = null,
    val events: List<TrackingEventDto>
)

data class AdvanceDeliveryRequest(val action: String)
data class RatingRequest(
    @SerializedName("customer_id") val customerId: String,
    val stars: Int,
    val comment: String
)
data class RatingDto(val id: Int, val stars: Int, val comment: String)
data class ReorderItemDto(
    @SerializedName("food_id") val foodId: Int,
    @SerializedName("food_name") val foodName: String,
    @SerializedName("size_id") val sizeId: Int,
    @SerializedName("size_name") val sizeName: String,
    @SerializedName("topping_ids") val toppingIds: List<Int>,
    @SerializedName("topping_names") val toppingNames: List<String>,
    val note: String,
    val quantity: Int,
    @SerializedName("current_unit_price") val currentUnitPrice: Int
)
data class ReorderDto(
    @SerializedName("source_order_id") val sourceOrderId: Int,
    val items: List<ReorderItemDto>,
    val subtotal: Int,
    val warning: String
)

interface TrackingApi {
    @GET("orders/{orderId}/tracking")
    suspend fun tracking(@Path("orderId") orderId: Int): TrackingDto

    // DEMO ONLY: không dùng endpoint này cho customer trong production.
    @PATCH("mock-driver/orders/{orderId}/advance")
    suspend fun advance(
        @Path("orderId") orderId: Int,
        @Body request: AdvanceDeliveryRequest
    ): TrackingDto

    @POST("orders/{orderId}/rating")
    suspend fun rate(
        @Path("orderId") orderId: Int,
        @Body request: RatingRequest
    ): RatingDto

    @GET("orders/{orderId}/rating")
    suspend fun rating(
        @Path("orderId") orderId: Int,
        @Query("customer_id") customerId: String
    ): RatingDto

    @GET("orders/{orderId}/reorder")
    suspend fun reorder(
        @Path("orderId") orderId: Int,
        @Query("customer_id") customerId: String
    ): ReorderDto
}
