package com.example.d2cfooddelivery.data

import com.example.d2cfooddelivery.model.CartItem
import com.example.d2cfooddelivery.model.CartTopping
import com.example.d2cfooddelivery.model.DeliveryCreationState
import com.example.d2cfooddelivery.model.DeliveryShipment
import com.example.d2cfooddelivery.model.DeliveryTracking
import com.example.d2cfooddelivery.model.DeliveryTrackingEvent
import com.example.d2cfooddelivery.model.DemoOrder
import com.example.d2cfooddelivery.model.DriverMetadata
import com.example.d2cfooddelivery.model.FeeReconciliationStatus
import com.example.d2cfooddelivery.model.Food
import com.example.d2cfooddelivery.model.FoodSize
import com.example.d2cfooddelivery.model.FoodTopping
import com.example.d2cfooddelivery.model.LocalShipmentStatus
import com.example.d2cfooddelivery.model.OrderDeliverySummary
import com.example.d2cfooddelivery.model.OrderPaymentSummary
import com.example.d2cfooddelivery.model.PaymentStatus
import com.example.d2cfooddelivery.model.ReconciliationResult
import com.example.d2cfooddelivery.model.RefundStatus
import com.example.d2cfooddelivery.model.ShipmentProvenance
import com.example.d2cfooddelivery.model.ShippingProvenance
import com.example.d2cfooddelivery.model.ShippingQuote
import com.example.d2cfooddelivery.model.SyncShipmentResult
import com.example.d2cfooddelivery.model.validateTrustedTrackingUrl
import com.example.d2cfooddelivery.network.FoodDto
import com.example.d2cfooddelivery.network.OrderDto
import com.example.d2cfooddelivery.network.ReconcileShipmentResponseDto
import com.example.d2cfooddelivery.network.ShipmentDto
import com.example.d2cfooddelivery.network.ShippingQuoteResponse
import com.example.d2cfooddelivery.network.SyncShipmentResponseDto
import com.example.d2cfooddelivery.network.TrackingDto
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Locale
import java.util.TimeZone

fun FoodDto.toFood(): Food {
    return Food(
        id = id,
        name = name,
        description = "Món ăn từ thực đơn nhà hàng",
        basePrice = basePrice,
        category = category,
        emoji = emoji,
        sizes = sizes.map {
            FoodSize(
                id = it.id,
                name = it.name,
                extraPrice = it.extraPrice
            )
        },
        toppings = toppings.map {
            FoodTopping(
                id = it.id,
                name = it.name,
                price = it.price
            )
        }
    )
}

private fun parseApiDate(value: String): Long {
    return try {
        val normalized = value.take(19)

        val formatter = SimpleDateFormat(
            "yyyy-MM-dd'T'HH:mm:ss",
            Locale.US
        )

        formatter.timeZone = TimeZone.getTimeZone("UTC")
        formatter.isLenient = false

        formatter.parse(normalized)?.time ?: 0L
    } catch (_: Exception) {
        0L
    }
}

private val ISO_UTC_REGEX = Regex(
    """^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?(Z|[+-]\d{2}:\d{2})$"""
)

/**
 * Parse ISO-8601 UTC/offset timestamp (with optional fractional seconds) on minSdk >= 24.
 */
