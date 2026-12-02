package com.example.scanbite.data.remote

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import java.io.IOException
import java.util.concurrent.TimeUnit
import kotlin.coroutines.resume
import kotlinx.coroutines.suspendCancellableCoroutine
import okhttp3.Call
import okhttp3.Callback
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.ResponseBody

internal object CatalogPhotoLoader {
    private const val MAX_IMAGE_BYTES = 20L * 1024 * 1024
    private const val MAX_IMAGE_SIDE = 1280

    private val client by lazy {
        OkHttpClient.Builder().callTimeout(12, TimeUnit.SECONDS).build()
    }

    suspend fun load(url: String): Bitmap? {
        val imageUrl = url.toHttpUrlOrNull() ?: return null
        val call = client.newCall(Request.Builder().url(imageUrl).build())
        return suspendCancellableCoroutine { continuation ->
            continuation.invokeOnCancellation { call.cancel() }
            call.enqueue(object : Callback {
                override fun onFailure(call: Call, e: IOException) {
                    continuation.resume(null)
                }

                override fun onResponse(call: Call, response: Response) {
                    val bitmap = try {
                        response.use {
                            if (it.isSuccessful && continuation.isActive) it.body?.let(::decode) else null
                        }
                    } catch (_: IOException) {
                        null
                    }
                    continuation.resume(bitmap)
                }
            })
        }
    }

    private fun decode(body: ResponseBody): Bitmap? {
        val source = body.source()
        if (body.contentLength() > MAX_IMAGE_BYTES || source.request(MAX_IMAGE_BYTES + 1)) return null
        val bytes = source.readByteArray()
        val options = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, options)
        if (options.outWidth <= 0 || options.outHeight <= 0) return null

        var sample = 1
        while (maxOf(options.outWidth, options.outHeight) / sample > MAX_IMAGE_SIDE) sample *= 2
        options.inSampleSize = sample
        options.inJustDecodeBounds = false
        return BitmapFactory.decodeByteArray(bytes, 0, bytes.size, options)
    }
}
