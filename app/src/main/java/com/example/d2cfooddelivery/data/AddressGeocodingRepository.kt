package com.example.d2cfooddelivery.data

import android.content.Context
import android.location.Address
import android.location.Geocoder
import android.os.Build
import com.example.d2cfooddelivery.model.DeliveryLocationSource
import com.example.d2cfooddelivery.model.GeocodingCandidate
import com.example.d2cfooddelivery.model.isValidCoordinatePair
import java.io.IOException
import java.util.Locale
import kotlin.coroutines.resume
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext

data class RawGeocodedAddress(
    val formattedAddress: String?,
    val hasLatitude: Boolean,
    val latitude: Double,
    val hasLongitude: Boolean,
    val longitude: Double
)

sealed interface GeocodingResult {
    data class Success(val candidates: List<GeocodingCandidate>) : GeocodingResult
    data object NoResults : GeocodingResult
    data object Unavailable : GeocodingResult
    data class Error(val message: String) : GeocodingResult
}

interface GeocoderBackend {
    fun isPresent(): Boolean
    suspend fun lookup(address: String, maxResults: Int): List<RawGeocodedAddress>
}

fun mapRawAddressesToCandidates(
    rawAddresses: List<RawGeocodedAddress>,
    fallbackAddress: String
): GeocodingResult {
    val cleanFallback = fallbackAddress.trim()
    val candidates = rawAddresses
        .mapNotNull { raw ->
            if (!raw.hasLatitude || !raw.hasLongitude) return@mapNotNull null
            if (!isValidCoordinatePair(raw.latitude, raw.longitude)) return@mapNotNull null
            val display = raw.formattedAddress?.trim()?.takeIf { it.isNotEmpty() } ?: cleanFallback
            if (display.isEmpty()) return@mapNotNull null
            GeocodingCandidate(
                displayAddress = display,
                latitude = raw.latitude,
                longitude = raw.longitude,
                source = DeliveryLocationSource.ANDROID_GEOCODER
            )
        }
        .distinctBy { Triple(it.displayAddress, it.latitude, it.longitude) }

    return if (candidates.isEmpty()) {
        GeocodingResult.NoResults
    } else {
        GeocodingResult.Success(candidates)
    }
}

private fun Address.toRawGeocodedAddress(): RawGeocodedAddress {
    val lines = (0..maxAddressLineIndex).mapNotNull { idx ->
        getAddressLine(idx)?.trim()?.takeIf { it.isNotEmpty() }
    }
    val formatted = lines.joinToString(", ").takeIf { it.isNotEmpty() }
        ?: listOfNotNull(featureName, thoroughfare, subLocality, locality, adminArea)
            .map { it.trim() }
            .filter { it.isNotEmpty() }
            .joinToString(", ")
            .takeIf { it.isNotEmpty() }

    return RawGeocodedAddress(
        formattedAddress = formatted,
        hasLatitude = hasLatitude(),
        latitude = if (hasLatitude()) latitude else Double.NaN,
        hasLongitude = hasLongitude(),
        longitude = if (hasLongitude()) longitude else Double.NaN
    )
}

class AndroidGeocoderBackend(
    private val context: Context
) : GeocoderBackend {

    override fun isPresent(): Boolean = Geocoder.isPresent()

    override suspend fun lookup(address: String, maxResults: Int): List<RawGeocodedAddress> {
        val geocoder = Geocoder(context, Locale.forLanguageTag("vi-VN"))
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            return suspendCancellableCoroutine { cont ->
                try {
                    geocoder.getFromLocationName(
                        address,
                        maxResults,
                        object : Geocoder.GeocodeListener {
                            override fun onGeocode(addresses: MutableList<Address>) {
                                if (cont.isActive) {
                                    cont.resume(addresses.map { it.toRawGeocodedAddress() })
                                }
                            }

                            override fun onError(errorMessage: String?) {
                                if (cont.isActive) {
                                    cont.resume(emptyList())
                                }
                            }
                        }
                    )
                } catch (e: Exception) {
                    if (cont.isActive) {
                        cont.resume(emptyList())
                    }
                }
            }
        }

        @Suppress("DEPRECATION")
        return withContext(Dispatchers.IO) {
            val results = geocoder.getFromLocationName(address, maxResults) ?: emptyList()
            results.map { it.toRawGeocodedAddress() }
        }
    }
}

class AddressGeocodingRepository(
    private val backend: GeocoderBackend
) {
    suspend fun searchAddress(address: String, maxResults: Int = 5): GeocodingResult {
        val trimmed = address.trim()
        if (trimmed.isEmpty()) {
            return GeocodingResult.Error("Vui lòng nhập địa chỉ giao hàng.")
        }
        if (!backend.isPresent()) {
            return GeocodingResult.Unavailable
        }
        return try {
            val raw = backend.lookup(trimmed, maxResults)
            mapRawAddressesToCandidates(raw, trimmed)
        } catch (e: CancellationException) {
            throw e
        } catch (_: IOException) {
            GeocodingResult.Error("Không thể tra cứu vị trí. Vui lòng kiểm tra kết nối mạng.")
        } catch (_: IllegalArgumentException) {
            GeocodingResult.Error("Địa chỉ tìm kiếm không hợp lệ.")
        } catch (_: Exception) {
            GeocodingResult.Error("Không thể tìm vị trí giao hàng lúc này.")
        }
    }
}
