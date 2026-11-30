package com.example.d2cfooddelivery.data

import com.example.d2cfooddelivery.network.DeviceRegisterRequest
import com.example.d2cfooddelivery.network.DeviceRegisterResponse
import com.example.d2cfooddelivery.network.DeviceUnregisterRequest
import com.example.d2cfooddelivery.network.DeviceUnregisterResponse
import com.example.d2cfooddelivery.network.NotificationApi

class NotificationRepository(private val api: NotificationApi) {
    suspend fun registerDevice(
        installationId: String,
        registrationToken: String,
        principalId: String,
        principalRole: String,
        bindingVersion: Int
    ): Result<DeviceRegisterResponse> = runCatching {
        api.registerDevice(
            DeviceRegisterRequest(
                installationId = installationId,
                registrationToken = registrationToken,
                principalId = principalId,
                principalRole = principalRole,
                platform = "ANDROID",
                bindingVersion = bindingVersion
            )
        )
    }

    suspend fun unregisterDevice(
        installationId: String,
        bindingVersion: Int?
    ): Result<DeviceUnregisterResponse> = runCatching {
        api.unregisterDevice(
            DeviceUnregisterRequest(
                installationId = installationId,
                bindingVersion = bindingVersion
            )
        )
    }
}
