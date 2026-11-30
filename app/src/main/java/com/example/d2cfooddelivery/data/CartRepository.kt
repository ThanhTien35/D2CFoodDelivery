package com.example.d2cfooddelivery.data

import android.content.Context
import com.example.d2cfooddelivery.model.CartItem
import com.example.d2cfooddelivery.model.CartTopping
import org.json.JSONArray
import org.json.JSONObject

class CartRepository(context: Context) {

    private val prefs = context.getSharedPreferences(
        "d2c_cart",
        Context.MODE_PRIVATE
    )

    fun loadCart(): List<CartItem> {
        val json = prefs.getString("items", "[]") ?: "[]"

        return try {
            val array = JSONArray(json)
            val result = mutableListOf<CartItem>()

            for (i in 0 until array.length()) {
                val obj = array.getJSONObject(i)
                val toppingArray = obj.getJSONArray("toppings")
                val toppings = mutableListOf<CartTopping>()

                for (j in 0 until toppingArray.length()) {
                    val topping = toppingArray.getJSONObject(j)

                    toppings.add(
                        CartTopping(
                            id = topping.getInt("id"),
                            name = topping.getString("name"),
                            price = topping.getInt("price")
                        )
                    )
                }

                result.add(
                    CartItem(
                        cartItemId = obj.getString("cartItemId"),
                        foodId = obj.getInt("foodId"),
                        foodName = obj.getString("foodName"),
                        emoji = obj.getString("emoji"),
                        basePrice = obj.getInt("basePrice"),
                        sizeId = obj.getInt("sizeId"),
                        sizeName = obj.getString("sizeName"),
                        sizeExtraPrice = obj.getInt("sizeExtraPrice"),
                        toppings = toppings,
                        note = obj.getString("note"),
                        quantity = obj.getInt("quantity")
                    )
                )
            }

            result
        } catch (e: Exception) {
            emptyList()
        }
    }

    fun saveCart(items: List<CartItem>) {
        val array = JSONArray()

        items.forEach { item ->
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

            array.put(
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

        prefs.edit()
            .putString("items", array.toString())
            .apply()
    }
}
