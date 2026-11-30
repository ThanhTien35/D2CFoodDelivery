package com.example.d2cfooddelivery.data

import com.example.d2cfooddelivery.model.ShippingQuote
import com.example.d2cfooddelivery.model.ShippingZone
import com.example.d2cfooddelivery.network.FoodDeliveryApi
import com.example.d2cfooddelivery.network.RetrofitClient
import com.example.d2cfooddelivery.network.ShippingQuoteRequest
import kotlinx.coroutines.CancellationException

object ShippingRepository {

    val zones = listOf(
        ShippingZone(
            id = "near",
            name = "Khu vực gần",
            fee = 15000
        ),
        ShippingZone(
            id = "middle",
            name = "Khu vực trung bình",
            fee = 25000
        ),
        ShippingZone(
            id = "far",
            name = "Khu vực xa",
            fee = 40000
        )
    )

    /** Legacy local demo helper retained only for backward compile compatibility. */
    fun getQuote(zoneId: String): ShippingQuote? {
        val zone = zones.find { it.id == zoneId }
            ?: return null

        return ShippingQuote(
            quoteId = "MOCK-${zone.id}",
            provider = "Mock Delivery",
            environment = "MOCK_DEMO",
            zoneId = zone.id,
            fee = zone.fee,
            isMock = true
        )
    }

    /**
     * Fetch a server-authoritative shipping quote from Backend POST /shipping/quote.
     * Never falls back to legacy zones or Mock Delivery on failure.
     */
    suspend fun fetchShippingQuote(
        request: ShippingQuoteRequest,
        api: FoodDeliveryApi = RetrofitClient.api
    ): Result<ShippingQuote> {
        return try {
            val response = api.createShippingQuote(request)
            Result.success(response.toDomain())
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            Result.failure(e)
        }
    }
}
