package com.example.d2cfooddelivery.viewmodel

import com.example.d2cfooddelivery.model.DeliveryCreationState
import com.example.d2cfooddelivery.model.DeliveryError
import com.example.d2cfooddelivery.model.DeliveryErrorCategory
import com.example.d2cfooddelivery.model.DeliveryShipment
import com.example.d2cfooddelivery.model.DeliveryTracking
import com.example.d2cfooddelivery.model.DemoOrder
import com.example.d2cfooddelivery.model.LocalShipmentStatus
import com.example.d2cfooddelivery.model.ReconciliationResult
import com.example.d2cfooddelivery.model.ShipmentProvenance
import com.example.d2cfooddelivery.model.ShippingProvenance
import com.example.d2cfooddelivery.model.SyncShipmentResult

enum class DeliveryPhase {
    IDLE,
    LOADING_EXISTING,
    READY_FOR_DISPATCH,
    NOT_ELIGIBLE,
    SUBMITTING,
    EXISTING_SHIPMENT,
    SEARCHING_DRIVER,
    DRIVER_ASSIGNED,
    CANCELLED,
    UNKNOWN_PROVIDER_STATUS,
    FEE_MISMATCH_PRE_CREATE,
    CREATION_IN_PROGRESS,
    UNKNOWN_OUTCOME,
    RECONCILING,
    SYNCING,
    RECONCILIATION_CONFLICT,
    INSUFFICIENT_EVIDENCE,
    PROVIDER_OR_CONFIG_ERROR,
    PRE_DISPATCH_ERROR
}

enum class ActiveDeliveryOp {
    NONE,
    LOADING,
    CALLING_SHIPPER,
    RECONCILING,
    SYNCING
}

data class DeliveryUiState(
    val orderId: Int = -1,
    val order: DemoOrder? = null,
    val phase: DeliveryPhase = DeliveryPhase.IDLE,
    val shipment: DeliveryShipment? = null,
    val reconciliation: ReconciliationResult? = null,
    val error: DeliveryError? = null,
    val syncMessage: String? = null,
    val hasUncertainOutcome: Boolean = false,
    val activeOperation: ActiveDeliveryOp = ActiveDeliveryOp.NONE,
    val operationToken: Long = 0L
) {
    val isBusy: Boolean
        get() = activeOperation != ActiveDeliveryOp.NONE

    companion object {
        fun empty(): DeliveryUiState = DeliveryUiState()
    }
}

fun isMockDriverAllowed(
    order: DemoOrder?,
    shipment: DeliveryShipment?,
    tracking: DeliveryTracking?
): Boolean {
    if (order != null) {
        if (order.shippingProvider.equals("AhaMove", ignoreCase = true)) return false
        if (order.shippingEnvironment?.startsWith("AHAMOVE_", ignoreCase = true) == true) return false
        if (order.shippingProvenance == ShippingProvenance.REAL_ESTIMATE) return false
    }
    if (shipment != null) {
        if (shipment.provenance != ShipmentProvenance.LOCAL_MOCK) return false
        if (shipment.providerOrderId != null || shipment.creationAttemptRef != null) return false
    }
    if (tracking != null) {
        if (tracking.provenance != ShipmentProvenance.LOCAL_MOCK) return false
        if (tracking.providerOrderId != null) return false
    }
    return shipment?.provenance == ShipmentProvenance.LOCAL_MOCK ||
        tracking?.provenance == ShipmentProvenance.LOCAL_MOCK
}

class DeliveryUiCoordinator {
    private var nextToken = 1L
    var state: DeliveryUiState = DeliveryUiState.empty()
        private set

