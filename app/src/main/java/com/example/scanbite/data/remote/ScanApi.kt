package com.example.scanbite.data.remote

import com.example.scanbite.BuildConfig
import java.io.IOException
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.ResponseBody
import retrofit2.Response
import retrofit2.Retrofit
import retrofit2.http.Body
import retrofit2.http.POST

interface ScanApi {
    @POST("api/v1/scan")
    suspend fun scan(@Body body: MultipartBody): Response<ResponseBody>
}

/** JPEG or PNG request body with its file name. The caller retains the original photo URI. */
data class ScanPhoto(val fileName: String, val body: RequestBody)

class ScanClient internal constructor(private val api: ScanApi) {
    suspend fun scan(
        photo: ScanPhoto,
        allergens: List<String>,
        barcodePhoto: ScanPhoto? = null,
        barcode: String? = null,
    ): ScanResult {
        return try {
            val request = buildScanRequest(photo, allergens, barcodePhoto, barcode)
            if (request.contentLength() > MAX_SCAN_REQUEST_BYTES) return ScanResult.RequestTooLarge

            val response = api.scan(request)
            val body = if (response.isSuccessful) response.body() else response.errorBody()
            decodeScanResponse(response.code(), body?.use { it.string() })
        } catch (error: IOException) {
            currentCoroutineContext().ensureActive()
            ScanResult.NetworkError(error)
        }
    }

    companion object {
        private val defaultHttpClient by lazy {
            OkHttpClient.Builder()
                .readTimeout(120, TimeUnit.SECONDS)
                .build()
        }

        fun create(
            baseUrl: String = BuildConfig.SCAN_API_BASE_URL,
            httpClient: OkHttpClient = defaultHttpClient,
        ): ScanClient {
            require(baseUrl.isNotBlank()) { "A ScanBite API base URL is required" }
            val api = Retrofit.Builder()
                .baseUrl(baseUrl.trimEnd('/') + "/")
                .client(httpClient)
                .build()
                .create(ScanApi::class.java)
            return ScanClient(api)
        }
    }
}

private const val MAX_SCAN_REQUEST_BYTES = 41_943_040L
private val json = Json { ignoreUnknownKeys = true }
private val textType = "text/plain; charset=utf-8".toMediaType()

private fun buildScanRequest(
    photo: ScanPhoto,
    allergens: List<String>,
    barcodePhoto: ScanPhoto?,
    barcode: String?,
): MultipartBody {
    val request = MultipartBody.Builder()
        .setType(MultipartBody.FORM)
        .addFormDataPart("photo", photo.fileName, photo.body)
    if (barcodePhoto != null) {
        request.addFormDataPart("barcode_photo", barcodePhoto.fileName, barcodePhoto.body)
    }
    if (!barcode.isNullOrBlank()) {
        request.addFormDataPart("barcode", null, barcode.toRequestBody(textType))
    }
    return request
        .addFormDataPart("allergens", null, json.encodeToString(allergens).toRequestBody(textType))
        .build()
}

private fun decodeScanResponse(httpCode: Int, payload: String?): ScanResult {
    if (payload == null) return ScanResult.UnexpectedResponse(httpCode)

    return try {
        when (httpCode) {
            200 -> {
                val scan = json.decodeFromString<ScanResponse>(payload)
                when (scan.status) {
                    ScanStatus.OK -> ScanResult.Success(scan)
                    ScanStatus.UNREADABLE_PHOTO -> ScanResult.UnreadablePhoto(scan)
                }
            }
            400, 415, 422 -> decodeError(httpCode, payload, ScanErrorStatus.INVALID_REQUEST)
            500, 503 -> decodeError(httpCode, payload, ScanErrorStatus.TECHNICAL_ERROR)
            else -> ScanResult.UnexpectedResponse(httpCode)
        }
    } catch (_: SerializationException) {
        ScanResult.UnexpectedResponse(httpCode)
    }
}

private fun decodeError(httpCode: Int, payload: String, status: ScanErrorStatus): ScanResult {
    val response = json.decodeFromString<ScanErrorResponse>(payload)
    return if (response.status == status) {
        ScanResult.ApiError(httpCode, response)
    } else {
        ScanResult.UnexpectedResponse(httpCode)
    }
}
