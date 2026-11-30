package com.example.d2cfooddelivery.model

data class OrderDeliverySummary(
    val hasSummaryData: Boolean,
    val hasShipment: Boolean?,
    val deliveryActionBlocked: Boolean?,
    val shipmentStatus: LocalShipmentStatus?,
    val rawShipmentStatus: String?,
    val shipmentProvider: String?,
    val shipmentEnvironment: String?,
    val providerOrderId: String?,
    val creationState: DeliveryCreationState?,
    val rawCreationState: String?,
    val provenance: ShipmentProvenance
) {
    val isEffectiveDispatchBlocked: Boolean
        get() {
            if (!hasSummaryData) return true
            if (deliveryActionBlocked == true || hasShipment == true) return true
            return when (creationState) {
                DeliveryCreationState.PREPARING,
                DeliveryCreationState.CREATING,
                DeliveryCreationState.UNKNOWN_OUTCOME,
                DeliveryCreationState.RECONCILIATION_CONFLICT,
                DeliveryCreationState.CREATED,
                DeliveryCreationState.CREATED_METADATA_INCOMPLETE -> true
                else -> false
            }
        }

    val canViewExistingShipment: Boolean
        get() = hasShipment == true

    val needsReconciliation: Boolean
        get() = hasShipment != true && (
            creationState == DeliveryCreationState.UNKNOWN_OUTCOME ||
                creationState == DeliveryCreationState.RECONCILIATION_CONFLICT
            )

    val isCreationInProgress: Boolean
        get() = hasShipment != true && (
            creationState == DeliveryCreationState.PREPARING ||
                creationState == DeliveryCreationState.CREATING
            )
}
