package com.example.scanbite.data.remote

import java.io.File
import java.io.IOException
import java.io.RandomAccessFile
import kotlinx.coroutines.runBlocking
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.asRequestBody
import okhttp3.ResponseBody
import okio.Buffer
import okio.ForwardingSink
import okio.blackholeSink
import okio.buffer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import retrofit2.Response

class ScanRequestSizeTest {
    @get:Rule val files = TemporaryFolder()

    @Test
    fun rejectsQaPhotoSizesBeforeCallingApiAndSendsSmallerReplacement() = runBlocking {
        val api = RecordingApi()
        val client = ScanClient(api)
        val primary = photoFile("label.jpg", 20_971_520)
        val barcode = photoFile("barcode.jpg", 20_971_519)

        assertSame(ScanResult.RequestTooLarge, client.scan(primary.upload(), emptyList(), barcode.upload()))
        assertTrue(api.requestLengths.isEmpty())

        val replacement = photoFile("smaller-barcode.jpg", 20_970_495)
        client.scan(primary.upload(), emptyList(), replacement.upload())
        assertTrue(api.requestLengths.single() < 41_943_040L)
    }

    @Test
    fun includesBarcodeAndUtf8AllergensAndAllowsExactLimit() = runBlocking {
        val api = RecordingApi()
        val client = ScanClient(api)
        val primary = photoFile("label.jpg", 20_971_520)
        val barcode = photoFile("barcode.jpg", 20_000_000)
        val allergens = listOf("арахис", "молоко")
        val barcodeValue = "0123456789012"
        val limit = 41_943_040L

        client.scan(primary.upload(), allergens, barcode.upload(), barcodeValue)
        // Calibrate the second file using the complete body with both text fields.
        val atLimit = photoFile("at-limit.jpg", limit - api.requestLengths.single() + barcode.length())
        client.scan(primary.upload(), allergens, atLimit.upload(), barcodeValue)
        assertEquals(limit, api.requestLengths.last())
        assertEquals(2, api.requestLengths.size)

        val overLimit = photoFile("over-limit.jpg", atLimit.length() + 1)
        assertSame(ScanResult.RequestTooLarge, client.scan(primary.upload(), allergens, overLimit.upload(), barcodeValue))
        assertEquals(2, api.requestLengths.size)
    }

    private fun photoFile(name: String, size: Long): File = files.newFile(name).apply {
        RandomAccessFile(this, "rw").use { it.setLength(size) }
    }

    private fun File.upload() = ScanPhoto("photo.jpg", asRequestBody("image/jpeg".toMediaType()))

    private class RecordingApi : ScanApi {
        val requestLengths = mutableListOf<Long>()

        override suspend fun scan(body: MultipartBody): Response<ResponseBody> {
            var serializedLength = 0L
            val counter = object : ForwardingSink(blackholeSink()) {
                override fun write(source: Buffer, byteCount: Long) {
                    serializedLength += byteCount
                    super.write(source, byteCount)
                }
            }
            counter.buffer().use { body.writeTo(it) }
            assertEquals(body.contentLength(), serializedLength)
            requestLengths += serializedLength
            throw IOException("Stop after recording the outgoing request")
        }
    }
}
