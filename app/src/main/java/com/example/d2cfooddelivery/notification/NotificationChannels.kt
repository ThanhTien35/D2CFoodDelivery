package com.example.d2cfooddelivery.notification

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.os.Build

object NotificationChannels {
    const val CHANNEL_CUSTOMER_UPDATES = "d2c_order_updates"
    const val CHANNEL_MERCHANT_ORDERS = "d2c_merchant_orders"

    private const val CUSTOMER_CHANNEL_NAME = "Cập nhật đơn hàng"
    private const val CUSTOMER_CHANNEL_DESC = "Thông báo trạng thái đơn hàng và giao nhận"
    private const val MERCHANT_CHANNEL_NAME = "Đơn hàng mới"
    private const val MERCHANT_CHANNEL_DESC = "Thông báo đơn hàng mới và cập nhật vận đơn cho cửa hàng"

    fun channelForRole(role: NotificationRole): String = when (role) {
        NotificationRole.CUSTOMER -> CHANNEL_CUSTOMER_UPDATES
        NotificationRole.MERCHANT -> CHANNEL_MERCHANT_ORDERS
    }

    fun ensureChannels(context: Context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager ?: return

        if (manager.getNotificationChannel(CHANNEL_CUSTOMER_UPDATES) == null) {
            manager.createNotificationChannel(
                NotificationChannel(
                    CHANNEL_CUSTOMER_UPDATES,
                    CUSTOMER_CHANNEL_NAME,
                    NotificationManager.IMPORTANCE_HIGH
                ).apply {
                    description = CUSTOMER_CHANNEL_DESC
                    enableVibration(true)
                }
            )
        }

        if (manager.getNotificationChannel(CHANNEL_MERCHANT_ORDERS) == null) {
            manager.createNotificationChannel(
                NotificationChannel(
                    CHANNEL_MERCHANT_ORDERS,
                    MERCHANT_CHANNEL_NAME,
                    NotificationManager.IMPORTANCE_HIGH
                ).apply {
                    description = MERCHANT_CHANNEL_DESC
                    enableVibration(true)
                }
            )
        }
    }
}
