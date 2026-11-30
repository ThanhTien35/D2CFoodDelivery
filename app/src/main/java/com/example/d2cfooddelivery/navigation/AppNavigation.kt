package com.example.d2cfooddelivery.navigation

import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import kotlinx.coroutines.launch
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import com.example.d2cfooddelivery.data.toCartItems
import com.example.d2cfooddelivery.notification.MerchantSoundPlayer
import com.example.d2cfooddelivery.ui.auth.LoginScreen
import com.example.d2cfooddelivery.ui.customer.CartScreen
import com.example.d2cfooddelivery.ui.customer.CheckoutScreen
import com.example.d2cfooddelivery.ui.customer.CustomerHomeScreen
import com.example.d2cfooddelivery.ui.customer.DeliveryTrackingScreen
import com.example.d2cfooddelivery.ui.customer.FoodDetailScreen
import com.example.d2cfooddelivery.ui.customer.OrderDetailScreen
import com.example.d2cfooddelivery.ui.customer.OrderHistoryScreen
import com.example.d2cfooddelivery.ui.customer.OrderSuccessScreen
import com.example.d2cfooddelivery.ui.customer.RatingScreen
import com.example.d2cfooddelivery.ui.customer.ReorderScreen
import com.example.d2cfooddelivery.ui.merchant.CallShipperScreen
import com.example.d2cfooddelivery.ui.merchant.MerchantHomeScreen
import com.example.d2cfooddelivery.ui.merchant.MerchantManagementScreen
import com.example.d2cfooddelivery.ui.merchant.MockDriverScreen
import com.example.d2cfooddelivery.ui.merchant.StoreOperationsScreen
import com.example.d2cfooddelivery.viewmodel.CartViewModel
import com.example.d2cfooddelivery.viewmodel.OrderSyncViewModel
import com.example.d2cfooddelivery.viewmodel.RemoteViewModel
import kotlinx.coroutines.delay

private const val POLL_INTERVAL_MS = 5_000L

@Composable
private fun OrderPolling(
    syncViewModel: OrderSyncViewModel,
    customerOnly: Boolean
) {
    val lifecycleOwner = LocalLifecycleOwner.current

    LaunchedEffect(lifecycleOwner, customerOnly) {
        lifecycleOwner.lifecycle.repeatOnLifecycle(
            Lifecycle.State.RESUMED
        ) {
            while (true) {
                syncViewModel.syncOrders(customerOnly)
                delay(POLL_INTERVAL_MS)
            }
        }
    }
}

@Composable
private fun MerchantSoundEffect(
    event: Long
) {
    val soundPlayer = remember {
        MerchantSoundPlayer()
    }

    DisposableEffect(soundPlayer) {
        onDispose {
            soundPlayer.release()
        }
    }

    var lastPlayedEvent by remember {
        mutableLongStateOf(event)
    }

    LaunchedEffect(event) {
        if (event > lastPlayedEvent) {
            soundPlayer.playNewOrderSound()
            lastPlayedEvent = event
        }
    }
}

