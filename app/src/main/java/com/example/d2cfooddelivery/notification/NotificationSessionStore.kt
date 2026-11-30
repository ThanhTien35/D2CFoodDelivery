package com.example.d2cfooddelivery.notification

import android.content.Context
import android.content.SharedPreferences
import java.util.UUID

enum class RegistrationState {
    INACTIVE,
    PENDING,
    ACTIVE,
    UNAVAILABLE
}

data class NotificationSessionSnapshot(
    val installationId: String,
    val sessionGeneration: Long,
    val isLoggedIn: Boolean,
    val principalId: String?,
    val principalRole: NotificationRole?,
    val bindingVersion: Int,
    val registrationState: RegistrationState,
    val pendingUnregisterInstallationId: String?,
    val pendingUnregisterBindingVersion: Int?
) {
    fun matchesRecipient(role: NotificationRole, intendedRecipientId: String): Boolean =
        isLoggedIn && principalRole == role && principalId == intendedRecipientId
}

interface SessionKeyValueStorage {
    fun getString(key: String): String?
    fun getInt(key: String, default: Int): Int
    fun getLong(key: String, default: Long): Long
    fun getBoolean(key: String, default: Boolean): Boolean
    fun putValues(block: SessionEditor.() -> Unit)
}

interface SessionEditor {
    fun putString(key: String, value: String?)
    fun putInt(key: String, value: Int)
    fun putLong(key: String, value: Long)
    fun putBoolean(key: String, value: Boolean)
}

class SharedPrefsSessionStorage(private val prefs: SharedPreferences) : SessionKeyValueStorage {
    override fun getString(key: String): String? = prefs.getString(key, null)
    override fun getInt(key: String, default: Int): Int = prefs.getInt(key, default)
    override fun getLong(key: String, default: Long): Long = prefs.getLong(key, default)
    override fun getBoolean(key: String, default: Boolean): Boolean = prefs.getBoolean(key, default)
    override fun putValues(block: SessionEditor.() -> Unit) {
        val ed = prefs.edit()
        object : SessionEditor {
            override fun putString(key: String, value: String?) {
                if (value == null) ed.remove(key) else ed.putString(key, value)
            }
            override fun putInt(key: String, value: Int) { ed.putInt(key, value) }
            override fun putLong(key: String, value: Long) { ed.putLong(key, value) }
            override fun putBoolean(key: String, value: Boolean) { ed.putBoolean(key, value) }
        }.block()
        ed.apply()
    }
}

class InMemorySessionStorage : SessionKeyValueStorage {
    private val map = mutableMapOf<String, Any?>()
    override fun getString(key: String): String? = map[key] as? String
    override fun getInt(key: String, default: Int): Int = (map[key] as? Int) ?: default
    override fun getLong(key: String, default: Long): Long = (map[key] as? Long) ?: default
    override fun getBoolean(key: String, default: Boolean): Boolean = (map[key] as? Boolean) ?: default
    override fun putValues(block: SessionEditor.() -> Unit) {
        object : SessionEditor {
            override fun putString(key: String, value: String?) {
                if (value == null) map.remove(key) else map[key] = value
            }
            override fun putInt(key: String, value: Int) { map[key] = value }
            override fun putLong(key: String, value: Long) { map[key] = value }
            override fun putBoolean(key: String, value: Boolean) { map[key] = value }
        }.block()
    }
}

/**
 * Thread-safe persistent notification session store.
 * App login state is NOT persisted across process restarts in MainActivity/AppNavigation,
 * so [restoreIfAppSessionActive] suppresses stale notification bindings when logged out.
 */
