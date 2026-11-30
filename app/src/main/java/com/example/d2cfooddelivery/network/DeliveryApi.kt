package com.example.d2cfooddelivery.network

import com.google.gson.annotations.SerializedName
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path

data class CallShipperRequest(
    @SerializedName("delivery_note") val deliveryNote: String = ""
)

data class ShipmentDto(
    val id: Int,
    @SerializedName("order_id") val orderId: Int,
    val provider: String? = null,
    @SerializedName("tracking_code") val trackingCode: String,
    val status: String,
    @SerializedName("pickup_name") val pickupName: String,
    @SerializedName("pickup_phone") val pickupPhone: String,
    @SerializedName("pickup_address") val pickupAddress: String,
    @SerializedName("recipient_name") val recipientName: String,
    @SerializedName("recipient_phone") val recipientPhone: String,
    @SerializedName("recipient_address") val recipientAddress: String,
    @SerializedName("delivery_note") val deliveryNote: String = "",
    @SerializedName("cod_amount") val codAmount: Int,
    @SerializedName("driver_name") val driverName: String? = null,
    @SerializedName("driver_phone") val driverPhone: String? = null,
    @SerializedName("driver_plate") val driverPlate: String? = null,
    @SerializedName("provider_order_id") val providerOrderId: String? = null,
    @SerializedName("provider_tracking_url") val providerTrackingUrl: String? = null,
    @SerializedName("provider_status") val providerStatus: String? = null,
    @SerializedName("provider_sub_status") val providerSubStatus: String? = null,
    @SerializedName("provider_environment") val providerEnvironment: String? = null,
    @SerializedName("provider_fee_snapshot") val providerFeeSnapshot: Int? = null,
    @SerializedName("latest_provider_fee_snapshot") val latestProviderFeeSnapshot: Int? = null,
    @SerializedName("provider_supplier_id") val providerSupplierId: String? = null,
    @SerializedName("creation_attempt_ref") val creationAttemptRef: String? = null,
    @SerializedName("fee_reconciliation_status") val feeReconciliationStatus: String? = null,
    @SerializedName("last_provider_update_at") val lastProviderUpdateAt: String? = null,
    @SerializedName("last_synced_at") val lastSyncedAt: String? = null,
    @SerializedName("sync_version") val syncVersion: Int = 0,
    @SerializedName("created_at") val createdAt: String,
    @SerializedName("updated_at") val updatedAt: String? = null
)

data class ReconcileShipmentResponseDto(
    @SerializedName("order_id") val orderId: Int,
    @SerializedName("creation_state") val creationState: String,
    @SerializedName("tracking_reference") val trackingReference: String,
    @SerializedName("provider_order_id") val providerOrderId: String? = null,
    @SerializedName("provider_status") val providerStatus: String? = null,
    val reconciled: Boolean,
    val message: String,
    val shipment: ShipmentDto? = null
)

data class SyncShipmentResponseDto(
    @SerializedName("order_id") val orderId: Int,
    @SerializedName("shipment_id") val shipmentId: Int,
    @SerializedName("provider_order_id") val providerOrderId: String,
    @SerializedName("previous_status") val previousStatus: String,
    @SerializedName("current_status") val currentStatus: String,
    @SerializedName("raw_provider_status") val rawProviderStatus: String? = null,
    @SerializedName("raw_sub_status") val rawSubStatus: String? = null,
    val changed: Boolean,
    @SerializedName("event_created") val eventCreated: Boolean,
    @SerializedName("last_synced_at") val lastSyncedAt: String,
    @SerializedName("sync_version") val syncVersion: Int,
    @SerializedName("driver_name") val driverName: String? = null,
    @SerializedName("driver_phone") val driverPhone: String? = null,
    @SerializedName("driver_plate") val driverPlate: String? = null,
    @SerializedName("provider_supplier_id") val providerSupplierId: String? = null,
    @SerializedName("fee_reconciliation_status") val feeReconciliationStatus: String? = null,
    @SerializedName("discrepancy_code") val discrepancyCode: String? = null,
    val shipment: ShipmentDto
)

interface DeliveryApi {
    @POST("merchant/orders/{orderId}/call-shipper")
    suspend fun callShipper(
        @Path("orderId") orderId: Int,
        @Body request: CallShipperRequest
    ): ShipmentDto

    @POST("merchant/orders/{orderId}/reconcile-shipment")
    suspend fun reconcileShipment(
        @Path("orderId") orderId: Int
    ): ReconcileShipmentResponseDto

    @POST("merchant/orders/{orderId}/sync-shipment")
    suspend fun syncShipment(
        @Path("orderId") orderId: Int
    ): SyncShipmentResponseDto

    @GET("orders/{orderId}/shipment")
    suspend fun getShipment(@Path("orderId") orderId: Int): ShipmentDto

    @GET("merchant/shipments")
    suspend fun getShipments(): List<ShipmentDto>
}
