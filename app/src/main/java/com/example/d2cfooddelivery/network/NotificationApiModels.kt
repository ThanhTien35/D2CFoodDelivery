package com.example.d2cfooddelivery.network

import com.google.gson.annotations.SerializedName

data class DeviceRegisterRequest(
    @SerializedName("installation_id") val installationId: String,
    @SerializedName("registration_token") val registrationToken: String,
    @SerializedName("principal_id") val principalId: String,
    @SerializedName("principal_role") val principalRole: String,
    @SerializedName("platform") val platform: String = "ANDROID",
    @SerializedName("binding_version") val bindingVersion: Int
) {
    override fun toString(): String =
        "DeviceRegisterRequest(installationId=$installationId, principalId=$principalId, principalRole=$principalRole, platform=$platform, bindingVersion=$bindingVersion, registrationToken=***)"
}

data class DeviceRegisterResponse(
    @SerializedName("registration_id") val registrationId: Int,
    @SerializedName("installation_id") val installationId: String,
    @SerializedName("principal_role") val principalRole: String,
    @SerializedName("binding_version") val bindingVersion: Int,
    @SerializedName("active") val active: Boolean,
    @SerializedName("updated_at") val updatedAt: String
)

data class DeviceUnregisterRequest(
    @SerializedName("installation_id") val installationId: String,
    @SerializedName("principal_id") val principalId: String? = null,
    @SerializedName("principal_role") val principalRole: String? = null,
    @SerializedName("binding_version") val bindingVersion: Int? = null
)

data class DeviceUnregisterResponse(
    @SerializedName("installation_id") val installationId: String,
    @SerializedName("deactivated_count") val deactivatedCount: Int,
    @SerializedName("active") val active: Boolean,
    @SerializedName("updated_at") val updatedAt: String
)