class NotificationSessionStore(
    private val storage: SessionKeyValueStorage,
    private val uuidGenerator: () -> String = { UUID.randomUUID().toString() }
) {
    private val lock = Any()

    init {
        synchronized(lock) {
            if (storage.getString(KEY_INSTALL_ID).isNullOrBlank()) {
                storage.putValues { putString(KEY_INSTALL_ID, uuidGenerator()) }
            }
        }
    }

    fun snapshot(): NotificationSessionSnapshot = synchronized(lock) {
        NotificationSessionSnapshot(
            installationId = storage.getString(KEY_INSTALL_ID)!!,
            sessionGeneration = storage.getLong(KEY_GEN, 0L),
            isLoggedIn = storage.getBoolean(KEY_LOGGED_IN, false),
            principalId = storage.getString(KEY_PRINCIPAL_ID),
            principalRole = NotificationRole.parseOrNull(storage.getString(KEY_PRINCIPAL_ROLE)),
            bindingVersion = storage.getInt(KEY_BINDING_VER, 0),
            registrationState = parseState(storage.getString(KEY_REG_STATE)),
            pendingUnregisterInstallationId = storage.getString(KEY_PENDING_UNREG_INSTALL),
            pendingUnregisterBindingVersion = storage.getInt(KEY_PENDING_UNREG_VER, -1).takeIf { it > 0 }
        )
    }

    fun getCachedToken(): String? = synchronized(lock) { storage.getString(KEY_CACHED_TOKEN) }

    fun setCachedToken(token: String) = synchronized(lock) {
        storage.putValues { putString(KEY_CACHED_TOKEN, token.trim()) }
    }

    fun beginSession(principalId: String, role: NotificationRole): NotificationSessionSnapshot = synchronized(lock) {
        val nextGen = storage.getLong(KEY_GEN, 0L) + 1L
        val nextVer = storage.getInt(KEY_BINDING_VER, 0) + 1
        storage.putValues {
            putLong(KEY_GEN, nextGen)
            putBoolean(KEY_LOGGED_IN, true)
            putString(KEY_PRINCIPAL_ID, principalId.trim())
            putString(KEY_PRINCIPAL_ROLE, role.name)
            putInt(KEY_BINDING_VER, nextVer)
            putString(KEY_REG_STATE, RegistrationState.PENDING.name)
        }
        snapshot()
    }

    /** Persist a newer binding version before dispatching a token-rotation registration. */
    fun allocateNextBindingVersionForRotation(): NotificationSessionSnapshot? = synchronized(lock) {
        if (!storage.getBoolean(KEY_LOGGED_IN, false)) return@synchronized null
        val nextVer = storage.getInt(KEY_BINDING_VER, 0) + 1
        storage.putValues {
            putInt(KEY_BINDING_VER, nextVer)
            putString(KEY_REG_STATE, RegistrationState.PENDING.name)
        }
        snapshot()
    }

    fun markRegistrationActive(expectedGeneration: Long, serverBindingVersion: Int): Boolean = synchronized(lock) {
        if (storage.getLong(KEY_GEN, 0L) != expectedGeneration || !storage.getBoolean(KEY_LOGGED_IN, false)) {
            return false
        }
        val currentVer = storage.getInt(KEY_BINDING_VER, 0)
        storage.putValues {
            putInt(KEY_BINDING_VER, maxOf(currentVer, serverBindingVersion))
            putString(KEY_REG_STATE, RegistrationState.ACTIVE.name)
        }
        true
    }

    fun markRegistrationUnavailable(expectedGeneration: Long): Boolean = synchronized(lock) {
        if (storage.getLong(KEY_GEN, 0L) != expectedGeneration || !storage.getBoolean(KEY_LOGGED_IN, false)) {
            return false
        }
        storage.putValues { putString(KEY_REG_STATE, RegistrationState.UNAVAILABLE.name) }
        true
    }

    fun invalidateSessionForLogout(): Pair<NotificationSessionSnapshot, Pair<String, Int>?> = synchronized(lock) {
        val wasLoggedIn = storage.getBoolean(KEY_LOGGED_IN, false)
        val installId = storage.getString(KEY_INSTALL_ID)!!
        val prevVer = storage.getInt(KEY_BINDING_VER, 0)
        val nextGen = storage.getLong(KEY_GEN, 0L) + 1L
        val unregisterTarget = if (wasLoggedIn && prevVer > 0) (installId to prevVer) else null

        storage.putValues {
            putLong(KEY_GEN, nextGen)
            putBoolean(KEY_LOGGED_IN, false)
            putString(KEY_PRINCIPAL_ID, null)
            putString(KEY_PRINCIPAL_ROLE, null)
            putString(KEY_REG_STATE, RegistrationState.INACTIVE.name)
            if (unregisterTarget != null) {
                putString(KEY_PENDING_UNREG_INSTALL, unregisterTarget.first)
                putInt(KEY_PENDING_UNREG_VER, unregisterTarget.second)
            }
        }
        snapshot() to unregisterTarget
    }

    fun clearPendingUnregister(installationId: String, bindingVersion: Int) = synchronized(lock) {
        val curInst = storage.getString(KEY_PENDING_UNREG_INSTALL)
        val curVer = storage.getInt(KEY_PENDING_UNREG_VER, -1)
        if (curInst == installationId && curVer <= bindingVersion) {
            storage.putValues {
                putString(KEY_PENDING_UNREG_INSTALL, null)
                putInt(KEY_PENDING_UNREG_VER, -1)
            }
        }
    }

    /**
     * Called on app startup when no active login session exists.
     * Clears any leftover logged-in notification principal without resetting monotonic binding_version.
     */
    fun suppressInactiveAppSessionOnStartup(isAppSessionLoggedIn: Boolean) = synchronized(lock) {
        if (!isAppSessionLoggedIn && storage.getBoolean(KEY_LOGGED_IN, false)) {
            invalidateSessionForLogout()
        }
    }

    private fun parseState(raw: String?): RegistrationState =
        RegistrationState.entries.firstOrNull { it.name == raw } ?: RegistrationState.INACTIVE

    companion object {
        private const val KEY_INSTALL_ID = "install_id"
        private const val KEY_GEN = "session_gen"
        private const val KEY_LOGGED_IN = "logged_in"
        private const val KEY_PRINCIPAL_ID = "principal_id"
        private const val KEY_PRINCIPAL_ROLE = "principal_role"
        private const val KEY_BINDING_VER = "binding_version"
        private const val KEY_REG_STATE = "reg_state"
        private const val KEY_CACHED_TOKEN = "cached_token"
        private const val KEY_PENDING_UNREG_INSTALL = "pending_unreg_install"
        private const val KEY_PENDING_UNREG_VER = "pending_unreg_ver"

        fun create(context: Context): NotificationSessionStore {
            val prefs = context.getSharedPreferences("d2c_notification_session", Context.MODE_PRIVATE)
            return NotificationSessionStore(SharedPrefsSessionStorage(prefs))
        }
    }
}
