package com.example.d2cfooddelivery.viewmodel

import com.example.d2cfooddelivery.data.GeocodingResult
import com.example.d2cfooddelivery.model.DeliveryLocation
import com.example.d2cfooddelivery.model.DeliveryLocationConfirmationStatus
import com.example.d2cfooddelivery.model.DeliveryLocationSource
import com.example.d2cfooddelivery.model.GeocodingCandidate

sealed interface DeliveryLocationState {
    data object Idle : DeliveryLocationState

    data class Searching(
        val requestId: Long,
        val originalAddress: String
    ) : DeliveryLocationState

    data class CandidatesAvailable(
        val requestId: Long,
        val originalAddress: String,
        val candidates: List<GeocodingCandidate>,
        val selectedCandidate: GeocodingCandidate? = null
    ) : DeliveryLocationState

    data class Confirmed(
        val location: DeliveryLocation
    ) : DeliveryLocationState

    data class NoResults(
        val originalAddress: String
    ) : DeliveryLocationState

    data class Unavailable(
        val originalAddress: String
    ) : DeliveryLocationState

    data class Error(
        val originalAddress: String,
        val message: String
    ) : DeliveryLocationState
}

/**
 * Pure-Kotlin coordinator for delivery address geocoding, candidate selection,
 * explicit user confirmation, stale-response protection, and address-change invalidation.
 */
class DeliveryLocationCoordinator {
    private var currentGenerationId: Long = 0L
    private var activeAddress: String = ""
    private var _state: DeliveryLocationState = DeliveryLocationState.Idle

    val state: DeliveryLocationState
        get() = _state

    val confirmedLocation: DeliveryLocation?
        get() = (_state as? DeliveryLocationState.Confirmed)?.location

    @Synchronized
    fun beginSearch(address: String): Long {
        val cleaned = address.trim()
        require(cleaned.isNotEmpty()) { "Địa chỉ tìm kiếm không được để trống" }
        currentGenerationId += 1L
        activeAddress = cleaned
        _state = DeliveryLocationState.Searching(
            requestId = currentGenerationId,
            originalAddress = cleaned
        )
        return currentGenerationId
    }

    @Synchronized
    fun onSearchResult(
        requestId: Long,
        searchedAddress: String,
        result: GeocodingResult
    ) {
        if (requestId != currentGenerationId || searchedAddress.trim() != activeAddress) {
            return
        }
        _state = when (result) {
            is GeocodingResult.Success -> {
                if (result.candidates.isEmpty()) {
                    DeliveryLocationState.NoResults(activeAddress)
                } else {
                    DeliveryLocationState.CandidatesAvailable(
                        requestId = requestId,
                        originalAddress = activeAddress,
                        candidates = result.candidates,
                        selectedCandidate = null
                    )
                }
            }
            GeocodingResult.NoResults -> DeliveryLocationState.NoResults(activeAddress)
            GeocodingResult.Unavailable -> DeliveryLocationState.Unavailable(activeAddress)
            is GeocodingResult.Error -> DeliveryLocationState.Error(activeAddress, result.message)
        }
    }

    @Synchronized
    fun selectCandidate(candidate: GeocodingCandidate) {
        val current = _state as? DeliveryLocationState.CandidatesAvailable ?: return
        if (!current.candidates.contains(candidate)) return
        _state = current.copy(selectedCandidate = candidate)
    }

    @Synchronized
    fun confirmSelectedCandidate(): DeliveryLocation? {
        val current = _state as? DeliveryLocationState.CandidatesAvailable ?: return null
        val selected = current.selectedCandidate ?: return null
        val confirmed = DeliveryLocation(
            originalAddress = current.originalAddress,
            resolvedAddress = selected.displayAddress,
            latitude = selected.latitude,
            longitude = selected.longitude,
            source = selected.source,
            confirmationStatus = DeliveryLocationConfirmationStatus.USER_CONFIRMED_CANDIDATE
        )
        activeAddress = confirmed.effectiveAddress
        _state = DeliveryLocationState.Confirmed(confirmed)
        return confirmed
    }

    @Synchronized
    fun confirmAddressOnly(address: String): DeliveryLocation? {
        val cleaned = address.trim()
        if (cleaned.isEmpty()) return null
        currentGenerationId += 1L
        activeAddress = cleaned
        val confirmed = DeliveryLocation(
            originalAddress = cleaned,
            resolvedAddress = null,
            latitude = null,
            longitude = null,
            source = DeliveryLocationSource.ADDRESS_ONLY,
            confirmationStatus = DeliveryLocationConfirmationStatus.USER_CONFIRMED_ADDRESS_ONLY
        )
        _state = DeliveryLocationState.Confirmed(confirmed)
        return confirmed
    }

    @Synchronized
    fun clearConfirmedLocation(currentAddress: String) {
        currentGenerationId += 1L
        activeAddress = currentAddress.trim()
        _state = DeliveryLocationState.Idle
    }

    @Synchronized
    fun onAddressInputChanged(newAddress: String) {
        val cleaned = newAddress.trim()
        val current = _state
        if (current is DeliveryLocationState.Confirmed) {
            if (cleaned == current.location.effectiveAddress) {
                return
            }
        }
        if (cleaned == activeAddress && current is DeliveryLocationState.Idle) {
            return
        }
        currentGenerationId += 1L
        activeAddress = cleaned
        _state = DeliveryLocationState.Idle
    }
}
