package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.notification.InMemoryDedupStorage
import com.example.d2cfooddelivery.notification.NotificationDedupStore
import java.util.concurrent.Callable
import java.util.concurrent.Executors
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NotificationDedupStoreTest {

    @Test
    fun `D01 D02 D03 D05 D12 deduplication persistence and bounded storage`() {
        val storage = InMemoryDedupStorage()
        val store = NotificationDedupStore(storage, maxEntries = 3)

        assertTrue(store.tryAcquire("nid-1"))
        assertFalse(store.tryAcquire("nid-1"))
        assertTrue(store.tryAcquire("nid-2"))

        // D03: Survives store reconstruction
        val store2 = NotificationDedupStore(storage, maxEntries = 3)
        assertFalse(store2.tryAcquire("nid-1"))
        assertTrue(store2.tryAcquire("nid-3"))

        // D12: Bounded at maxEntries=3; nid-4 evicts nid-1
        assertTrue(store2.tryAcquire("nid-4"))
        assertEquals(3, store2.size())
        assertFalse(store2.contains("nid-1"))
        assertTrue(store2.contains("nid-4"))
    }

    @Test
    fun `D04 concurrent duplicate receives allow only one winner`() {
        val store = NotificationDedupStore(InMemoryDedupStorage(), maxEntries = 50)
        val pool = Executors.newFixedThreadPool(4)
        try {
            val tasks = (1..16).map { Callable { store.tryAcquire("nid-concurrent") } }
            val results = pool.invokeAll(tasks).map { it.get() }
            assertEquals(1, results.count { it })
        } finally {
            pool.shutdown()
        }
    }
}