fun parseIsoUtcTimestampMillis(value: String?): Long? {
    val trimmed = value?.trim()?.takeIf { it.isNotEmpty() } ?: return null
    val match = ISO_UTC_REGEX.matchEntire(trimmed) ?: return null
    val year = match.groupValues[1].toIntOrNull() ?: return null
    val month = match.groupValues[2].toIntOrNull() ?: return null
    val day = match.groupValues[3].toIntOrNull() ?: return null
    val hour = match.groupValues[4].toIntOrNull() ?: return null
    val minute = match.groupValues[5].toIntOrNull() ?: return null
    val second = match.groupValues[6].toIntOrNull() ?: return null
    val frac = match.groupValues[7]
    val tz = match.groupValues[8]

    if (month !in 1..12 || day !in 1..31 || hour !in 0..23 || minute !in 0..59 || second !in 0..59) {
        return null
    }

    val millisPart = if (frac.isEmpty()) 0 else frac.padEnd(3, '0').take(3).toIntOrNull() ?: return null
    val offsetMinutes = if (tz == "Z") {
        0
    } else {
        val sign = if (tz[0] == '+') 1 else -1
        val oh = tz.substring(1, 3).toIntOrNull() ?: return null
        val om = tz.substring(4, 6).toIntOrNull() ?: return null
        if (oh > 23 || om > 59) return null
        sign * (oh * 60 + om)
    }

    val cal = Calendar.getInstance(TimeZone.getTimeZone("UTC"))
    cal.isLenient = false
    cal.set(year, month - 1, day, hour, minute, second)
    cal.set(Calendar.MILLISECOND, millisPart)
    val baseMs = try {
        cal.timeInMillis
    } catch (_: IllegalArgumentException) {
        return null
    }
    return baseMs - offsetMinutes * 60_000L
}

fun ShippingQuoteResponse.toDomain(): ShippingQuote {
    val qid = quoteId?.trim()?.takeIf { it.isNotEmpty() }
        ?: throw IllegalArgumentException("Missing quote_id in shipping quote response")
    val prov = provider?.trim()?.takeIf { it.isNotEmpty() }
        ?: throw IllegalArgumentException("Missing provider in shipping quote response")
    val env = environment?.trim()?.takeIf { it.isNotEmpty() }
        ?: throw IllegalArgumentException("Missing environment in shipping quote response")
    val mockFlag = isMock
        ?: throw IllegalArgumentException("Missing is_mock in shipping quote response")
    val svcId = serviceId?.trim()?.takeIf { it.isNotEmpty() }
        ?: throw IllegalArgumentException("Missing service_id in shipping quote response")
    val sub = subtotal?.takeIf { it >= 0 }
        ?: throw IllegalArgumentException("Missing or invalid subtotal in shipping quote response")
    val disc = discount?.takeIf { it >= 0 }
        ?: throw IllegalArgumentException("Missing or invalid discount in shipping quote response")
    val netGoods = netGoodsValue?.takeIf { it >= 0 }
        ?: throw IllegalArgumentException("Missing or invalid net_goods_value in shipping quote response")
    val shipFee = shippingFee?.takeIf { it >= 0 }
        ?: throw IllegalArgumentException("Missing or invalid shipping_fee in shipping quote response")
    val grandTotal = total?.takeIf { it >= 0 }
        ?: throw IllegalArgumentException("Missing or invalid total in shipping quote response")
    val cod = codAmount?.takeIf { it >= 0 }
        ?: throw IllegalArgumentException("Missing or invalid cod_amount in shipping quote response")
    val providerPm = providerPaymentMethod?.trim()?.takeIf { it.isNotEmpty() }
        ?: throw IllegalArgumentException("Missing provider_payment_method in shipping quote response")
    val tFee = totalFee?.takeIf { it >= 0 }
        ?: throw IllegalArgumentException("Missing or invalid total_fee in shipping quote response")
    val feeSrc = feeSourceField?.trim()?.takeIf { it.isNotEmpty() }
        ?: throw IllegalArgumentException("Missing fee_source_field in shipping quote response")
    val qAtRaw = quotedAt?.trim()?.takeIf { it.isNotEmpty() }
        ?: throw IllegalArgumentException("Missing quoted_at in shipping quote response")
    val eAtRaw = expiresAt?.trim()?.takeIf { it.isNotEmpty() }
        ?: throw IllegalArgumentException("Missing expires_at in shipping quote response")
    val qAtMs = parseIsoUtcTimestampMillis(qAtRaw)
        ?: throw IllegalArgumentException("Invalid quoted_at timestamp in shipping quote response")
    val eAtMs = parseIsoUtcTimestampMillis(eAtRaw)
        ?: throw IllegalArgumentException("Invalid expires_at timestamp in shipping quote response")
    val addrStatus = addressVerificationStatus?.trim()?.takeIf { it.isNotEmpty() }
        ?: throw IllegalArgumentException("Missing address_verification_status in shipping quote response")

    return ShippingQuote(
        quoteId = qid,
        provider = prov,
        environment = env,
        zoneId = null,
        fee = shipFee,
        isMock = mockFlag,
        serviceId = svcId,
        subtotal = sub,
        discount = disc,
        netGoodsValue = netGoods,
        total = grandTotal,
        codAmount = cod,
        providerPaymentMethod = providerPm,
        distanceKm = distanceKm,
        durationSeconds = durationSeconds,
        totalFee = tFee,
        totalPrice = totalPrice,
        feeSourceField = feeSrc,
        quotedAt = qAtRaw,
        expiresAt = eAtRaw,
        quotedAtEpochMs = qAtMs,
        expiresAtEpochMs = eAtMs,
        addressVerificationStatus = addrStatus
    )
}

