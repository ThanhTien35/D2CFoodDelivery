package com.example.d2cfooddelivery.data

import android.content.Context
import com.example.d2cfooddelivery.model.CartItem
import com.example.d2cfooddelivery.model.CartTopping
import com.example.d2cfooddelivery.model.DemoOrder
import com.example.d2cfooddelivery.model.OrderStatus
import com.example.d2cfooddelivery.model.OrderStatusRules
import org.json.JSONArray
import org.json.JSONObject

class DemoOrderRepository(context: Context) {

    private val prefs = context.getSharedPreferences(
        "d2c_demo_orders",
        Context.MODE_PRIVATE
    )

    @Synchronized
    fun getOrders(): List<DemoOrder> {
        return try {
            val array = JSONArray(
                prefs.getString("orders", "[]") ?: "[]"
            )

            (0 until array.length()).map { index ->
                decodeOrder(array.getJSONObject(index))
            }
        } catch (e: Exception) {
            emptyList()
        }
    }

    fun getOrderById(id: String): DemoOrder? {
        return getOrders().find { it.id == id }
    }

    fun countVoucherUsage(code: String): Int {
        return getOrders().count {
            it.voucherCode.equals(code, ignoreCase = true)
        }
    }

    @Synchronized
    fun saveOrder(order: DemoOrder): Boolean {
        val current = getOrders()

        if (current.any { it.id == order.id }) {
            return false
        }

        return saveAll(current + order)
    }

    @Synchronized
    fun updateStatus(
        orderId: String,
        newStatus: OrderStatus,
        reason: String? = null
    ): Boolean {
        val current = getOrders()
        val oldOrder = current.find { it.id == orderId }
            ?: return false

        if (!OrderStatusRules.canTransition(
                oldOrder.orderStatus,
                newStatus
            )
        ) {
            return false
        }

        if (
            newStatus == OrderStatus.REJECTED ||
            newStatus == OrderStatus.REFUND_PENDING
        ) {
            if (reason.isNullOrBlank()) return false
        }

        val updated = current.map { order ->
            if (order.id == orderId) {
                order.copy(
                    status = newStatus.name,
                    rejectionReason = reason?.trim(),
                    updatedAt = System.currentTimeMillis()
                )
            } else {
                order
            }
        }

        return saveAll(updated)
    }

    private fun saveAll(orders: List<DemoOrder>): Boolean {
        return try {
            val array = JSONArray()

            orders.forEach { order ->
                array.put(encodeOrder(order))
            }

            prefs.edit()
                .putString("orders", array.toString())
                .commit()
        } catch (e: Exception) {
            false
        }
    }

    private fun encodeOrder(order: DemoOrder): JSONObject {
        val itemsArray = JSONArray()

        order.items.forEach { item ->
            val toppingsArray = JSONArray()

            item.toppings.forEach { topping ->
                toppingsArray.put(
                    JSONObject().apply {
                        put("id", topping.id)
                        put("name", topping.name)
                        put("price", topping.price)
                    }
                )
            }

            itemsArray.put(
                JSONObject().apply {
                    put("cartItemId", item.cartItemId)
                    put("foodId", item.foodId)
                    put("foodName", item.foodName)
                    put("emoji", item.emoji)
                    put("basePrice", item.basePrice)
                    put("sizeId", item.sizeId)
                    put("sizeName", item.sizeName)
                    put("sizeExtraPrice", item.sizeExtraPrice)
                    put("toppings", toppingsArray)
                    put("note", item.note)
                    put("quantity", item.quantity)
                }
            )
        }

        return JSONObject().apply {
            put("id", order.id)
            put("createdAt", order.createdAt)
            put("customerName", order.customerName)
            put("phone", order.phone)
            put("address", order.address)
            put("zoneName", order.zoneName)
            put("paymentMethod", order.paymentMethod)
            put("items", itemsArray)
            put("subtotal", order.subtotal)
            put("voucherCode", order.voucherCode ?: JSONObject.NULL)
            put("discount", order.discount)
            put("shippingFee", order.shippingFee)
            put("total", order.total)
            put("status", order.status)
            put("isMock", order.isMock)
            put(
                "rejectionReason",
                order.rejectionReason ?: JSONObject.NULL
            )
            put("updatedAt", order.updatedAt)
        }
    }

    private fun decodeOrder(obj: JSONObject): DemoOrder {
        val itemsArray = obj.getJSONArray("items")

        val items = (0 until itemsArray.length()).map { i ->
            val item = itemsArray.getJSONObject(i)
            val toppingsArray = item.getJSONArray("toppings")

            val toppings = (0 until toppingsArray.length()).map { j ->
                val topping = toppingsArray.getJSONObject(j)

                CartTopping(
                    id = topping.getInt("id"),
                    name = topping.getString("name"),
                    price = topping.getInt("price")
                )
            }

            CartItem(
                cartItemId = item.getString("cartItemId"),
                foodId = item.getInt("foodId"),
                foodName = item.getString("foodName"),
                emoji = item.getString("emoji"),
                basePrice = item.getInt("basePrice"),
                sizeId = item.getInt("sizeId"),
                sizeName = item.getString("sizeName"),
                sizeExtraPrice = item.getInt("sizeExtraPrice"),
                toppings = toppings,
                note = item.getString("note"),
                quantity = item.getInt("quantity")
            )
        }

        return DemoOrder(
            id = obj.getString("id"),
            createdAt = obj.getLong("createdAt"),
            customerName = obj.getString("customerName"),
            phone = obj.getString("phone"),
            address = obj.getString("address"),
            zoneName = obj.getString("zoneName"),
            paymentMethod = obj.getString("paymentMethod"),
            items = items,
            subtotal = obj.getInt("subtotal"),
            voucherCode = obj.optString("voucherCode")
                .takeIf {
                    it.isNotBlank() && it != "null"
                },
            discount = obj.getInt("discount"),
            shippingFee = obj.getInt("shippingFee"),
            total = obj.getInt("total"),
            status = obj.optString(
                "status",
                OrderStatus.PENDING.name
            ),
            isMock = obj.optBoolean("isMock", true),
            rejectionReason = obj.optString("rejectionReason")
                .takeIf {
                    it.isNotBlank() && it != "null"
                },
            updatedAt = obj.optLong(
                "updatedAt",
                obj.getLong("createdAt")
            )
        )
    }
}
