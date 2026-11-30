package com.example.d2cfooddelivery.viewmodel

/**
 * Pure state/guard coordinator for per-order refund and reconciliation actions.
 * Prevents duplicate concurrent submissions, ignores stale responses across session resets,
 * and never triggers blind automatic retries on network timeouts.
 */
class RefundOperationCoordinator {
    private var sessionEpoch: Long = 0L
    private val _inFlightOrderIds = linkedSetOf<Int>()

    val inFlightOrderIds: Set<Int>
        get() = _inFlightOrderIds.toSet()

    fun isOrderInFlight(orderId: Int): Boolean = orderId in _inFlightOrderIds

    fun tryBegin(orderId: Int): Long? {
        if (orderId <= 0 || orderId in _inFlightOrderIds) return null
        _inFlightOrderIds.add(orderId)
        return sessionEpoch
    }

    fun finish(orderId: Int, token: Long): Boolean {
        if (token != sessionEpoch) return false
        _inFlightOrderIds.remove(orderId)
        return true
    }

    fun resetSession() {
        sessionEpoch += 1L
        _inFlightOrderIds.clear()
    }
}
