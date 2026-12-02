package com.example.scanbite.ui.scan

import android.net.Uri
import android.util.Log
import androidx.test.platform.app.InstrumentationRegistry
import com.example.scanbite.barcode.BarcodeScanner
import com.example.scanbite.data.remote.ScanApi
import com.example.scanbite.data.remote.ScanClient
import com.example.scanbite.data.remote.ScanPhoto
import java.io.File
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.asRequestBody
import okhttp3.ResponseBody
import okhttp3.ResponseBody.Companion.toResponseBody
import okio.Buffer
import org.junit.Assert.*
import org.junit.Test
import retrofit2.Response

/** Real bundled ML Kit and photo preparation. The API response is a recorded catalog miss. */
class BarcodeFlowTest {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val context = instrumentation.targetContext
    private val code = "0123456789012"

    private fun asset(name: String): File = File.createTempFile("barcode-test-", ".photo", context.cacheDir).also { file ->
        instrumentation.context.assets.open("barcodes/$name").use { input ->
            file.outputStream().use { input.copyTo(it) }
        }
    }

    @Test fun readsEanWithLeadingZeroAndExifRotation() = runBlocking {
        for (name in listOf("ean13-0123456789012.png", "ean13-exif6.jpg")) {
            val file = asset(name)
            try {
                val photo = ScanPhotoFiles(context).prepare(PhotoSource.Camera(file))
                assertEquals(code, withTimeout(30_000) { BarcodeScanner().read(photo) })
            } finally { file.delete() }
        }
    }

    @Test fun labelAndRealPackageWithoutVisibleBarcodeReturnNoCode() = runBlocking {
        for (name in listOf("ingredients.png", "package-no-barcode.png")) {
            val file = asset(name)
            try {
                val photo = ScanPhotoFiles(context).prepare(PhotoSource.Camera(file))
                assertNull(withTimeout(30_000) { BarcodeScanner().read(photo) })
            } finally { file.delete() }
        }
    }

    @Test fun cameraAndGallerySendSameCodeFromAllThreePhotoArrangements() = runBlocking {
        for (gallery in listOf(false, true)) {
            for (scenario in 0..2) {
                val files = mutableListOf<File>()
                val inputs = mutableListOf<Pair<LocalScanPhoto, String?>>()
                var request: MultipartBody? = null
                val client = ScanClient(object : ScanApi {
                    override suspend fun scan(body: MultipartBody): Response<ResponseBody> {
                        request = body
                        return Response.success(RESPONSE.toResponseBody("application/json".toMediaType()))
                    }
                })
                val scanner = BarcodeScanner()
                val photoFiles = ScanPhotoFiles(context)
                val model = withContext(Dispatchers.Main) {
                    ScanViewModel(photoFiles::prepare, { photo ->
                        val read = scanner.read(photo)
                        inputs += photo to read
                        read
                    }, { emptyList() }, { submission ->
                        fun upload(photo: LocalScanPhoto) = ScanPhoto("photo.png", photo.file.asRequestBody(photo.mimeType.toMediaType()))
                        client.scan(upload(requireNotNull(submission.photos.primary)), submission.allergens,
                            submission.photos.barcode?.let(::upload), submission.barcode)
                    }, { null })
                }
                suspend fun select(slot: PhotoSlot, name: String) {
                    val file = asset(name).also { files += it }
                    withContext(Dispatchers.Main) {
                        if (gallery) model.selectPhoto(slot, Uri.fromFile(file)) else model.acceptCapture(slot, file)
                    }
                    withTimeout(10_000) { while (model.state.value.isBusy) delay(20) }
                }
                try {
                    if (scenario == 2) withContext(Dispatchers.Main) { model.setMode(ScanMode.BARCODE) }
                    if (scenario == 1) select(PhotoSlot.PRIMARY, "ingredients.png")
                    select(if (scenario == 0) PhotoSlot.PRIMARY else PhotoSlot.BARCODE, "ean13-0123456789012.png")
                    withContext(Dispatchers.Main) { model.submit() }
                    withTimeout(40_000) { while (model.state.value.isBusy) delay(20) }
                    assertTrue(model.state.value.stage is ScanStage.Retake)
                    val parts = requireNotNull(request).parts.associateBy {
                        requireNotNull(it.headers?.get("Content-Disposition")).substringAfter("name=\"").substringBefore('"')
                    }
                    val sentCode = Buffer().also { parts.getValue("barcode").body.writeTo(it) }.readUtf8()
                    assertEquals(code, sentCode)
                    assertEquals(code, inputs.last().second)
                    assertEquals(if (scenario == 1) 2 else 1, inputs.size)
                    assertEquals(scenario == 1, "barcode_photo" in parts)
                    assertEquals(code, model.state.value.scannedBarcode)
                    Log.i("ScanBiteBarcodeQA", "gallery=$gallery scenario=$scenario inputs=${inputs.map { it.second }} multipart.barcode=$sentCode catalog=not_found (stub)")
                } finally {
                    withContext(Dispatchers.Main) { model.reset() }
                    files.forEach { it.delete() }
                }
            }
        }
    }

    private companion object {
        const val RESPONSE = """{"status":"unreadable_photo","catalog_status":"not_found","product":null,"composition":null,"allergen_warnings":[],"additives":[],"ingredient_profiles":[],"summary":null,"message":"Товар пока не найден в каталоге","next_action":"retake_ingredients_photo"}"""
    }
}