    fun selectOrder(orderId: Int, order: DemoOrder?) {
        val summary = order?.deliverySummary
        val durableUncertain = summary != null && (
            summary.needsReconciliation || summary.isCreationInProgress
            )
        if (state.orderId != orderId) {
            val initialPhase = when {
                summary?.creationState == DeliveryCreationState.RECONCILIATION_CONFLICT -> DeliveryPhase.RECONCILIATION_CONFLICT
                summary?.creationState == DeliveryCreationState.UNKNOWN_OUTCOME -> DeliveryPhase.UNKNOWN_OUTCOME
                summary?.isCreationInProgress == true -> DeliveryPhase.CREATION_IN_PROGRESS
                else -> DeliveryPhase.IDLE
            }
            state = DeliveryUiState(
                orderId = orderId,
                order = order,
                phase = initialPhase,
                hasUncertainOutcome = durableUncertain,
                operationToken = nextToken++
            )
        } else {
            val updatedUncertain = state.hasUncertainOutcome || durableUncertain
            if (order != null && (order != state.order || updatedUncertain != state.hasUncertainOutcome)) {
                state = state.copy(order = order, hasUncertainOutcome = updatedUncertain)
            }
        }
    }

    fun beginLoadShipment(orderId: Int, order: DemoOrder? = null): Long? {
        selectOrder(orderId, order)
        if (state.activeOperation == ActiveDeliveryOp.CALLING_SHIPPER ||
            state.activeOperation == ActiveDeliveryOp.RECONCILING ||
            state.activeOperation == ActiveDeliveryOp.SYNCING
        ) {
            return null
        }
        val token = nextToken++
        state = state.copy(
            phase = DeliveryPhase.LOADING_EXISTING,
            activeOperation = ActiveDeliveryOp.LOADING,
            operationToken = token,
            syncMessage = null,
            error = if (state.hasUncertainOutcome) state.error else null
        )
        return token
    }

    fun onLoadShipmentSuccess(orderId: Int, token: Long, shipment: DeliveryShipment) {
        if (!isCurrent(orderId, token)) return
        state = state.copy(
            phase = phaseForShipment(shipment),
            shipment = shipment,
            error = null,
            hasUncertainOutcome = false,
            activeOperation = ActiveDeliveryOp.NONE
        )
    }

    fun onLoadShipmentError(orderId: Int, token: Long, error: DeliveryError) {
        if (!isCurrent(orderId, token)) return
        if (error.httpStatus == 404) {
            val summary = state.order?.deliverySummary
            if (state.hasUncertainOutcome || summary?.needsReconciliation == true || summary?.isCreationInProgress == true) {
                val phase = when {
                    summary?.creationState == DeliveryCreationState.RECONCILIATION_CONFLICT -> DeliveryPhase.RECONCILIATION_CONFLICT
                    summary?.isCreationInProgress == true -> DeliveryPhase.CREATION_IN_PROGRESS
                    else -> DeliveryPhase.UNKNOWN_OUTCOME
                }
                state = state.copy(
                    phase = phase,
                    hasUncertainOutcome = true,
                    activeOperation = ActiveDeliveryOp.NONE
                )
                return
            }
            if (summary != null && summary.isEffectiveDispatchBlocked) {
                state = state.copy(
                    phase = DeliveryPhase.NOT_ELIGIBLE,
                    shipment = null,
                    error = null,
                    activeOperation = ActiveDeliveryOp.NONE
                )
                return
            }
            val eligible = state.order?.status.equals("READY", ignoreCase = true)
            state = state.copy(
                phase = if (eligible || state.order == null) DeliveryPhase.READY_FOR_DISPATCH else DeliveryPhase.NOT_ELIGIBLE,
                shipment = null,
                error = null,
                activeOperation = ActiveDeliveryOp.NONE
            )
            return
        }
        state = state.copy(
            phase = DeliveryPhase.PROVIDER_OR_CONFIG_ERROR,
            error = error,
            activeOperation = ActiveDeliveryOp.NONE
        )
    }

    fun beginCallShipper(orderId: Int): Long? {
        if (state.orderId != orderId) return null
        if (state.activeOperation != ActiveDeliveryOp.NONE) return null
        if (state.shipment != null) return null
        if (state.hasUncertainOutcome) return null
        val ord = state.order
        if (ord != null && !ord.status.equals("READY", ignoreCase = true)) return null
        val summary = ord?.deliverySummary
        if (summary != null && summary.isEffectiveDispatchBlocked) return null

        val token = nextToken++
        state = state.copy(
            phase = DeliveryPhase.SUBMITTING,
            activeOperation = ActiveDeliveryOp.CALLING_SHIPPER,
            operationToken = token,
            error = null
        )
        return token
    }