@Composable
fun AppNavigation(
    navController: NavHostController = rememberNavController(),
    cartViewModel: CartViewModel = viewModel(),
    remoteViewModel: RemoteViewModel = viewModel(),
    syncViewModel: OrderSyncViewModel = viewModel()
) {
    val cartItems by cartViewModel.cartItems.collectAsState()
    val foods by remoteViewModel.foods.collectAsState()
    val vouchers by remoteViewModel.vouchers.collectAsState()
    val remoteOrders by remoteViewModel.orders.collectAsState()
    val remoteLoading by remoteViewModel.loading.collectAsState()
    val remoteError by remoteViewModel.error.collectAsState()
    val merchantActionError by remoteViewModel.merchantActionError.collectAsState()
    val busy by remoteViewModel.busy.collectAsState()

    val syncedOrders by syncViewModel.orders.collectAsState()
    val syncing by syncViewModel.syncing.collectAsState()
    val syncError by syncViewModel.syncError.collectAsState()
    val newOrderCount by syncViewModel.newOrderCount.collectAsState()
    val soundEvent by syncViewModel.soundEvent.collectAsState()

    var currentRole by rememberSaveable {
        mutableStateOf("")
    }
    val context = androidx.compose.ui.platform.LocalContext.current
    val notifScope = rememberCoroutineScope()
    val notifCoordinator = remember(context) { com.example.d2cfooddelivery.notification.NotificationRuntime.coordinator(context) }
    val notifSessionStore = remember(context) { com.example.d2cfooddelivery.notification.NotificationRuntime.sessionStore(context) }
    val notifRegStatus by notifCoordinator.status.collectAsState()

    LaunchedEffect(Unit) {
        notifSessionStore.suppressInactiveAppSessionOnStartup(currentRole.isNotBlank())
    }

    NavHost(
        navController = navController,
        startDestination = Screen.Login.route
    ) {
        composable(Screen.Login.route) {
            LoginScreen(
                onLogin = { role ->
                    currentRole = role
                    val destination = when (role) {
                        "Customer" -> {
                            syncViewModel.startCustomerSession(RemoteViewModel.DEMO_CUSTOMER_ID)
                            remoteViewModel.loadFoods()
                            notifScope.launch {
                                notifCoordinator.onLoginSuccess(
                                    RemoteViewModel.DEMO_CUSTOMER_ID,
                                    com.example.d2cfooddelivery.notification.NotificationRole.CUSTOMER
                                )
                            }
                            Screen.CustomerHome.route
                        }

                        "Merchant" -> {
                            syncViewModel.startMerchantSession()
                            notifScope.launch {
                                notifCoordinator.onLoginSuccess(
                                    "merchant-demo",
                                    com.example.d2cfooddelivery.notification.NotificationRole.MERCHANT
                                )
                            }
                            Screen.MerchantHome.route
                        }

                        else -> return@LoginScreen
                    }

                    navController.navigate(destination) {
                        popUpTo(Screen.Login.route) {
                            inclusive = true
                        }
                        launchSingleTop = true
                    }
                }
            )
        }

        composable(Screen.CustomerHome.route) {
            CustomerHomeScreen(
                foods = foods,
                loading = remoteLoading,
                error = remoteError,
                cartCount = cartItems.sumOf { it.quantity },
                onRetry = {
                    remoteViewModel.loadFoods()
                },
                onFoodClick = { foodId ->
                    navController.navigate(
                        Screen.FoodDetail.createRoute(foodId)
                    )
                },
                onCartClick = {
                    navController.navigate(Screen.Cart.route)
                },
                onOrderHistoryClick = {
                    navController.navigate(
                        Screen.OrderHistory.route
                    )
                },
                onLogout = {
                    currentRole = ""
                    syncViewModel.clearSession()
                    remoteViewModel.clearSessionOrders()
                    notifCoordinator.launchLogout()
                    navController.logout()
                }
            )
        }

        composable(Screen.FoodDetail.route) { entry ->
            val foodId = entry.arguments
                ?.getString("foodId")
                ?.toIntOrNull()

            val food = foods.find { it.id == foodId }

            if (food != null) {
                FoodDetailScreen(
                    food = food,
                    onBack = {
                        navController.popBackStack()
                    },
                    onAddToCart = { item ->
                        cartViewModel.addToCart(item)
                        navController.popBackStack()
                    }
                )
            } else {
                LaunchedEffect(Unit) {
                    navController.popBackStack()
                }
            }
        }

        composable(Screen.Cart.route) {
            CartScreen(
                cartItems = cartItems,
                onBack = {
                    navController.popBackStack()
                },
                onCheckout = {
                    if (cartItems.isNotEmpty()) {
                        remoteViewModel.loadVouchers()
                        navController.navigate(
                            Screen.Checkout.route
                        )
                    }
                },
                onIncrease = {
                    cartViewModel.increaseQuantity(it)
                },
                onDecrease = {
                    cartViewModel.decreaseQuantity(it)
                },
                onRemove = {
                    cartViewModel.removeItem(it)
                }
            )
        }

        composable(Screen.Checkout.route) {
            if (cartItems.isEmpty()) {
                LaunchedEffect(Unit) {
                    navController.popBackStack()
                }
            } else {
                CheckoutScreen(
                    cartItems = cartItems,
                    vouchers = vouchers,
                    remoteViewModel = remoteViewModel,
                    onBack = {
                        navController.popBackStack()
                    },
                    onOrderSuccess = { orderDto ->
                        cartViewModel.clearCart()

                        navController.navigate(
                            Screen.OrderSuccess.createRoute(
                                orderDto.id.toString()
                            )
                        ) {
                            popUpTo(Screen.CustomerHome.route) {
                                inclusive = false
                            }
                            launchSingleTop = true
                        }
                    }
                )
            }
        }

        composable(Screen.OrderSuccess.route) { entry ->
            val orderId = entry.arguments
                ?.getString("orderId")
                ?.toIntOrNull()

            LaunchedEffect(orderId) {
                remoteViewModel.loadOrders(
                    customerOnly = true
                )
            }

            val order = remoteOrders.find {
                it.id.toIntOrNull() == orderId
            }

            OrderSuccessScreen(
                order = order,
                onBackToMenu = {
                    navController.navigate(
                        Screen.CustomerHome.route
                    ) {
                        popUpTo(Screen.CustomerHome.route) {
                            inclusive = false
                        }
                        launchSingleTop = true
                    }
                }
            )
        }

        composable(Screen.OrderHistory.route) {
            OrderPolling(
                syncViewModel = syncViewModel,
                customerOnly = true
            )

            OrderHistoryScreen(
                orders = syncedOrders,
                onBack = {
                    navController.popBackStack()
                },
                onOrderClick = { orderId ->
                    navController.navigate(
                        Screen.OrderDetail.createRoute(orderId)
                    )
                }
            )
        }

        composable(Screen.OrderDetail.route) { entry ->
            val orderId = entry.arguments
                ?.getString("orderId")

            OrderPolling(
                syncViewModel = syncViewModel,
                customerOnly = currentRole != "Merchant"
            )

            OrderDetailScreen(
                order = syncedOrders.find {
                    it.id == orderId
                },
                onBack = {
                    navController.popBackStack()
                },
                onTrackingClick = {
                    navController.navigate(
                        Screen.DeliveryTracking.createRoute(orderId ?: "")
                    )
                },
                onRatingClick = {
                    navController.navigate(
                        Screen.Rating.createRoute(orderId ?: "")
                    )
                },
                onReorderClick = {
                    navController.navigate(
                        Screen.Reorder.createRoute(orderId ?: "")
                    )
                }
            )
        }

        composable(Screen.MerchantHome.route) {
            OrderPolling(
                syncViewModel = syncViewModel,
                customerOnly = false
            )

            val useLegacyBell = com.example.d2cfooddelivery.notification.NotificationAlertPolicy
                .shouldUseLegacyMerchantBell(
                    com.example.d2cfooddelivery.notification.NotificationRuntime.isFcmRegistrationEnabled(),
                    notifRegStatus.registrationState
                )
            if (useLegacyBell) {
                MerchantSoundEffect(soundEvent)
            }

            val refundBusyOrderIds by remoteViewModel.refundBusyOrderIds.collectAsState()

            MerchantHomeScreen(
                orders = syncedOrders,
                loading = syncing,
                busy = busy,
                refundBusyOrderIds = refundBusyOrderIds,
                error = syncError.ifBlank { merchantActionError },
                newOrderCount = newOrderCount,
                onClearNewOrderAlert = {
                    syncViewModel.clearMerchantAlert()
                },
                onRefresh = {
                    syncViewModel.refreshInBackground(
                        customerOnly = false
                    )
                },
                onManageMenu = {
                    navController.navigate(
                        Screen.MerchantManagement.route
                    )
                },
                onStoreSettings = {
                    navController.navigate(
                        Screen.StoreOperations.route
                    )
                },
                onCallShipper = { orderId ->
                    navController.navigate(
                        Screen.CallShipper.createRoute(orderId)
                    )
                },
                onMockDriver = { orderId ->
                    navController.navigate(
                        Screen.MockDriver.createRoute(orderId)
                    )
                },
                onUpdateStatus = { id, action, reason ->
                    remoteViewModel.updateStatus(
                        id,
                        action,
                        reason
                    ) {
                        syncViewModel.refreshInBackground(customerOnly = false)
                    }
                },
                onReconcileRefund = { id ->
                    remoteViewModel.reconcileOrderRefund(id) {
                        syncViewModel.refreshInBackground(customerOnly = false)
                    }
                },
                onOrderClick = { orderId ->
                    navController.navigate(
                        Screen.OrderDetail.createRoute(orderId)
                    )
                },
                onLogout = {
                    currentRole = ""
                    syncViewModel.clearSession()
                    remoteViewModel.clearSessionOrders()
                    notifCoordinator.launchLogout()
                    navController.logout()
                }
            )
        }

        composable(Screen.MerchantManagement.route) {
            MerchantManagementScreen(
                onBack = {
                    navController.popBackStack()
                }
            )
        }

        composable(Screen.StoreOperations.route) {
            StoreOperationsScreen(
                onBack = {
                    navController.popBackStack()
                }
            )
        }

        composable(Screen.CallShipper.route) { entry ->
            val orderId = entry.arguments
                ?.getString("orderId")
                ?.toIntOrNull()

            if (orderId != null) {
                val order = (syncedOrders + remoteOrders).find { it.id == orderId.toString() }
                DisposableEffect(orderId) {
                    onDispose {
                        if (currentRole == "Merchant") {
                            syncViewModel.refreshOnReturnToMerchantHome()
                        }
                    }
                }
                CallShipperScreen(
                    orderId = orderId,
                    order = order,
                    remoteViewModel = remoteViewModel,
                    onBack = {
                        navController.popBackStack()
                    }
                )
            } else {
                LaunchedEffect(Unit) {
                    navController.popBackStack()
                }
            }
        }

        composable(Screen.DeliveryTracking.route) { entry ->
            val id = entry.arguments?.getString("orderId")?.toIntOrNull()
            if (id != null) {
                DeliveryTrackingScreen(orderId = id) {
                    navController.popBackStack()
                }
            } else {
                LaunchedEffect(Unit) {
                    navController.popBackStack()
                }
            }
        }

        composable(Screen.Rating.route) { entry ->
            val id = entry.arguments?.getString("orderId")?.toIntOrNull()
            if (id != null) {
                RatingScreen(orderId = id) {
                    navController.popBackStack()
                }
            } else {
                LaunchedEffect(Unit) {
                    navController.popBackStack()
                }
            }
        }

        composable(Screen.Reorder.route) { entry ->
            val id = entry.arguments?.getString("orderId")?.toIntOrNull()
            if (id != null) {
                ReorderScreen(
                    orderId = id,
                    onBack = { navController.popBackStack() },
                    onAddToCart = { preview ->
                        try {
                            val lines = preview.toCartItems(foods)
                            lines.forEach { cartViewModel.addToCart(it) }
                            navController.navigate(Screen.Cart.route) {
                                popUpTo(Screen.CustomerHome.route) { inclusive = false }
                            }
                        } catch (e: Exception) {
                            android.util.Log.e("Reorder", "Không thể thêm lại món", e)
                        }
                    }
                )
            } else {
                LaunchedEffect(Unit) {
                    navController.popBackStack()
                }
            }
        }

        composable(Screen.MockDriver.route) { entry ->
            val id = entry.arguments?.getString("orderId")?.toIntOrNull()
            if (id != null) {
                val order = (syncedOrders + remoteOrders).find { it.id == id.toString() }
                MockDriverScreen(
                    orderId = id,
                    order = order,
                    remoteViewModel = remoteViewModel
                ) {
                    navController.popBackStack()
                }
            } else {
                LaunchedEffect(Unit) {
                    navController.popBackStack()
                }
            }
        }
    }
}

private fun NavHostController.logout() {
    navigate(Screen.Login.route) {
        popUpTo(graph.id) {
            inclusive = true
        }
        launchSingleTop = true
    }
}
