package com.example.d2cfooddelivery.model

enum class DeliveryLocationSource {
    ADDRESS_ONLY,
    ANDROID_GEOCODER
}

enum class DeliveryLocationConfirmationStatus {
    UNCONFIRMED_ADDRESS_ONLY,
    GEOCODING_CANDIDATE,
    USER_CONFIRMED_CANDIDATE,
    USER_CONFIRMED_ADDRESS_ONLY
}

fun isValidCoordinatePair(lat: Double?, lng: Double?): Boolean {
    if (lat == null || lng == null) return false
    if (!lat.isFinite() || !lng.isFinite()) return false
    if (lat < -90.0 || lat > 90.0 || lng < -180.0 || lng > 180.0) return false
    if (lat == 0.0 && lng == 0.0) return false
    return true
}

data class GeocodingCandidate(
    val displayAddress: String,
    val latitude: Double,
    val longitude: Double,
    val source: DeliveryLocationSource = DeliveryLocationSource.ANDROID_GEOCODER
) {
    init {
        require(displayAddress.isNotBlank()) { "Candidate address must not be blank" }
        require(isValidCoordinatePair(latitude, longitude)) {
            "Candidate coordinates must be valid and non-(0.0, 0.0)"
        }
    }
}

data class DeliveryLocation(
    val originalAddress: String,
    val resolvedAddress: String? = null,
    val latitude: Double? = null,
    val longitude: Double? = null,
    val source: DeliveryLocationSource = DeliveryLocationSource.ADDRESS_ONLY,
    val confirmationStatus: DeliveryLocationConfirmationStatus = DeliveryLocationConfirmationStatus.UNCONFIRMED_ADDRESS_ONLY
) {
    init {
        require(originalAddress.isNotBlank()) { "Original address must not be blank" }
        require((latitude == null) == (longitude == null)) {
            "latitude and longitude must both be provided or both be null"
        }
        if (latitude != null && longitude != null) {
            require(isValidCoordinatePair(latitude, longitude)) {
                "Coordinates must be valid and non-(0.0, 0.0)"
            }
        }
    }

    val effectiveAddress: String
        get() = resolvedAddress?.trim()?.takeIf { it.isNotEmpty() } ?: originalAddress.trim()
}