fun OrderDto.toDemoOrder(): DemoOrder {
    val provenance = when {
        shippingEnvironment?.startsWith("AHAMOVE_", ignoreCase = true) == true -> ShippingProvenance.REAL_ESTIMATE
        shippingEnvironment?.startsWith("MOCK_", ignoreCase = true) == true -> ShippingProvenance.MOCK
        shippingProvider?.equals("AhaMove", ignoreCase = true) == true -> ShippingProvenance.REAL_ESTIMATE
        shippingProvider?.equals("Mock Delivery", ignoreCase = true) == true -> ShippingProvenance.MOCK
        else -> ShippingProvenance.UNKNOWN
    }
    val resolvedIsMock = provenance != ShippingProvenance.REAL_ESTIMATE
    return DemoOrder(
        id = id.toString(),
        createdAt = parseApiDate(createdAt),
        customerName = customerName,
        phone = phone,
        address = address,
        zoneName = when (zoneId) {
            "near" -> "Khu vực gần"
            "middle" -> "Khu vực trung bình"
            "far" -> "Khu vực xa"
            else -> zoneId
        },
        paymentMethod = paymentMethod,
        items = items.map { item ->
            val selectedToppings = item.toppings.map {
                CartTopping(
                    id = it.id,
                    name = it.name,
                    price = it.price
                )
            }

            val toppingTotal = selectedToppings.sumOf {
                it.price
            }

            CartItem(
                cartItemId = item.id.toString(),
                foodId = item.foodId,
                foodName = item.foodName,
                emoji = "🍽️",
                basePrice = item.unitPrice - toppingTotal,
                sizeId = item.sizeId,
                sizeName = item.sizeName,
                sizeExtraPrice = 0,
                toppings = selectedToppings,
                note = item.note,
                quantity = item.quantity
            )
        },
        subtotal = subtotal,
        voucherCode = voucherCode,
        discount = discount,
        shippingFee = shippingFee,
        total = total,
        status = status,
        isMock = resolvedIsMock,
        shippingProvenance = provenance,
        shippingProvider = shippingProvider,
        shippingEnvironment = shippingEnvironment,
        quoteId = quoteId,
        shippingServiceId = shippingServiceId,
        rejectionReason = rejectionReason,
        updatedAt = parseApiDate(updatedAt),
        deliverySummary = toDeliverySummary(),
        paymentSummary = toPaymentSummary()
    )
}

fun OrderDto.toDeliverySummary(): OrderDeliverySummary {
    val hasData = hasShipment != null && deliveryActionBlocked != null
    val cleanProv = shipmentProvider.cleanOrNull()
    val cleanEnv = shipmentEnvironment.cleanOrNull()
    val cleanProvId = providerOrderId.cleanOrNull()
    val cleanShipStatus = shipmentStatus.cleanOrNull()
    val cleanCreation = deliveryCreationState.cleanOrNull()
    return OrderDeliverySummary(
        hasSummaryData = hasData,
        hasShipment = hasShipment,
        deliveryActionBlocked = deliveryActionBlocked,
        shipmentStatus = if (cleanShipStatus != null) parseLocalShipmentStatus(cleanShipStatus) else null,
        rawShipmentStatus = cleanShipStatus,
        shipmentProvider = cleanProv,
        shipmentEnvironment = cleanEnv,
        providerOrderId = cleanProvId,
        creationState = if (cleanCreation != null) parseDeliveryCreationState(cleanCreation) else null,
        rawCreationState = cleanCreation,
        provenance = resolveShipmentProvenance(
            provider = cleanProv,
            environment = cleanEnv,
            providerOrderId = cleanProvId
        )
    )
}

