package com.example.d2cfooddelivery.network

import com.google.gson.annotations.SerializedName

data class FoodDto(
    val id: Int,
    val name: String,
    val category: String,
    val emoji: String,
    @SerializedName("base_price")
    val basePrice: Int,
    val available: Boolean,
    val sizes: List<SizeDto>,
    val toppings: List<ToppingDto>
)

data class SizeDto(
    val id: Int,
    val name: String,
    @SerializedName("extra_price")
    val extraPrice: Int
)

data class ToppingDto(
    val id: Int,
    val name: String,
    val price: Int
)

data class VoucherDto(
    val code: String,
    val kind: String,
    val value: Int,
    @SerializedName("min_subtotal")
    val minSubtotal: Int,
    @SerializedName("max_discount")
    val maxDiscount: Int?,
    @SerializedName("expires_at")
    val expiresAt: String,
    @SerializedName("usage_limit")
    val usageLimit: Int,
    @SerializedName("used_count")
    val usedCount: Int
)

data class ShippingDto(
    @SerializedName("zone_id")
    val zoneId: String,
    val provider: String,
    val fee: Int,
    @SerializedName("is_mock")
    val isMock: Boolean
)

data class ShippingQuoteRequest(
    @SerializedName("customer_id")
    val customerId: String,
    @SerializedName("customer_name")
    val customerName: String,
    val phone: String,
    val address: String,
    val lat: Double? = null,
    val lng: Double? = null,
    @SerializedName("payment_method")
    val paymentMethod: String = "COD",
    val items: List<OrderItemRequest>? = null,
    @SerializedName("voucher_code")
    val voucherCode: String? = null,
    @SerializedName("zone_id")
    val zoneId: String? = null
) {
    init {
        require((lat == null) == (lng == null)) {
            "lat and lng must both be provided or both be null"
        }
        if (lat != null && lng != null) {
            require(!(lat == 0.0 && lng == 0.0)) {
                "Default (0.0, 0.0) coordinates are not allowed"
            }
        }
    }
}

data class ShippingQuoteResponse(
    @SerializedName("quote_id")
    val quoteId: String? = null,
    val provider: String? = null,
    val environment: String? = null,
    @SerializedName("is_mock")
    val isMock: Boolean? = null,
    @SerializedName("service_id")
    val serviceId: String? = null,
    val subtotal: Int? = null,
    val discount: Int? = null,
    @SerializedName("net_goods_value")
    val netGoodsValue: Int? = null,
    @SerializedName("shipping_fee")
    val shippingFee: Int? = null,
    val total: Int? = null,
    @SerializedName("cod_amount")
    val codAmount: Int? = null,
    @SerializedName("provider_payment_method")
    val providerPaymentMethod: String? = null,
    @SerializedName("distance_km")
    val distanceKm: Double? = null,
    @SerializedName("duration_seconds")
    val durationSeconds: Int? = null,
    @SerializedName("total_fee")
    val totalFee: Int? = null,
    @SerializedName("total_price")
    val totalPrice: Int? = null,
    @SerializedName("fee_source_field")
    val feeSourceField: String? = null,
    @SerializedName("quoted_at")
    val quotedAt: String? = null,
    @SerializedName("expires_at")
    val expiresAt: String? = null,
    @SerializedName("address_verification_status")
    val addressVerificationStatus: String? = null
)

data class OrderItemRequest(
    @SerializedName("food_id")
    val foodId: Int,
    @SerializedName("size_id")
    val sizeId: Int,
    @SerializedName("topping_ids")
    val toppingIds: List<Int>,
    val note: String,
    val quantity: Int
)

data class CreateOrderRequest(
    @SerializedName("customer_id")
    val customerId: String,
    @SerializedName("customer_name")
    val customerName: String,
    val phone: String,
    val address: String,
    @SerializedName("zone_id")
    val zoneId: String? = null,
    @SerializedName("quote_id")
    val quoteId: String? = null,
    val lat: Double? = null,
    val lng: Double? = null,
    @SerializedName("payment_method")
    val paymentMethod: String,
    @SerializedName("voucher_code")
    val voucherCode: String?,
    val items: List<OrderItemRequest>
)

data class OrderItemDto(
    val id: Int,
    @SerializedName("food_id")
    val foodId: Int,
    @SerializedName("food_name")
    val foodName: String,
    @SerializedName("size_id")
    val sizeId: Int,
    @SerializedName("size_name")
    val sizeName: String,
    val toppings: List<ToppingDto>,
    val note: String,
    val quantity: Int,
    @SerializedName("unit_price")
    val unitPrice: Int,
    @SerializedName("line_total")
    val lineTotal: Int
)

data class OrderDto(
    val id: Int,
    @SerializedName("customer_id")
    val customerId: String,
    @SerializedName("customer_name")
    val customerName: String,
    val phone: String,
    val address: String,
    @SerializedName("zone_id")
    val zoneId: String,
    @SerializedName("payment_method")
    val paymentMethod: String,
    val status: String,
    @SerializedName("rejection_reason")
    val rejectionReason: String?,
    val subtotal: Int,
    val discount: Int,
    @SerializedName("shipping_fee")
    val shippingFee: Int,
    val total: Int,
    @SerializedName("voucher_code")
    val voucherCode: String?,
    @SerializedName("shipping_provider")
    val shippingProvider: String? = null,
    @SerializedName("shipping_environment")
    val shippingEnvironment: String? = null,
    @SerializedName("quote_id")
    val quoteId: String? = null,
    @SerializedName("shipping_service_id")
    val shippingServiceId: String? = null,
    @SerializedName("delivery_distance_km")
    val deliveryDistanceKm: Double? = null,
    @SerializedName("cod_amount_snapshot")
    val codAmountSnapshot: Int? = null,
    @SerializedName("provider_payment_method_snapshot")
    val providerPaymentMethodSnapshot: String? = null,
    @SerializedName("item_value_snapshot")
    val itemValueSnapshot: Int? = null,
    @SerializedName("shipment_status")
    val shipmentStatus: String? = null,
    @SerializedName("shipment_provider")
    val shipmentProvider: String? = null,
    @SerializedName("shipment_environment")
    val shipmentEnvironment: String? = null,
    @SerializedName("provider_order_id")
    val providerOrderId: String? = null,
    @SerializedName("delivery_creation_state")
    val deliveryCreationState: String? = null,
    @SerializedName("has_shipment")
    val hasShipment: Boolean? = null,
    @SerializedName("delivery_action_blocked")
    val deliveryActionBlocked: Boolean? = null,
    @SerializedName("payment_status")
    val paymentStatus: String? = null,
    @SerializedName("paid_amount")
    val paidAmount: Int? = null,
    @SerializedName("refund_status")
    val refundStatus: String? = null,
    @SerializedName("refund_amount")
    val refundAmount: Int? = null,
    @SerializedName("refunded_amount")
    val refundedAmount: Int? = null,
    @SerializedName("payment_is_simulated")
    val paymentIsSimulated: Boolean? = null,
    @SerializedName("refund_error_code")
    val refundErrorCode: String? = null,
    @SerializedName("refund_completed_at")
    val refundCompletedAt: String? = null,
    @SerializedName("refund_action_allowed")
    val refundActionAllowed: Boolean? = null,
    @SerializedName("created_at")
    val createdAt: String,
    @SerializedName("updated_at")
    val updatedAt: String,
    val items: List<OrderItemDto>
)

data class StatusUpdateRequest(
    val action: String,
    val reason: String? = null
)
