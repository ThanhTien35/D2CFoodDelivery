package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.data.GeocodingResult
import com.example.d2cfooddelivery.model.DeliveryLocation
import com.example.d2cfooddelivery.model.DeliveryLocationConfirmationStatus
import com.example.d2cfooddelivery.model.DeliveryLocationSource
import com.example.d2cfooddelivery.model.GeocodingCandidate
import com.example.d2cfooddelivery.model.ShippingQuote
import com.example.d2cfooddelivery.model.isValidCoordinatePair
import com.example.d2cfooddelivery.network.OrderItemRequest
import com.example.d2cfooddelivery.viewmodel.CheckoutQuoteCoordinator
import com.example.d2cfooddelivery.viewmodel.CheckoutQuoteSnapshot
import com.example.d2cfooddelivery.viewmodel.CheckoutQuoteState
import com.example.d2cfooddelivery.viewmodel.DeliveryLocationCoordinator
import com.example.d2cfooddelivery.viewmodel.DeliveryLocationState
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class DeliveryLocationStateTest {

    private fun quoteSnapshot(
        address: String,
        lat: Double? = null,
        lng: Double? = null,
        voucherCode: String? = null
    ) = CheckoutQuoteSnapshot(
        customerId = "customer-demo",
        customerName = "Nguyen Van A",
        phone = "0901234567",
        address = address,
        lat = lat,
        lng = lng,
        paymentMethod = "COD",
        voucherCode = voucherCode,
        items = listOf(OrderItemRequest(1, 1, emptyList(), "", 1))
    )

    private fun sampleQuote() = ShippingQuote(
        quoteId = "q_loc_1",
        provider = "AhaMove",
        environment = "AHAMOVE_STAGING",
        zoneId = null,
        fee = 20000,
        isMock = false,
        quotedAtEpochMs = 1_000_000L,
        expiresAtEpochMs = 9_999_999_999_999L,
        addressVerificationStatus = "COORDINATES_PROVIDED"
    )

    @Test
    fun initialAndSearchingStatesHaveNoConfirmedCoordinates() {
        val locCoord = DeliveryLocationCoordinator()
        assertTrue(locCoord.state is DeliveryLocationState.Idle)
        assertNull(locCoord.confirmedLocation)

        val reqId = locCoord.beginSearch("227 Nguyen Van Cu")
        assertTrue(locCoord.state is DeliveryLocationState.Searching)
        assertNull(locCoord.confirmedLocation)

        // Single candidate still requires explicit user confirmation (never auto-confirmed)
        val cand = GeocodingCandidate("227 Nguyen Van Cu, Q5, TP HCM", 10.7629, 106.6822)
        locCoord.onSearchResult(reqId, "227 Nguyen Van Cu", GeocodingResult.Success(listOf(cand)))
        assertTrue(locCoord.state is DeliveryLocationState.CandidatesAvailable)
        assertNull(locCoord.confirmedLocation)
    }

    @Test
    fun multipleCandidatesRequireSelectionAndConfirmation() {
        val locCoord = DeliveryLocationCoordinator()
        val c1 = GeocodingCandidate("227 Nguyen Van Cu, Q5", 10.7629, 106.6822)
        val c2 = GeocodingCandidate("227 Nguyen Van Cu, Q1", 10.7650, 106.6890)

        val reqId = locCoord.beginSearch("227 Nguyen Van Cu")
        locCoord.onSearchResult(reqId, "227 Nguyen Van Cu", GeocodingResult.Success(listOf(c1, c2)))

        // Cannot confirm before selecting
        assertNull(locCoord.confirmSelectedCandidate())

        locCoord.selectCandidate(c2)
        val confirmed = locCoord.confirmSelectedCandidate()!!
        assertEquals(10.7650, confirmed.latitude!!, 0.0001)
        assertEquals(106.6890, confirmed.longitude!!, 0.0001)
        assertEquals(DeliveryLocationConfirmationStatus.USER_CONFIRMED_CANDIDATE, confirmed.confirmationStatus)
    }

    @Test
    fun addressChangeClearsCoordinatesAndInvalidatesQuote() {
        val locCoord = DeliveryLocationCoordinator()
        val quoteCoord = CheckoutQuoteCoordinator { 1_000_000L }

        val cand = GeocodingCandidate("227 Nguyen Van Cu, Q5, TP HCM", 10.7629, 106.6822)
        val reqId = locCoord.beginSearch("227 Nguyen Van Cu")
        locCoord.onSearchResult(reqId, "227 Nguyen Van Cu", GeocodingResult.Success(listOf(cand)))
        locCoord.selectCandidate(cand)
        val confirmed = locCoord.confirmSelectedCandidate()!!

        val snapWithCoords = quoteSnapshot(
            address = confirmed.effectiveAddress,
            lat = confirmed.latitude,
            lng = confirmed.longitude
        )
        val qReq = quoteCoord.beginQuoteRequest(snapWithCoords)
        quoteCoord.onQuoteSuccess(qReq, snapWithCoords.fingerprint(), sampleQuote())
        assertTrue(quoteCoord.canSubmitOrder(snapWithCoords, storeAccepting = true))

        // User edits address -> clears coordinates AND invalidates quote
        locCoord.onAddressInputChanged("999 Le Loi, Q1")
        assertNull(locCoord.confirmedLocation)
        assertTrue(locCoord.state is DeliveryLocationState.Idle)

        val snapAfterEdit = quoteSnapshot(address = "999 Le Loi, Q1", lat = null, lng = null)
        quoteCoord.invalidateForInputChange(snapAfterEdit)
        assertTrue(quoteCoord.state is CheckoutQuoteState.StaleOrExpired)
        assertFalse(quoteCoord.canSubmitOrder(snapAfterEdit, storeAccepting = true))
    }

    @Test
    fun clearingLocationConfirmationInvalidatesQuoteAndAffectsQuoteIdentity() {
        val locCoord = DeliveryLocationCoordinator()
        val quoteCoord = CheckoutQuoteCoordinator { 1_000_000L }

        val cand = GeocodingCandidate("227 Nguyen Van Cu, Q5", 10.7629, 106.6822)
        val reqId = locCoord.beginSearch("227 Nguyen Van Cu")
        locCoord.onSearchResult(reqId, "227 Nguyen Van Cu", GeocodingResult.Success(listOf(cand)))
        locCoord.selectCandidate(cand)
        val confirmed = locCoord.confirmSelectedCandidate()!!

        val snapWithCoords = quoteSnapshot(confirmed.effectiveAddress, confirmed.latitude, confirmed.longitude)
        val snapWithoutCoords = quoteSnapshot(confirmed.effectiveAddress, null, null)
        assertFalse(snapWithCoords.fingerprint() == snapWithoutCoords.fingerprint())

        val qReq = quoteCoord.beginQuoteRequest(snapWithCoords)
        quoteCoord.onQuoteSuccess(qReq, snapWithCoords.fingerprint(), sampleQuote())
        assertTrue(quoteCoord.canSubmitOrder(snapWithCoords, storeAccepting = true))

        // Clearing location removes coordinates -> quote invalidated
        locCoord.clearConfirmedLocation(confirmed.effectiveAddress)
        assertNull(locCoord.confirmedLocation)
        quoteCoord.invalidateForInputChange(snapWithoutCoords)
        assertTrue(quoteCoord.state is CheckoutQuoteState.StaleOrExpired)
        assertFalse(quoteCoord.canSubmitOrder(snapWithoutCoords, storeAccepting = true))
    }

    @Test
    fun staleGeocodingResponseDoesNotOverwriteNewAddress() {
        val locCoord = DeliveryLocationCoordinator()
        val reqOld = locCoord.beginSearch("Old Address")
        locCoord.onAddressInputChanged("New Address")

        val staleCand = GeocodingCandidate("Old Address Resolved", 10.7629, 106.6822)
        locCoord.onSearchResult(reqOld, "Old Address", GeocodingResult.Success(listOf(staleCand)))

        assertTrue(locCoord.state is DeliveryLocationState.Idle)
        assertNull(locCoord.confirmedLocation)
    }

    @Test
    fun geocodingErrorCreatesNoCoordinatesAndInvalidCoordinatePairsRejected() {
        val locCoord = DeliveryLocationCoordinator()
        val reqId = locCoord.beginSearch("Unknown Place")
        locCoord.onSearchResult(reqId, "Unknown Place", GeocodingResult.Error("Network error"))
        assertTrue(locCoord.state is DeliveryLocationState.Error)
        assertNull(locCoord.confirmedLocation)

        assertFalse(isValidCoordinatePair(0.0, 0.0))
        assertFalse(isValidCoordinatePair(95.0, 106.6))
        assertFalse(isValidCoordinatePair(10.7, null))
        assertFalse(isValidCoordinatePair(Double.NaN, 106.6))
        assertTrue(isValidCoordinatePair(10.7629, 106.6822))
    }

    @Test
    fun addressOnlyContinuationHasNoFakeCoordinates_andQuoteRequestPreservesCoords() {
        val locCoord = DeliveryLocationCoordinator()
        val addressOnly = locCoord.confirmAddressOnly("227 Nguyen Van Cu")!!
        assertNull(addressOnly.latitude)
        assertNull(addressOnly.longitude)
        assertEquals(DeliveryLocationSource.ADDRESS_ONLY, addressOnly.source)
        assertEquals(DeliveryLocationConfirmationStatus.USER_CONFIRMED_ADDRESS_ONLY, addressOnly.confirmationStatus)

        val snapWithCoords = quoteSnapshot("227 Nguyen Van Cu, Q5", 10.7629, 106.6822)
        val req = snapWithCoords.toShippingQuoteRequest()
        assertEquals("227 Nguyen Van Cu, Q5", req.address)
        assertEquals(10.7629, req.lat!!, 0.0001)
        assertEquals(106.6822, req.lng!!, 0.0001)
    }
}
