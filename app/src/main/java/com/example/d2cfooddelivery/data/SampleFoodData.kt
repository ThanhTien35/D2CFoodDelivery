
package com.example.d2cfooddelivery.data

import com.example.d2cfooddelivery.model.Food
import com.example.d2cfooddelivery.model.FoodSize
import com.example.d2cfooddelivery.model.FoodTopping

object SampleFoodData {

    val categories = listOf(
        "Tất cả",
        "Món chính",
        "Món thêm",
        "Thức uống"
    )

    private val standardSizes = listOf(
        FoodSize(1, "Phần thường", 0),
        FoodSize(2, "Phần lớn", 10000)
    )

    private val drinkSizes = listOf(
        FoodSize(3, "Size M", 0),
        FoodSize(4, "Size L", 5000)
    )

    private val noodleToppings = listOf(
        FoodTopping(1, "Thêm chả", 10000),
        FoodTopping(2, "Thêm thịt", 15000),
        FoodTopping(3, "Thêm rau", 5000)
    )

    val foods = listOf(
        Food(
            id = 1,
            name = "Bún bò Huế",
            description = "Bún bò đậm đà, thịt bò và chả.",
            basePrice = 45000,
            category = "Món chính",
            emoji = "🍜",
            sizes = standardSizes,
            toppings = noodleToppings
        ),
        Food(
            id = 2,
            name = "Phở bò",
            description = "Phở truyền thống với nước dùng thơm ngon.",
            basePrice = 50000,
            category = "Món chính",
            emoji = "🍲",
            sizes = standardSizes,
            toppings = noodleToppings
        ),
        Food(
            id = 3,
            name = "Cơm tấm sườn",
            description = "Cơm tấm, sườn nướng và nước mắm.",
            basePrice = 45000,
            category = "Món chính",
            emoji = "🍚",
            sizes = standardSizes,
            toppings = listOf(
                FoodTopping(4, "Thêm trứng", 8000),
                FoodTopping(5, "Thêm sườn", 20000)
            )
        ),
        Food(
            id = 4,
            name = "Chả giò",
            description = "Chả giò chiên giòn, ăn kèm rau.",
            basePrice = 25000,
            category = "Món thêm",
            emoji = "🥟",
            sizes = listOf(
                FoodSize(5, "3 cuốn", 0),
                FoodSize(6, "5 cuốn", 15000)
            ),
            toppings = emptyList()
        ),
        Food(
            id = 5,
            name = "Trà đào",
            description = "Trà đào mát lạnh, thơm dịu.",
            basePrice = 25000,
            category = "Thức uống",
            emoji = "🍑",
            sizes = drinkSizes,
            toppings = listOf(
                FoodTopping(6, "Thêm đào", 5000)
            )
        ),
        Food(
            id = 6,
            name = "Cà phê sữa",
            description = "Cà phê Việt Nam kết hợp sữa đặc.",
            basePrice = 20000,
            category = "Thức uống",
            emoji = "☕",
            sizes = drinkSizes,
            toppings = emptyList()
        )
    )

    fun getFoodById(id: Int): Food? {
        return foods.find { it.id == id }
    }
}
