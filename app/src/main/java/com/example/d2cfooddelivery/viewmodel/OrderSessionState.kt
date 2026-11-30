package com.example.d2cfooddelivery.viewmodel

import com.example.d2cfooddelivery.model.DemoOrder

data class OrderSessionState(
    val sessionId: Long = 0L,
    val requestGeneration: Long = 0L,
    val role: String = "",
    val customerId: String? = null,
    val orders: List<DemoOrder> = emptyList()
)

class OrderSessionCoordinator {
    private var nextSessionId = 1L
    private var nextRequestGen = 1L
    var state: OrderSessionState = OrderSessionState()
        private set

    fun startSession(role: String, customerId: String?): Long {
        val sid = nextSessionId++
        state = OrderSessionState(
            sessionId = sid,
            requestGeneration = 0L,
            role = role,
            customerId = customerId,
            orders = emptyList()
        )
        return sid
    }

    fun clearSession() {
        val sid = nextSessionId++
        state = OrderSessionState(
            sessionId = sid,
            requestGeneration = 0L,
            role = "",
            customerId = null,
            orders = emptyList()
        )
    }

    fun beginRefresh(): Pair<Long, Long> {
        val gen = nextRequestGen++
        state = state.copy(requestGeneration = gen)
        return state.sessionId to gen
    }

    fun applyOrders(
        expectedSessionId: Long,
        expectedCustomerId: String?,
        latest: List<DemoOrder>,
        expectedRequestGen: Long = state.requestGeneration
    ): Boolean {
        if (state.sessionId != expectedSessionId ||
            state.requestGeneration != expectedRequestGen ||
            state.customerId != expectedCustomerId
        ) {
            return false
        }
        state = state.copy(orders = latest)
        return true
    }

    fun shouldApplyError(
        expectedSessionId: Long,
        expectedRequestGen: Long = state.requestGeneration
    ): Boolean =
        state.sessionId == expectedSessionId && state.requestGeneration == expectedRequestGen

    fun findOrderInActiveScope(orderId: String): DemoOrder? {
        if (state.role.isBlank()) return null
        return state.orders.find { it.id == orderId }
    }
}
