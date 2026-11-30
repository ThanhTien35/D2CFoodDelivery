package com.example.d2cfooddelivery.notification

import android.content.Context
import android.content.SharedPreferences

interface DedupKeyValueStorage {
    fun getString(key: String): String?
    fun putString(key: String, value: String)
}

class SharedPrefsDedupStorage(private val prefs: SharedPreferences) : DedupKeyValueStorage {
    override fun getString(key: String): String? = prefs.getString(key, null)
    override fun putString(key: String, value: String) {
        prefs.edit().putString(key, value).apply()
    }
}

class InMemoryDedupStorage : DedupKeyValueStorage {
    private val map = mutableMapOf<String, String>()
    override fun getString(key: String): String? = map[key]
    override fun putString(key: String, value: String) {
        map[key] = value
    }
}

/**
 * Bounded, persistent, thread-safe deduplication store keyed by stable notification_id.
 * Retains up to [maxEntries] most recent IDs (LRU/FIFO eviction), storing no message bodies.
 */
class NotificationDedupStore(
    private val storage: DedupKeyValueStorage,
    private val maxEntries: Int = 200
) {
    private val lock = Any()
    private val orderedIds = ArrayDeque<String>()
    private val idSet = HashSet<String>()

    init {
        loadLocked()
    }

    private fun loadLocked() {
        val raw = storage.getString(KEY_IDS).orEmpty()
        if (raw.isBlank()) return
        raw.split('\n').forEach { entry ->
            val trimmed = entry.trim()
            if (trimmed.isNotEmpty() && idSet.add(trimmed)) {
                orderedIds.addLast(trimmed)
            }
        }
        trimToBoundLocked()
    }

    private fun trimToBoundLocked() {
        while (orderedIds.size > maxEntries) {
            val oldest = orderedIds.removeFirst()
            idSet.remove(oldest)
        }
    }

    fun tryAcquire(notificationId: String): Boolean {
        val clean = notificationId.trim()
        if (clean.isEmpty()) return false
        synchronized(lock) {
            if (!idSet.add(clean)) {
                return false
            }
            orderedIds.addLast(clean)
            trimToBoundLocked()
            storage.putString(KEY_IDS, orderedIds.joinToString("\n"))
            return true
        }
    }

    fun contains(notificationId: String): Boolean = synchronized(lock) {
        idSet.contains(notificationId.trim())
    }

    fun size(): Int = synchronized(lock) { orderedIds.size }

    companion object {
        private const val KEY_IDS = "dedup_notification_ids"

        fun create(context: Context): NotificationDedupStore {
            val prefs = context.getSharedPreferences("d2c_notification_dedup", Context.MODE_PRIVATE)
            return NotificationDedupStore(SharedPrefsDedupStorage(prefs))
        }
    }
}
