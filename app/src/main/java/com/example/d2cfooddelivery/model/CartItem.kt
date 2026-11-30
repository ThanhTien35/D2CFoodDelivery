package com.example.d2cfooddelivery.model

import java.util.UUID

data class CartItem(
    val cartItemId: String = UUID.randomUUID().toString(),
    val foodId: Int,
    val foodName: String,
    val emoji: String,
    val basePrice: Int,
    val sizeId: Int,
    val sizeName: String,
    val sizeExtraPrice: Int,
    val toppings: List<CartTopping>,
    val note: String,
    val quantity: Int
) {
    val unitPrice: Int
        get() = basePrice +
                sizeExtraPrice +
                toppings.sumOf { it.price }

    val totalPrice: Int
        get() = unitPrice * quantity

    fun hasSameConfiguration(other: CartItem): Boolean {
        return foodId == other.foodId &&
                sizeId == other.sizeId &&
                toppings.map { it.id }.sorted() ==
                other.toppings.map { it.id }.sorted() &&
                note.trim() == other.note.trim()
    }
}

data class CartTopping(
    val id: Int,
    val name: String,
    val price: Int
)
