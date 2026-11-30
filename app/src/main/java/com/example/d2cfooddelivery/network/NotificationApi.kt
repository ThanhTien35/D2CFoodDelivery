package com.example.d2cfooddelivery.network

import retrofit2.http.Body
import retrofit2.http.POST

interface NotificationApi {
    @POST("notifications/devices/register")
    suspend fun registerDevice(@Body request: DeviceRegisterRequest): DeviceRegisterResponse

    @POST("notifications/devices/unregister")
    suspend fun unregisterDevice(@Body request: DeviceUnregisterRequest): DeviceUnregisterResponse
}
