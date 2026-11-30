package com.example.d2cfooddelivery.viewmodel

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.example.d2cfooddelivery.data.toDemoOrder
import com.example.d2cfooddelivery.model.DemoOrder
import com.example.d2cfooddelivery.model.OrderStatus
import com.example.d2cfooddelivery.network.RetrofitClient
import com.example.d2cfooddelivery.network.TrackingEventDto
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

class OrderSyncViewModel(
    application: Application
) : AndroidViewModel(application) {

    private val api = RetrofitClient.api
    private val sessionCoordinator = OrderSessionCoordinator()
    private var activeSyncJob: Job? = null

    private val _orders = MutableStateFlow<List<DemoOrder>>(
        emptyList()
    )
    val orders = _orders.asStateFlow()

    private val _syncing = MutableStateFlow(false)
    val syncing = _syncing.asStateFlow()

    private val _syncError = MutableStateFlow("")
    val syncError = _syncError.asStateFlow()

    private val _newOrderCount = MutableStateFlow(0)
    val newOrderCount = _newOrderCount.asStateFlow()

    private val _soundEvent = MutableStateFlow(0L)
    val soundEvent = _soundEvent.asStateFlow()

    private var merchantInitialized = false
    private var knownPendingIds = emptySet<String>()

    fun startMerchantSession() {
        activeSyncJob?.cancel()
        sessionCoordinator.startSession(role = "Merchant", customerId = null)
        _orders.value = emptyList()
        merchantInitialized = false
        knownPendingIds = emptySet()
        _newOrderCount.value = 0
        _syncError.value = ""
    }

    fun startCustomerSession(customerId: String = RemoteViewModel.DEMO_CUSTOMER_ID) {
        activeSyncJob?.cancel()
        sessionCoordinator.startSession(role = "Customer", customerId = customerId)
        _orders.value = emptyList()
        merchantInitialized = false
        knownPendingIds = emptySet()
        _newOrderCount.value = 0
        _syncError.value = ""
    }

    fun clearSession() {
        activeSyncJob?.cancel()
        sessionCoordinator.clearSession()
        _orders.value = emptyList()
        merchantInitialized = false
        knownPendingIds = emptySet()
        _newOrderCount.value = 0
        _syncError.value = ""
        _syncing.value = false
    }

    fun clearMerchantAlert() {
        _newOrderCount.value = 0
    }

    fun refreshInBackground(
        customerOnly: Boolean
    ) {
        activeSyncJob = viewModelScope.launch {
            syncOrders(customerOnly)
        }
    }

    fun refreshOnReturnToMerchantHome() {
        if (sessionCoordinator.state.role != "Merchant") return
        activeSyncJob?.cancel()
        activeSyncJob = viewModelScope.launch {
            syncOrders(customerOnly = false, force = true)
        }
    }

    suspend fun syncOrders(
        customerOnly: Boolean,
        force: Boolean = false
    ) {
        if (_syncing.value && !force) return

        val (expectedSessionId, expectedRequestGen) = sessionCoordinator.beginRefresh()
        val expectedCustomerId = if (customerOnly) {
            sessionCoordinator.state.customerId ?: RemoteViewModel.DEMO_CUSTOMER_ID
        } else {
            null
        }
        if (customerOnly && sessionCoordinator.state.role != "Customer") {
            _orders.value = emptyList()
            return
        }
        if (!customerOnly && sessionCoordinator.state.role != "Merchant") {
            _orders.value = emptyList()
            return
        }

        _syncing.value = true

        try {
            val latest = api.getOrders(expectedCustomerId)
                .map { it.toDemoOrder() }

            if (!sessionCoordinator.applyOrders(expectedSessionId, expectedCustomerId, latest, expectedRequestGen)) {
                return
            }

            if (!customerOnly) {
                detectNewMerchantOrders(latest)
            }

            _orders.value = latest
            _syncError.value = ""
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            if (sessionCoordinator.shouldApplyError(expectedSessionId, expectedRequestGen)) {
                _syncError.value = errorText(e)
            }
        } finally {
            if (sessionCoordinator.shouldApplyError(expectedSessionId, expectedRequestGen)) {
                _syncing.value = false
            }
        }
    }

    private fun detectNewMerchantOrders(
        latest: List<DemoOrder>
    ) {
        val pendingIds = latest
            .filter {
                it.status.equals("PENDING", ignoreCase = true)
            }
            .map { it.id }
            .toSet()

        if (!merchantInitialized) {
            knownPendingIds = pendingIds
            merchantInitialized = true
            return
        }

        val newIds = pendingIds - knownPendingIds

        if (newIds.isNotEmpty()) {
            _newOrderCount.value += newIds.size
            _soundEvent.value += 1
        }

        knownPendingIds = pendingIds
    }

    private val _lastNotifiedEventIds = mutableMapOf<Int, Int>()

    fun getOrInitLastEventId(
        orderId: Int,
        initialEvents: List<TrackingEventDto>?
    ): Int {
        return _lastNotifiedEventIds.getOrPut(orderId) {
            initialEvents?.maxOfOrNull { it.id } ?: 0
        }
    }

    fun updateLastEventId(orderId: Int, eventId: Int) {
        val current = _lastNotifiedEventIds[orderId] ?: 0
        if (eventId > current) {
            _lastNotifiedEventIds[orderId] = eventId
        }
    }
}