private fun String?.cleanOrNull(): String? = this?.trim()?.takeIf { it.isNotEmpty() }

fun resolveShipmentProvenance(
    provider: String?,
    environment: String?,
    providerOrderId: String? = null,
    trackingCode: String? = null,
    creationAttemptRef: String? = null
): ShipmentProvenance {
    val env = environment.cleanOrNull()?.uppercase(Locale.US)
    val prov = provider.cleanOrNull()
    val provId = providerOrderId.cleanOrNull()
    val trk = trackingCode.cleanOrNull()
    val attemptRef = creationAttemptRef.cleanOrNull()

    val hasMockPrefix = trk?.startsWith("D2C-MOCK-", ignoreCase = false) == true
    val isAhaMoveProv = prov.equals("AhaMove", ignoreCase = true)
    val isMockProv = prov.equals("Mock Delivery", ignoreCase = true)

    return when (env) {
        "AHAMOVE_STAGING" -> {
            if ((prov != null && !isAhaMoveProv) || hasMockPrefix) {
                ShipmentProvenance.UNKNOWN
            } else {
                ShipmentProvenance.AHAMOVE_STAGING
            }
        }
        "AHAMOVE_PRODUCTION" -> {
            if ((prov != null && !isAhaMoveProv) || hasMockPrefix) {
                ShipmentProvenance.UNKNOWN
            } else {
                ShipmentProvenance.AHAMOVE_PRODUCTION
            }
        }
        "MOCK_TEST", "MOCK_DEMO" -> {
            val hasRealIndicators = isAhaMoveProv || provId != null || attemptRef != null
            val hasValidMockPrefix = trk == null || hasMockPrefix
            if (hasRealIndicators || (prov != null && !isMockProv) || !hasValidMockPrefix) {
                ShipmentProvenance.UNKNOWN
            } else {
                ShipmentProvenance.LOCAL_MOCK
            }
        }
        null -> {
            val explicitMock = isMockProv && provId == null && attemptRef == null && (trk == null || hasMockPrefix)
            if (explicitMock) ShipmentProvenance.LOCAL_MOCK else ShipmentProvenance.UNKNOWN
        }
        else -> ShipmentProvenance.UNKNOWN
    }
}

fun parseLocalShipmentStatus(raw: String?): LocalShipmentStatus {
    return when (raw.cleanOrNull()?.uppercase(Locale.US)) {
        "READY" -> LocalShipmentStatus.READY
        "SHIPMENT_CREATED" -> LocalShipmentStatus.SHIPMENT_CREATED
        "SEARCHING_DRIVER" -> LocalShipmentStatus.SEARCHING_DRIVER
        "DRIVER_ASSIGNED" -> LocalShipmentStatus.DRIVER_ASSIGNED
        "AT_PICKUP" -> LocalShipmentStatus.AT_PICKUP
        "DELIVERING" -> LocalShipmentStatus.DELIVERING
        "RETURNING" -> LocalShipmentStatus.RETURNING
        "RETURNED" -> LocalShipmentStatus.RETURNED
        "DELIVERED" -> LocalShipmentStatus.DELIVERED
        "COMPLETED_UNVERIFIED" -> LocalShipmentStatus.COMPLETED_UNVERIFIED
        "CANCELLED" -> LocalShipmentStatus.CANCELLED
        "PROVIDER_UNKNOWN" -> LocalShipmentStatus.PROVIDER_UNKNOWN
        else -> LocalShipmentStatus.UNKNOWN
    }
}

