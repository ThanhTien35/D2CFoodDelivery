package com.example.d2cfooddelivery.viewmodel

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import com.example.d2cfooddelivery.data.DemoOrderRepository
import com.example.d2cfooddelivery.model.DemoOrder
import com.example.d2cfooddelivery.model.OrderStatus
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow

class OrderViewModel(application: Application) :
    AndroidViewModel(application) {

    private val repository = DemoOrderRepository(application)

    private val _orders = MutableStateFlow(
        repository.getOrders()
    )

    val orders = _orders.asStateFlow()

    fun refreshOrders() {
        _orders.value = repository.getOrders()
    }

    fun getOrderById(orderId: String): DemoOrder? {
        return _orders.value.find { it.id == orderId }
    }

    fun countVoucherUsage(code: String): Int {
        return repository.countVoucherUsage(code)
    }

    fun placeOrder(order: DemoOrder): Boolean {
        val saved = repository.saveOrder(order)

        if (saved) {
            refreshOrders()
        }

        return saved
    }

    fun acceptOrder(orderId: String): Boolean {
        return changeStatus(
            orderId,
            OrderStatus.CONFIRMED
        )
    }

    fun startPreparing(orderId: String): Boolean {
        return changeStatus(
            orderId,
            OrderStatus.PREPARING
        )
    }

    fun markReady(orderId: String): Boolean {
        return changeStatus(
            orderId,
            OrderStatus.READY
        )
    }

    fun rejectOrder(
        orderId: String,
        reason: String
    ): Boolean {
        val order = getOrderById(orderId) ?: return false

        val newStatus =
            if (order.paymentMethod == "MOCK_PREPAID") {
                OrderStatus.REFUND_PENDING
            } else {
                OrderStatus.REJECTED
            }

        return changeStatus(
            orderId,
            newStatus,
            reason
        )
    }

    private fun changeStatus(
        orderId: String,
        status: OrderStatus,
        reason: String? = null
    ): Boolean {
        val success = repository.updateStatus(
            orderId = orderId,
            newStatus = status,
            reason = reason
        )

        if (success) {
            refreshOrders()
        }

        return success
    }
}
