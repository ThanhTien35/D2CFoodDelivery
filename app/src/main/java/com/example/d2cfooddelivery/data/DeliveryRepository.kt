package com.example.d2cfooddelivery.data

import com.example.d2cfooddelivery.model.DeliveryError
import com.example.d2cfooddelivery.model.DeliveryErrorCategory
import com.example.d2cfooddelivery.model.DeliveryShipment
import com.example.d2cfooddelivery.model.DeliveryTracking
import com.example.d2cfooddelivery.model.ReconciliationResult
import com.example.d2cfooddelivery.model.SyncShipmentResult
import com.example.d2cfooddelivery.network.CallShipperRequest
import com.example.d2cfooddelivery.network.DeliveryApi
import com.example.d2cfooddelivery.network.RetrofitClient
import com.example.d2cfooddelivery.network.TrackingApi
import com.example.d2cfooddelivery.network.parseApiError
import com.example.d2cfooddelivery.network.parseHttpErrorBody
import com.google.gson.JsonParser
import kotlinx.coroutines.CancellationException
import retrofit2.HttpException

object DeliveryRepository {

    suspend fun callShipper(
        orderId: Int,
        deliveryNote: String = "",
        api: DeliveryApi = RetrofitClient.deliveryApi
    ): Result<DeliveryShipment> {
        return try {
            val dto = api.callShipper(orderId, CallShipperRequest(deliveryNote.trim()))
            Result.success(dto.toDomain())
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    suspend fun getShipment(
        orderId: Int,
        api: DeliveryApi = RetrofitClient.deliveryApi
    ): Result<DeliveryShipment> {
        return try {
            val dto = api.getShipment(orderId)
            Result.success(dto.toDomain())
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    suspend fun reconcileShipment(
        orderId: Int,
        api: DeliveryApi = RetrofitClient.deliveryApi
    ): Result<ReconciliationResult> {
        return try {
            val dto = api.reconcileShipment(orderId)
            Result.success(dto.toDomain())
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    suspend fun syncShipment(
        orderId: Int,
        api: DeliveryApi = RetrofitClient.deliveryApi
    ): Result<SyncShipmentResult> {
        return try {
            val dto = api.syncShipment(orderId)
            Result.success(dto.toDomain())
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    suspend fun getTracking(
        orderId: Int,
        api: TrackingApi = RetrofitClient.trackingApi
    ): Result<DeliveryTracking> {
        return try {
            val dto = api.tracking(orderId)
            Result.success(dto.toDomain())
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    fun classifyDeliveryError(error: Throwable): DeliveryError {
        val rawBody = if (error is HttpException) {
            try {
                error.response()?.errorBody()?.string().orEmpty()
            } catch (_: Exception) {
                ""
            }
        } else {
            ""
        }

        val parsed = if (error is HttpException) {
            parseHttpErrorBody(error.code(), rawBody)
        } else {
            parseApiError(error)
        }
        var originalFee: Int? = null
        var currentFee: Int? = null
        var trackingRef: String? = null
        var providerOrderId: String? = null

        if (rawBody.isNotBlank()) {
            try {
                val root = JsonParser.parseString(rawBody)
                if (root.isJsonObject) {
                    val detail = root.asJsonObject.get("detail")
                    if (detail != null && detail.isJsonObject) {
                        val obj = detail.asJsonObject
                        originalFee = obj.get("original_fee")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt
                        currentFee = obj.get("current_fee")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt
                        trackingRef = obj.get("tracking_reference")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString?.trim()?.takeIf { it.isNotEmpty() }
                        providerOrderId = obj.get("provider_order_id")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString?.trim()?.takeIf { it.isNotEmpty() }
                    }
                }
            } catch (_: Exception) {
                // Keep safe parsed error without exposing raw payload
            }
        }

        val category = when (parsed.code) {
            "SHIPPING_FEE_CHANGED", "AMBIGUOUS_ESTIMATE_FEE" -> DeliveryErrorCategory.FEE_MISMATCH
            "SHIPMENT_CREATION_IN_PROGRESS" -> DeliveryErrorCategory.CREATION_IN_PROGRESS
            "RECONCILIATION_REQUIRED",
            "CREATE_ORDER_UNKNOWN_OUTCOME",
            "POST_CREATE_PERSIST_FAILED",
            "INSUFFICIENT_CORROBORATING_METADATA" -> DeliveryErrorCategory.UNKNOWN_CREATION_OUTCOME
            "RECONCILIATION_CONFLICT",
            "DUPLICATE_OR_CONFLICT",
            "PROVIDER_CREATE_CONFLICT",
            "STALE_PROVIDER_EVENT",
            "CONCURRENT_OR_STALE_SYNC",
            "PROVIDER_IDENTITY_MISMATCH",
            "TRACKING_REFERENCE_MISMATCH" -> DeliveryErrorCategory.RECONCILIATION_CONFLICT
            "MOCK_ADVANCE_NOT_ALLOWED",
            "PRODUCTION_CREATE_ORDER_DISABLED",
            "RECONCILIATION_NOT_APPLICABLE_IN_MOCK",
            "SYNC_NOT_APPLICABLE_IN_MOCK",
            "SYNC_NOT_APPLICABLE_FOR_MOCK",
            "PRODUCTION_SYNC_DISABLED" -> DeliveryErrorCategory.MOCK_ISOLATION_BLOCKED
            "ORDER_NOT_READY",
            "ORDER_NO_LONGER_READY",
            "ORDER_NOT_FOUND",
            "PROVIDER_ENVIRONMENT_MISMATCH",
            "MISSING_SHIPPING_SNAPSHOT",
            "INVALID_DELIVERY_COORDS",
            "INVALID_PICKUP_COORDS",
            "FINANCIAL_SNAPSHOT_MISMATCH",
            "COD_SNAPSHOT_MISMATCH",
            "INVALID_PAYMENT_SNAPSHOT",
            "INVALID_SNAPSHOT_INPUT",
            "PRECHECK_ESTIMATE_FAILED",
            "CREATE_ORDER_REJECTED",
            "ORDER_LOCKED_FOR_DELIVERY",
            "CONCURRENT_STATUS_OR_DISPATCH_CONFLICT" -> DeliveryErrorCategory.PRE_DISPATCH_FAILURE
            "PROVIDER_CONFIGURATION_ERROR",
            "PROVIDER_TIMEOUT",
            "PROVIDER_UNAVAILABLE",
            "PROVIDER_AUTH_ERROR",
            "INVALID_PROVIDER_RESPONSE",
            "PROVIDER_API_ERROR",
            "NETWORK_ERROR" -> DeliveryErrorCategory.CONFIGURATION_OR_TRANSPORT
            else -> if (parsed.httpStatus == 409) DeliveryErrorCategory.GENERIC_CONFLICT else DeliveryErrorCategory.OTHER
        }

        return DeliveryError(
            httpStatus = parsed.httpStatus,
            code = parsed.code,
            message = parsed.message,
            category = category,
            originalFee = originalFee,
            currentFee = currentFee,
            trackingReference = trackingRef,
            providerOrderId = providerOrderId
        )
    }
}
