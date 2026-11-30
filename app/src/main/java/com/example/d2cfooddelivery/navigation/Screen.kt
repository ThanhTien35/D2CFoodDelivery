package com.example.d2cfooddelivery.navigation

sealed class Screen(val route: String) {

    data object Login : Screen("login")

    data object CustomerHome : Screen("customer_home")

    data object MerchantHome : Screen("merchant_home")

    data object MerchantManagement : Screen("merchant_management")

    data object StoreOperations : Screen("store_operations")

    data object CallShipper : Screen("call_shipper/{orderId}") {
        fun createRoute(orderId: String): String {
            return "call_shipper/$orderId"
        }
    }

    data object DeliveryTracking : Screen("delivery_tracking/{orderId}") {
        fun createRoute(id: String) = "delivery_tracking/$id"
    }

    data object Rating : Screen("rating/{orderId}") {
        fun createRoute(id: String) = "rating/$id"
    }

    data object Reorder : Screen("reorder/{orderId}") {
        fun createRoute(id: String) = "reorder/$id"
    }

    data object MockDriver : Screen("mock_driver/{orderId}") {
        fun createRoute(id: String) = "mock_driver/$id"
    }

    data object Cart : Screen("cart")

    data object Checkout : Screen("checkout")

    data object OrderHistory : Screen("order_history")

    data object OrderDetail :
        Screen("order_detail/{orderId}") {

        fun createRoute(orderId: String): String {
            return "order_detail/$orderId"
        }
    }

    data object OrderSuccess :
        Screen("order_success/{orderId}") {

        fun createRoute(orderId: String): String {
            return "order_success/$orderId"
        }
    }

    data object FoodDetail :
        Screen("food_detail/{foodId}") {

        fun createRoute(foodId: Int): String {
            return "food_detail/$foodId"
        }
    }
}