fun parseDeliveryCreationState(raw: String?): DeliveryCreationState {
    return when (raw.cleanOrNull()?.uppercase(Locale.US)) {
        "PREPARING" -> DeliveryCreationState.PREPARING
        "CREATING" -> DeliveryCreationState.CREATING
        "CREATED" -> DeliveryCreationState.CREATED
        "CREATED_METADATA_INCOMPLETE" -> DeliveryCreationState.CREATED_METADATA_INCOMPLETE
        "PRECHECK_FAILED" -> DeliveryCreationState.PRECHECK_FAILED
        "REJECTED" -> DeliveryCreationState.REJECTED
        "UNKNOWN_OUTCOME" -> DeliveryCreationState.UNKNOWN_OUTCOME
        "RECONCILIATION_CONFLICT" -> DeliveryCreationState.RECONCILIATION_CONFLICT
        else -> DeliveryCreationState.UNKNOWN
    }
}

fun parseFeeReconciliationStatus(raw: String?): FeeReconciliationStatus {
    return when (raw.cleanOrNull()?.uppercase(Locale.US)) {
        "MATCHED" -> FeeReconciliationStatus.MATCHED
        "MISMATCH" -> FeeReconciliationStatus.MISMATCH
        else -> FeeReconciliationStatus.UNKNOWN
    }
}

fun ShipmentDto.toDomain(): DeliveryShipment {
    val prov = provider.cleanOrNull()
    val env = providerEnvironment.cleanOrNull()
    return DeliveryShipment(
        id = id,
        orderId = orderId,
        provenance = resolveShipmentProvenance(
            provider = prov,
            environment = env,
            providerOrderId = providerOrderId,
            trackingCode = trackingCode,
            creationAttemptRef = creationAttemptRef
        ),
        provider = prov,
        providerEnvironment = env,
        trackingCode = trackingCode,
        creationAttemptRef = creationAttemptRef.cleanOrNull(),
        providerOrderId = providerOrderId.cleanOrNull(),
        localStatus = parseLocalShipmentStatus(status),
        rawLocalStatus = status,
        rawProviderStatus = providerStatus.cleanOrNull(),
        trustedTrackingUrl = validateTrustedTrackingUrl(providerTrackingUrl),
        driver = DriverMetadata(
            name = driverName.cleanOrNull(),
            phone = driverPhone.cleanOrNull(),
            plate = driverPlate.cleanOrNull(),
            supplierId = providerSupplierId.cleanOrNull()
        ),
        pickupName = pickupName,
        pickupPhone = pickupPhone,
        pickupAddress = pickupAddress,
        recipientName = recipientName,
        recipientPhone = recipientPhone,
        recipientAddress = recipientAddress,
        deliveryNote = deliveryNote,
        codAmount = codAmount,
        providerFeeSnapshot = providerFeeSnapshot?.takeIf { it >= 0 },
        latestProviderFeeSnapshot = latestProviderFeeSnapshot?.takeIf { it >= 0 },
        feeReconciliationStatus = parseFeeReconciliationStatus(feeReconciliationStatus),
        lastProviderUpdateAt = lastProviderUpdateAt.cleanOrNull(),
        lastSyncedAt = lastSyncedAt.cleanOrNull(),
        syncVersion = syncVersion,
        createdAt = createdAt,
        updatedAt = updatedAt.cleanOrNull()
    )
}

fun SyncShipmentResponseDto.toDomain(): SyncShipmentResult {
    return SyncShipmentResult(
        orderId = orderId,
        shipmentId = shipmentId,
        providerOrderId = providerOrderId,
        previousStatus = parseLocalShipmentStatus(previousStatus),
        currentStatus = parseLocalShipmentStatus(currentStatus),
        rawProviderStatus = rawProviderStatus.cleanOrNull(),
        rawSubStatus = rawSubStatus.cleanOrNull(),
        changed = changed,
        eventCreated = eventCreated,
        lastSyncedAt = lastSyncedAt,
        syncVersion = syncVersion,
        driver = DriverMetadata(
            name = driverName.cleanOrNull(),
            phone = driverPhone.cleanOrNull(),
            plate = driverPlate.cleanOrNull(),
            supplierId = providerSupplierId.cleanOrNull()
        ),
        feeReconciliationStatus = parseFeeReconciliationStatus(feeReconciliationStatus),
        discrepancyCode = discrepancyCode.cleanOrNull(),
        shipment = shipment.toDomain()
    )
}

