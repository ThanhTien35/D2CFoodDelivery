package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.network.DeviceRegisterRequest
import com.example.d2cfooddelivery.network.DeviceRegisterResponse
import com.example.d2cfooddelivery.network.DeviceUnregisterRequest
import com.example.d2cfooddelivery.network.parseApiError
import com.google.gson.Gson
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import retrofit2.HttpException
import retrofit2.Response

class NotificationApiContractTest {
    private val gson = Gson()

    @Test
    fun `A01 A02 A05 register and unregister JSON contracts match backend and redact token`() {
        val token = "fcm_secret_synthetic_token_xyz123"
        val regReq = DeviceRegisterRequest(
            installationId = "inst-uuid-1",
            registrationToken = token,
            principalId = "customer-demo",
            principalRole = "CUSTOMER",
            bindingVersion = 2
        )
        val regJson = gson.toJson(regReq)
        assertTrue(regJson.contains("\"installation_id\":\"inst-uuid-1\""))
        assertTrue(regJson.contains("\"registration_token\":\"$token\""))
        assertTrue(regJson.contains("\"principal_id\":\"customer-demo\""))
        assertTrue(regJson.contains("\"principal_role\":\"CUSTOMER\""))
        assertTrue(regJson.contains("\"platform\":\"ANDROID\""))
        assertTrue(regJson.contains("\"binding_version\":2"))
        assertFalse(regReq.toString().contains(token))

        val unregReq = DeviceUnregisterRequest(installationId = "inst-uuid-1", bindingVersion = 2)
        val unregJson = gson.toJson(unregReq)
        assertTrue(unregJson.contains("\"installation_id\":\"inst-uuid-1\""))
        assertTrue(unregJson.contains("\"binding_version\":2"))
    }

    @Test
    fun `A03 A04 response deserialization and structured backend errors`() {
        val rawResp = """
            {
              "registration_id": 7,
              "installation_id": "inst-uuid-1",
              "principal_role": "MERCHANT",
              "binding_version": 3,
              "active": true,
              "updated_at": "2026-11-26T10:00:00"
            }
        """.trimIndent()
        val parsed = gson.fromJson(rawResp, DeviceRegisterResponse::class.java)
        assertEquals(7, parsed.registrationId)
        assertEquals("MERCHANT", parsed.principalRole)
        assertEquals(3, parsed.bindingVersion)
        assertTrue(parsed.active)

        val errBody = """{"detail":{"code":"DEMO_REGISTRATION_DISABLED"}}"""
            .toResponseBody("application/json".toMediaType())
        val httpEx = HttpException(Response.error<Any>(403, errBody))
        val parsedErr = parseApiError(httpEx)
        assertEquals("DEMO_REGISTRATION_DISABLED", parsedErr.code)
        assertTrue(parsedErr.message.contains("chưa được bật"))
    }
}
