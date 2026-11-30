package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.data.AddressGeocodingRepository
import com.example.d2cfooddelivery.data.GeocoderBackend
import com.example.d2cfooddelivery.data.GeocodingResult
import com.example.d2cfooddelivery.data.RawGeocodedAddress
import java.io.IOException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class AddressGeocodingRepositoryTest {

    private class FakeBackend(
        private val present: Boolean = true,
        private val onLookup: suspend (String, Int) -> List<RawGeocodedAddress> = { _, _ -> emptyList() }
    ) : GeocoderBackend {
        override fun isPresent(): Boolean = present
        override suspend fun lookup(address: String, maxResults: Int): List<RawGeocodedAddress> =
            onLookup(address, maxResults)
    }

    @Test
    fun mapsValidCandidatesAndFiltersInvalidOrMissingCoordinates() = runBlocking {
        val repo = AddressGeocodingRepository(
            FakeBackend(
                present = true,
                onLookup = { _, _ ->
                    listOf(
                        RawGeocodedAddress("227 Nguyen Van Cu, Q5, TP HCM", true, 10.7629, true, 106.6822),
                        RawGeocodedAddress("Missing Lng", true, 10.76, false, 0.0),
                        RawGeocodedAddress("Zero Zero", true, 0.0, true, 0.0),
                        RawGeocodedAddress("Out of range", true, 99.0, true, 106.6)
                    )
                }
            )
        )
        val res = repo.searchAddress("227 Nguyen Van Cu")
        assertTrue(res is GeocodingResult.Success)
        val candidates = (res as GeocodingResult.Success).candidates
        assertEquals(1, candidates.size)
        assertEquals("227 Nguyen Van Cu, Q5, TP HCM", candidates[0].displayAddress)
        assertEquals(10.7629, candidates[0].latitude, 0.0001)
        assertEquals(106.6822, candidates[0].longitude, 0.0001)
    }

    @Test
    fun returnsNoResultsWhenEmptyOrAllCandidatesInvalid() = runBlocking {
        val repo = AddressGeocodingRepository(
            FakeBackend(
                present = true,
                onLookup = { _, _ ->
                    listOf(RawGeocodedAddress("Invalid", false, 0.0, false, 0.0))
                }
            )
        )
        val res = repo.searchAddress("Dia chi khong ton tai")
        assertTrue(res is GeocodingResult.NoResults)
    }

    @Test
    fun returnsUnavailableWhenGeocoderNotPresent() = runBlocking {
        val repo = AddressGeocodingRepository(FakeBackend(present = false))
        val res = repo.searchAddress("227 Nguyen Van Cu")
        assertTrue(res is GeocodingResult.Unavailable)
    }

    @Test
    fun returnsErrorOnIoExceptionWithoutFabricatedFallback() = runBlocking {
        val repo = AddressGeocodingRepository(
            FakeBackend(present = true, onLookup = { _, _ -> throw IOException("grpc failed") })
        )
        val res = repo.searchAddress("227 Nguyen Van Cu")
        assertTrue(res is GeocodingResult.Error)
    }

    @Test(expected = CancellationException::class)
    fun propagatesCancellationException() = runBlocking {
        val repo = AddressGeocodingRepository(
            FakeBackend(present = true, onLookup = { _, _ -> throw CancellationException("cancelled") })
        )
        repo.searchAddress("227 Nguyen Van Cu")
        Unit
    }
}
