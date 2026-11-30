package com.example.d2cfooddelivery.notification

enum class NotificationRole {
    CUSTOMER,
    MERCHANT;

    companion object {
        fun parseOrNull(raw: String?): NotificationRole? = when (raw?.trim()?.uppercase()) {
            "CUSTOMER" -> CUSTOMER
            "MERCHANT" -> MERCHANT
            else -> null
        }
    }
}

enum class NotificationEventType(
    val allowedRoles: Set<NotificationRole>
) {
    ORDER_CREATED(setOf(NotificationRole.MERCHANT)),
    ORDER_ACCEPTED(setOf(NotificationRole.CUSTOMER)),
    ORDER_REJECTED(setOf(NotificationRole.CUSTOMER)),
    ORDER_READY(setOf(NotificationRole.CUSTOMER)),
    SHIPMENT_CREATED(setOf(NotificationRole.CUSTOMER)),
    DRIVER_ASSIGNED(setOf(NotificationRole.CUSTOMER)),
    DRIVER_AT_PICKUP(setOf(NotificationRole.CUSTOMER)),
    SHIPMENT_DELIVERING(setOf(NotificationRole.CUSTOMER)),
    SHIPMENT_DELIVERED(setOf(NotificationRole.CUSTOMER)),
    SHIPMENT_CANCELLED(setOf(NotificationRole.CUSTOMER, NotificationRole.MERCHANT)),
    SHIPMENT_RETURNING(setOf(NotificationRole.CUSTOMER)),
    SHIPMENT_RETURNED(setOf(NotificationRole.CUSTOMER)),
    REFUND_PENDING(setOf(NotificationRole.CUSTOMER)),
    REFUND_COMPLETED(setOf(NotificationRole.CUSTOMER)),
    REFUND_FAILED(setOf(NotificationRole.CUSTOMER));

    companion object {
        fun parseOrNull(raw: String?): NotificationEventType? =
            entries.firstOrNull { it.name == raw?.trim()?.uppercase() }
    }
}

data class NotificationPayload(
    val schemaVersion: String,
    val notificationId: String,
    val eventId: String,
    val eventType: NotificationEventType,
    val orderId: Int,
    val shipmentId: Int?,
    val recipientRole: NotificationRole,
    val intendedRecipientId: String,
    val installationId: String,
    val bindingVersion: Int,
    val channelId: String,
    val title: String,
    val body: String
) {
    companion object {
        const val SUPPORTED_SCHEMA_VERSION = "2"
        private const val MAX_ID_LEN = 128
        private const val MAX_TITLE_LEN = 120
        private const val MAX_BODY_LEN = 300

        fun parse(data: Map<String, String>): Result<NotificationPayload> {
            val schema = data["schema_version"]?.trim()
            if (schema != SUPPORTED_SCHEMA_VERSION) {
                return Result.failure(IllegalArgumentException("Unsupported schema_version"))
            }

            val notificationId = data["notification_id"]?.trim().orEmpty()
            val eventId = data["event_id"]?.trim().orEmpty()
            if (notificationId.isEmpty() || notificationId.length > MAX_ID_LEN || eventId.isEmpty() || eventId.length > MAX_ID_LEN) {
                return Result.failure(IllegalArgumentException("Invalid notification or event id"))
            }

            val eventType = NotificationEventType.parseOrNull(data["event_type"])
                ?: return Result.failure(IllegalArgumentException("Unknown event_type"))

            val orderId = data["order_id"]?.trim()?.toIntOrNull()?.takeIf { it > 0 }
                ?: return Result.failure(IllegalArgumentException("Invalid order_id"))

            val rawShipmentId = data["shipment_id"]?.trim()
            val shipmentId = if (rawShipmentId.isNullOrEmpty()) {
                null
            } else {
                rawShipmentId.toIntOrNull()?.takeIf { it > 0 }
                    ?: return Result.failure(IllegalArgumentException("Invalid shipment_id"))
            }

            val role = NotificationRole.parseOrNull(data["recipient_role"])
                ?: return Result.failure(IllegalArgumentException("Invalid recipient_role"))

            if (role !in eventType.allowedRoles) {
                return Result.failure(IllegalArgumentException("Event not permitted for role"))
            }

            val intendedRecipientId = data["intended_recipient_id"]?.trim().orEmpty()
            if (intendedRecipientId.isEmpty() || intendedRecipientId.length > 64) {
                return Result.failure(IllegalArgumentException("Invalid intended_recipient_id"))
            }

            val installationId = data["installation_id"]?.trim().orEmpty()
            if (installationId.isEmpty() || installationId.length > MAX_ID_LEN) {
                return Result.failure(IllegalArgumentException("Invalid installation_id"))
            }

            val bindingVersion = data["binding_version"]?.trim()?.toIntOrNull()?.takeIf { it >= 1 }
                ?: return Result.failure(IllegalArgumentException("Invalid binding_version"))

            val channelId = data["channel_id"]?.trim().orEmpty()
            val expectedChannel = NotificationChannels.channelForRole(role)
            if (channelId != expectedChannel) {
                return Result.failure(IllegalArgumentException("Channel does not match recipient_role"))
            }

            val title = data["title"]?.trim().orEmpty()
            val body = data["body"]?.trim().orEmpty()
            if (title.isEmpty() || title.length > MAX_TITLE_LEN || body.isEmpty() || body.length > MAX_BODY_LEN) {
                return Result.failure(IllegalArgumentException("Invalid title or body length"))
            }

            return Result.success(
                NotificationPayload(
                    schemaVersion = schema,
                    notificationId = notificationId,
                    eventId = eventId,
                    eventType = eventType,
                    orderId = orderId,
                    shipmentId = shipmentId,
                    recipientRole = role,
                    intendedRecipientId = intendedRecipientId,
                    installationId = installationId,
                    bindingVersion = bindingVersion,
                    channelId = channelId,
                    title = title,
                    body = body
                )
            )
        }
    }
}