    fun onCallShipperSuccess(orderId: Int, token: Long, shipment: DeliveryShipment) {
        if (!isCurrent(orderId, token)) return
        state = state.copy(
            phase = phaseForShipment(shipment),
            shipment = shipment,
            error = null,
            hasUncertainOutcome = false,
            activeOperation = ActiveDeliveryOp.NONE
        )
    }

    fun onCallShipperCancelled(orderId: Int, token: Long) {
        if (!isCurrent(orderId, token)) return
        state = state.copy(
            phase = DeliveryPhase.UNKNOWN_OUTCOME,
            hasUncertainOutcome = true,
            activeOperation = ActiveDeliveryOp.NONE,
            error = DeliveryError(
                httpStatus = null,
                code = "REQUEST_CANCELLED",
                message = "Yêu cầu gọi tài xế đã bị gián đoạn; chưa xác định kết quả tạo vận đơn. Vui lòng kiểm tra hoặc đối soát trước khi thử lại.",
                category = DeliveryErrorCategory.UNKNOWN_CREATION_OUTCOME
            )
        )
    }

    fun onCallShipperError(orderId: Int, token: Long, error: DeliveryError) {
        if (!isCurrent(orderId, token)) return
        val (phase, uncertain) = when (error.category) {
            DeliveryErrorCategory.FEE_MISMATCH -> DeliveryPhase.FEE_MISMATCH_PRE_CREATE to false
            DeliveryErrorCategory.CREATION_IN_PROGRESS -> DeliveryPhase.CREATION_IN_PROGRESS to true
            DeliveryErrorCategory.UNKNOWN_CREATION_OUTCOME -> DeliveryPhase.UNKNOWN_OUTCOME to true
            DeliveryErrorCategory.RECONCILIATION_CONFLICT -> DeliveryPhase.RECONCILIATION_CONFLICT to true
            DeliveryErrorCategory.GENERIC_CONFLICT -> DeliveryPhase.UNKNOWN_OUTCOME to true
            DeliveryErrorCategory.CONFIGURATION_OR_TRANSPORT -> {
                val isTransportUncertain = error.code == "NETWORK_ERROR" || error.code == "PROVIDER_TIMEOUT"
                if (isTransportUncertain) {
                    DeliveryPhase.UNKNOWN_OUTCOME to true
                } else {
                    DeliveryPhase.PROVIDER_OR_CONFIG_ERROR to false
                }
            }
            DeliveryErrorCategory.PRE_DISPATCH_FAILURE,
            DeliveryErrorCategory.MOCK_ISOLATION_BLOCKED,
            DeliveryErrorCategory.EXISTING_SHIPMENT,
            DeliveryErrorCategory.OTHER -> DeliveryPhase.PRE_DISPATCH_ERROR to false
        }
        state = state.copy(
            phase = phase,
            error = error,
            hasUncertainOutcome = uncertain || state.hasUncertainOutcome,
            activeOperation = ActiveDeliveryOp.NONE
        )
    }

    fun beginReconcile(orderId: Int): Long? {
        if (state.orderId != orderId) return null
        if (state.activeOperation != ActiveDeliveryOp.NONE) return null

        val token = nextToken++
        state = state.copy(
            phase = DeliveryPhase.RECONCILING,
            activeOperation = ActiveDeliveryOp.RECONCILING,
            operationToken = token,
            error = null
        )
        return token
    }

    fun onReconcileSuccess(orderId: Int, token: Long, result: ReconciliationResult) {
        if (!isCurrent(orderId, token)) return
        val ship = result.shipment
        if (ship != null && result.reconciled) {
            state = state.copy(
                phase = phaseForShipment(ship),
                shipment = ship,
                reconciliation = result,
                error = null,
                hasUncertainOutcome = false,
                activeOperation = ActiveDeliveryOp.NONE
            )
            return
        }

        val phase = when (result.creationState) {
            DeliveryCreationState.RECONCILIATION_CONFLICT -> DeliveryPhase.RECONCILIATION_CONFLICT
            DeliveryCreationState.UNKNOWN_OUTCOME -> {
                if (result.message.contains("INSUFFICIENT", ignoreCase = true)) {
                    DeliveryPhase.INSUFFICIENT_EVIDENCE
                } else {
                    DeliveryPhase.UNKNOWN_OUTCOME
                }
            }
            else -> DeliveryPhase.UNKNOWN_OUTCOME
        }
        state = state.copy(
            phase = phase,
            reconciliation = result,
            hasUncertainOutcome = true,
            activeOperation = ActiveDeliveryOp.NONE
        )
    }

