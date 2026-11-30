package com.example.d2cfooddelivery.data

import com.example.d2cfooddelivery.model.CartItem
import com.example.d2cfooddelivery.model.CartTopping
import com.example.d2cfooddelivery.model.Food
import com.example.d2cfooddelivery.network.ReorderDto

fun ReorderDto.toCartItems(foods: List<Food>): List<CartItem> = items.map { line ->
    val food = foods.firstOrNull { it.id == line.foodId }
        ?: error("Món ${line.foodName} không còn trong thực đơn")
    val size = food.sizes.firstOrNull { it.id == line.sizeId }
        ?: error("Size ${line.sizeName} không còn bán")
    val toppings = line.toppingIds.map { id ->
        val topping = food.toppings.firstOrNull { it.id == id }
            ?: error("Topping #$id không còn bán")
        CartTopping(id = topping.id, name = topping.name, price = topping.price)
    }
    CartItem(
        cartItemId = java.util.UUID.randomUUID().toString(),
        foodId = food.id,
        foodName = food.name,
        emoji = food.emoji,
        basePrice = food.basePrice,
        sizeId = size.id,
        sizeName = size.name,
        sizeExtraPrice = size.extraPrice,
        toppings = toppings,
        note = line.note,
        quantity = line.quantity
    )
}