fun TrackingDto.toDomain(): DeliveryTracking {
    val prov = provider.cleanOrNull()
    val provId = providerOrderId.cleanOrNull()
    // TrackingDto omits provider_environment; infer LOCAL_MOCK only for explicit Mock Delivery without provider_order_id and with D2C-MOCK- prefix.
    val provenance = when {
        prov.equals("Mock Delivery", ignoreCase = true) &&
            provId == null &&
            trackingCode.startsWith("D2C-MOCK-") -> ShipmentProvenance.LOCAL_MOCK
        else -> ShipmentProvenance.UNKNOWN
    }
    return DeliveryTracking(
        orderId = orderId,
        trackingCode = trackingCode,
        localStatus = parseLocalShipmentStatus(status),
        rawLocalStatus = status,
        provenance = provenance,
        provider = prov,
        providerOrderId = provId,
        rawProviderStatus = providerStatus.cleanOrNull(),
        trustedTrackingUrl = validateTrustedTrackingUrl(providerTrackingUrl),
        driver = DriverMetadata(
            name = driverName.cleanOrNull(),
            phone = driverPhone.cleanOrNull(),
            plate = driverPlate.cleanOrNull(),
            supplierId = null
        ),
        events = events.map { ev ->
            DeliveryTrackingEvent(
                id = ev.id,
                shipmentId = ev.shipmentId,
                status = parseLocalShipmentStatus(ev.status),
                rawStatus = ev.status,
                message = ev.message,
                createdAt = ev.createdAt
            )
        }
    )
}

fun ReconcileShipmentResponseDto.toDomain(): ReconciliationResult {
    return ReconciliationResult(
        orderId = orderId,
        creationState = parseDeliveryCreationState(creationState),
        rawCreationState = creationState,
        trackingReference = trackingReference,
        providerOrderId = providerOrderId.cleanOrNull(),
        rawProviderStatus = providerStatus.cleanOrNull(),
        reconciled = reconciled,
        message = message,
        shipment = shipment?.toDomain()
    )
}

fun OrderDto.toPaymentSummary(): OrderPaymentSummary {
    val cleanPaymentStatus = paymentStatus.cleanOrNull()
    val cleanRefundStatus = refundStatus.cleanOrNull()
    val hasFields = cleanPaymentStatus != null ||
        paidAmount != null ||
        cleanRefundStatus != null ||
        refundAmount != null ||
        refundedAmount != null ||
        refundActionAllowed != null
    val resolvedPaymentStatus = when {
        cleanPaymentStatus != null -> PaymentStatus.fromWire(cleanPaymentStatus)
        paymentMethod.equals("COD", ignoreCase = true) -> PaymentStatus.UNPAID
        else -> PaymentStatus.UNKNOWN
    }
    val resolvedRefundStatus = RefundStatus.fromWire(cleanRefundStatus)
    val isSimulated = paymentIsSimulated ?: paymentMethod.equals("MOCK_PREPAID", ignoreCase = true)
    return OrderPaymentSummary(
        paymentMethod = paymentMethod,
        paymentStatus = resolvedPaymentStatus,
        rawPaymentStatus = cleanPaymentStatus,
        paidAmount = paidAmount,
        refundStatus = resolvedRefundStatus,
        rawRefundStatus = cleanRefundStatus,
        refundAmount = refundAmount,
        refundedAmount = refundedAmount,
        paymentIsSimulated = isSimulated,
        refundErrorCode = refundErrorCode.cleanOrNull(),
        refundCompletedAt = refundCompletedAt.cleanOrNull(),
        refundActionAllowed = refundActionAllowed == true,
        hasPaymentContractFields = hasFields
    )
}
