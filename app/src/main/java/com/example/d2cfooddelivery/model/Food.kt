package com.example.d2cfooddelivery.model

data class Food(
    val id: Int,
    val name: String,
    val description: String,
    val basePrice: Int,
    val category: String,
    val emoji: String,
    val sizes: List<FoodSize>,
    val toppings: List<FoodTopping>
)

data class FoodSize(
    val id: Int,
    val name: String,
    val extraPrice: Int
)

data class FoodTopping(
    val id: Int,
    val name: String,
    val price: Int
)