    fun onReconcileError(orderId: Int, token: Long, error: DeliveryError) {
        if (!isCurrent(orderId, token)) return
        val phase = when (error.category) {
            DeliveryErrorCategory.RECONCILIATION_CONFLICT -> DeliveryPhase.RECONCILIATION_CONFLICT
            DeliveryErrorCategory.CONFIGURATION_OR_TRANSPORT -> DeliveryPhase.PROVIDER_OR_CONFIG_ERROR
            else -> DeliveryPhase.UNKNOWN_OUTCOME
        }
        state = state.copy(
            phase = phase,
            error = error,
            hasUncertainOutcome = true,
            activeOperation = ActiveDeliveryOp.NONE
        )
    }

    fun beginSyncShipment(orderId: Int): Long? {
        if (state.orderId != orderId) return null
        if (state.activeOperation != ActiveDeliveryOp.NONE) return null
        val ship = state.shipment ?: return null
        if (ship.provenance != ShipmentProvenance.AHAMOVE_STAGING || ship.providerOrderId.isNullOrBlank()) {
            return null
        }

        val token = nextToken++
        state = state.copy(
            phase = DeliveryPhase.SYNCING,
            activeOperation = ActiveDeliveryOp.SYNCING,
            operationToken = token,
            error = null,
            syncMessage = null
        )
        return token
    }

    fun onSyncShipmentSuccess(orderId: Int, token: Long, result: SyncShipmentResult) {
        if (!isCurrent(orderId, token)) return
        val msg = if (result.changed) {
            "Đã cập nhật trạng thái mới từ AhaMove."
        } else {
            "Đã đồng bộ, trạng thái không thay đổi."
        }
        state = state.copy(
            phase = phaseForShipment(result.shipment),
            shipment = result.shipment,
            error = null,
            syncMessage = msg,
            hasUncertainOutcome = false,
            activeOperation = ActiveDeliveryOp.NONE
        )
    }

    fun onSyncShipmentError(orderId: Int, token: Long, error: DeliveryError) {
        if (!isCurrent(orderId, token)) return
        val existingShip = state.shipment
        state = state.copy(
            phase = if (existingShip != null) phaseForShipment(existingShip) else DeliveryPhase.PROVIDER_OR_CONFIG_ERROR,
            error = error,
            syncMessage = null,
            activeOperation = ActiveDeliveryOp.NONE
        )
    }

    private fun isCurrent(orderId: Int, token: Long): Boolean {
        return state.orderId == orderId && state.operationToken == token
    }

    private fun phaseForShipment(shipment: DeliveryShipment): DeliveryPhase {
        return when (shipment.localStatus) {
            LocalShipmentStatus.SEARCHING_DRIVER -> DeliveryPhase.SEARCHING_DRIVER
            LocalShipmentStatus.DRIVER_ASSIGNED,
            LocalShipmentStatus.AT_PICKUP,
            LocalShipmentStatus.DELIVERING,
            LocalShipmentStatus.RETURNING,
            LocalShipmentStatus.RETURNED,
            LocalShipmentStatus.DELIVERED,
            LocalShipmentStatus.COMPLETED_UNVERIFIED -> DeliveryPhase.DRIVER_ASSIGNED
            LocalShipmentStatus.CANCELLED -> DeliveryPhase.CANCELLED
            LocalShipmentStatus.PROVIDER_UNKNOWN,
            LocalShipmentStatus.UNKNOWN -> DeliveryPhase.UNKNOWN_PROVIDER_STATUS
            LocalShipmentStatus.READY,
            LocalShipmentStatus.SHIPMENT_CREATED -> DeliveryPhase.EXISTING_SHIPMENT
        }
    }
}
