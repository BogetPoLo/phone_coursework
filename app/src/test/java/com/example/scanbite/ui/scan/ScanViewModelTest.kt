package com.example.scanbite.ui.scan

import com.example.scanbite.data.remote.CatalogStatus
import com.example.scanbite.data.remote.ScanAction
import com.example.scanbite.data.remote.ScanError
import com.example.scanbite.data.remote.ScanErrorResponse
import com.example.scanbite.data.remote.ScanErrorStatus
import com.example.scanbite.data.remote.ScanProduct
import com.example.scanbite.data.remote.ScanResponse
import com.example.scanbite.data.remote.ScanResult
import com.example.scanbite.data.remote.ScanStatus
import java.io.File
import java.io.IOException
import java.io.RandomAccessFile
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import kotlinx.serialization.json.Json
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.runner.RunWith
import org.junit.runners.JUnit4

@OptIn(ExperimentalCoroutinesApi::class)
@RunWith(JUnit4::class)
class ScanViewModelTest {
    @get:Rule val files = TemporaryFolder()
    private val dispatcher = StandardTestDispatcher()
    private lateinit var primary: File
    private lateinit var barcodePhoto: File
    private val response = ScanResponse(
        status = ScanStatus.UNREADABLE_PHOTO,
        catalogStatus = CatalogStatus.NOT_CHECKED,
        product = null,
        composition = null,
        allergenWarnings = emptyList(),
        additives = emptyList(),
        ingredientProfiles = emptyList(),
        summary = null,
        message = "Сфотографируйте этикетку ещё раз",
        nextAction = ScanAction.RETAKE_INGREDIENTS_PHOTO,
    )

    @Before fun setUp() {
        Dispatchers.setMain(dispatcher)
        primary = files.newFile("label.jpg")
        barcodePhoto = files.newFile("barcode.png")
    }

    @After fun tearDown() {
        Dispatchers.resetMain()
    }

    @Test
    fun acceptsBarcodePhotoAndIgnoresRepeatedSubmitWhileInFlight() = runTest {
        val sent = mutableListOf<ScanSubmission>()
        val finish = CompletableDeferred<ScanResult>()
        val model = model { request ->
            sent.add(request)
            finish.await()
        }

        model.acceptCapture(PhotoSlot.BARCODE, barcodePhoto)
        advanceUntilIdle()
        assertTrue(model.state.value.canSubmit)
        assertTrue(sent.isEmpty())

        model.acceptCapture(PhotoSlot.PRIMARY, primary)
        advanceUntilIdle()
        model.submit()
        model.submit()
        assertSame(ScanStage.Loading, model.state.value.stage)
        runCurrent()
        assertEquals(1, sent.size)
        assertEquals(primary, sent.single().photos.primary?.file)
        assertEquals(barcodePhoto, sent.single().photos.barcode?.file)
        assertNull(sent.single().barcode)

        finish.complete(ScanResult.UnreadablePhoto(response))
        advanceUntilIdle()
        assertEquals(ScanStage.Retake(response), model.state.value.stage)
    }

    @Test
    fun sendsOnlyBarcodePhotoAsRequiredPhotoWithLeadingZero() = runTest {
        val reads = mutableListOf<File>()
        val sent = mutableListOf<ScanSubmission>()
        val model = model(readBarcode = { photo -> reads.add(photo.file); "0123456789012" }) {
            sent += it
            ScanResult.UnreadablePhoto(response.copy(catalogStatus = CatalogStatus.NOT_FOUND))
        }
        model.setMode(ScanMode.BARCODE)
        model.acceptCapture(PhotoSlot.BARCODE, barcodePhoto)
        advanceUntilIdle()
        model.submit()
        advanceUntilIdle()
        assertEquals(listOf(barcodePhoto), reads)
        assertEquals(barcodePhoto, sent.single().photos.primary?.file)
        assertNull(sent.single().photos.barcode)
        assertEquals("0123456789012", sent.single().barcode)
        assertEquals("0123456789012", model.state.value.scannedBarcode)
        assertEquals(ScanMode.BARCODE, model.state.value.mode)
    }

    @Test
    fun barcodeModeWithNoCodeOffersPhotoReplacementWithoutSending() = runTest {
        var sends = 0
        val model = model { sends++; ScanResult.UnreadablePhoto(response) }
        model.setMode(ScanMode.BARCODE)
        model.acceptCapture(PhotoSlot.BARCODE, barcodePhoto)
        advanceUntilIdle()
        model.submit()
        advanceUntilIdle()
        assertEquals(0, sends)
        assertTrue((model.state.value.stage as ScanStage.Error).message.contains("Не удалось считать штрихкод"))
        model.editPhotos()
        assertTrue(model.state.value.canSubmit)
    }

    @Test
    fun readsCodeFromPrimaryAndAllowsIngredientsWithoutCode() = runTest {
        val sent = mutableListOf<ScanSubmission>()
        var code: String? = "0123456789012"
        val model = model(readBarcode = { code }) { sent += it; ScanResult.UnreadablePhoto(response) }
        model.acceptCapture(PhotoSlot.PRIMARY, primary)
        advanceUntilIdle()
        model.submit()
        advanceUntilIdle()
        assertEquals(code, sent.single().barcode)
        code = null
        model.editPhotos()
        model.submit()
        advanceUntilIdle()
        assertNull(sent.last().barcode)
        assertEquals(2, sent.size)
    }

    @Test
    fun carriesServerPropertiesIntoResultState() = runTest {
        val payload = requireNotNull(javaClass.getResource("/scan-result/filled.json")).readText()
        val serverResponse = Json { ignoreUnknownKeys = true }.decodeFromString<ScanResponse>(payload)
        val model = model { ScanResult.Success(serverResponse) }
        model.acceptCapture(PhotoSlot.PRIMARY, primary)
        advanceUntilIdle()
        model.submit()
        advanceUntilIdle()
        val result = model.state.value.stage as ScanStage.Result
        assertSame(serverResponse, result.response)
        assertEquals(serverResponse.properties?.text, result.properties.text)
    }

    @Test
    fun readsPrimaryThenBarcodePhotoAndRetriesIdenticalSubmission() = runTest {
        val reads = mutableListOf<File>()
        val sent = mutableListOf<ScanSubmission>()
        var allergens = listOf("арахис")
        val model = model(readBarcode = { photo ->
            reads.add(photo.file)
            if (photo.file == barcodePhoto) "0123456789012" else null
        }, readAllergens = { allergens }) { request ->
            sent.add(request)
            if (sent.size == 1) ScanResult.NetworkError(IOException()) else
                ScanResult.Success(response.copy(status = ScanStatus.OK, nextAction = null))
        }

        model.acceptCapture(PhotoSlot.PRIMARY, primary)
        advanceUntilIdle()
        model.acceptCapture(PhotoSlot.BARCODE, barcodePhoto)
        advanceUntilIdle()
        model.submit()
        advanceUntilIdle()
        assertTrue((model.state.value.stage as ScanStage.Error).canRetry)

        allergens = listOf("молоко")
        model.retry()
        model.retry()
        advanceUntilIdle()
        assertEquals(listOf(primary, barcodePhoto), reads)
        assertEquals(2, sent.size)
        assertSame(sent[0], sent[1])
        assertEquals("0123456789012", sent[1].barcode)
        assertEquals(listOf("арахис"), sent[1].allergens)
        assertTrue(model.state.value.stage is ScanStage.Result)
        assertTrue(primary.isFile && barcodePhoto.isFile)
        model.reset()
        assertFalse(primary.exists() || barcodePhoto.exists())
    }

    @Test
    fun replacingPrimaryAfterRetakeKeepsBarcodePhoto() = runTest {
        val model = model { ScanResult.UnreadablePhoto(response) }
        model.acceptCapture(PhotoSlot.PRIMARY, primary)
        advanceUntilIdle()
        model.acceptCapture(PhotoSlot.BARCODE, barcodePhoto)
        advanceUntilIdle()
        model.submit()
        advanceUntilIdle()
        assertTrue(model.state.value.stage is ScanStage.Retake)

        val replacement = files.newFile("reshoot.jpg")
        model.acceptCapture(PhotoSlot.PRIMARY, replacement)
        advanceUntilIdle()
        assertTrue(model.state.value.canSubmit)
        assertEquals(replacement, model.state.value.photos.primary?.file)
        assertEquals(barcodePhoto, model.state.value.photos.barcode?.file)
        assertFalse(primary.exists())
        assertTrue(barcodePhoto.isFile)
    }

    @Test
    fun acceptsPhotosBelowLimitAndKeepsThemIfReplacementIsTooLarge() = runTest {
        val mib = 1024L * 1024
        RandomAccessFile(primary, "rw").use { it.setLength(20 * mib) }
        RandomAccessFile(barcodePhoto, "rw").use { it.setLength(20 * mib - 4096) }
        val model = model { error("Selection must not upload photos") }
        model.acceptCapture(PhotoSlot.PRIMARY, primary)
        advanceUntilIdle()
        model.acceptCapture(PhotoSlot.BARCODE, barcodePhoto)
        advanceUntilIdle()
        assertTrue(model.state.value.canSubmit)

        val replacement = files.newFile("large.jpg")
        RandomAccessFile(replacement, "rw").use { it.setLength(20 * mib) }
        model.acceptCapture(PhotoSlot.BARCODE, replacement)
        advanceUntilIdle()
        assertEquals(ScanStage.Error("Общий размер фото должен быть меньше 40 МиБ"), model.state.value.stage)
        assertEquals(primary, model.state.value.photos.primary?.file)
        assertEquals(barcodePhoto, model.state.value.photos.barcode?.file)
        assertFalse(replacement.exists())
    }

    @Test
    fun multipartSizeErrorAllowsPhotoReplacementAndNewSubmission() = runTest {
        val sent = mutableListOf<ScanSubmission>()
        val model = model { submission ->
            sent.add(submission)
            if (sent.size == 1) ScanResult.RequestTooLarge else ScanResult.UnreadablePhoto(response)
        }
        model.acceptCapture(PhotoSlot.PRIMARY, primary)
        advanceUntilIdle()
        model.acceptCapture(PhotoSlot.BARCODE, barcodePhoto)
        advanceUntilIdle()
        model.submit()
        advanceUntilIdle()

        assertEquals(
            ScanStage.Error("Размер запроса превышает 40 МиБ. Замените одно из фото на снимок меньшего размера."),
            model.state.value.stage,
        )
        model.retry()
        advanceUntilIdle()
        assertEquals(1, sent.size)

        model.editPhotos()
        val replacement = files.newFile("smaller-barcode.jpg")
        model.acceptCapture(PhotoSlot.BARCODE, replacement)
        advanceUntilIdle()
        assertTrue(model.state.value.canSubmit)
        model.submit()
        advanceUntilIdle()

        assertEquals(2, sent.size)
        assertEquals(primary, sent.last().photos.primary?.file)
        assertEquals(replacement, sent.last().photos.barcode?.file)
        assertEquals(ScanStage.Retake(response), model.state.value.stage)
    }

    @Test
    fun exposesApiErrorsAndUsesServerRetryability() = runTest {
        val invalid = ScanResult.ApiError(422, ScanErrorResponse(
            ScanErrorStatus.INVALID_REQUEST,
            ScanError("invalid_photo", "Неверное фото", false),
        ))
        val technical = ScanResult.ApiError(503, ScanErrorResponse(
            ScanErrorStatus.TECHNICAL_ERROR,
            ScanError("ocr_unavailable", "OCR недоступен", true),
        ))
        val responses = ArrayDeque(listOf(technical, invalid))
        val model = model { responses.removeFirst() }
        model.acceptCapture(PhotoSlot.PRIMARY, primary)
        advanceUntilIdle()
        model.submit()
        advanceUntilIdle()
        assertEquals(ScanStage.Error("OCR недоступен", true, technical), model.state.value.stage)

        model.retry()
        advanceUntilIdle()
        assertEquals(ScanStage.Error("Неверное фото", false, invalid), model.state.value.stage)
        model.retry()
        advanceUntilIdle()
        assertTrue(responses.isEmpty())
        assertEquals(ScanStage.Error("Неверное фото", false, invalid), model.state.value.stage)
    }

    @Test
    fun showsResultWithLocalPhotosWhileCatalogPhotoLoadsAndCancelsOnNewScan() = runTest {
        val url = "https://example.test/product.jpg"
        val result = response.copy(
            status = ScanStatus.OK,
            catalogStatus = CatalogStatus.FOUND,
            product = ScanProduct("0123456789012", "Овёс", url),
            nextAction = null,
        )
        val requestedUrls = mutableListOf<String>()
        val waitForPhoto = CompletableDeferred<Unit>()
        var cancelled = false
        val model = model(loadCatalogPhoto = { requestedUrl ->
            requestedUrls += requestedUrl
            try {
                waitForPhoto.await()
                null
            } finally {
                cancelled = true
            }
        }) { ScanResult.Success(result) }
        model.acceptCapture(PhotoSlot.PRIMARY, primary)
        advanceUntilIdle()
        model.submit()
        runCurrent()

        assertEquals(listOf(url), requestedUrls)
        assertEquals(ScanStage.Result(result), model.state.value.stage)
        assertEquals(primary, model.state.value.photos.primary?.file)
        model.reset()
        runCurrent()

        assertTrue(cancelled)
        assertEquals(ScanUiState(), model.state.value)
    }

    private fun model(
        readBarcode: suspend (LocalScanPhoto) -> String? = { null },
        readAllergens: suspend () -> List<String> = { emptyList() },
        loadCatalogPhoto: suspend (String) -> android.graphics.Bitmap? = { null },
        send: suspend (ScanSubmission) -> ScanResult,
    ) = ScanViewModel(
        preparePhoto = { source ->
            val file = (source as PhotoSource.Camera).file
            val mimeType = if (file.extension == "png") "image/png" else "image/jpeg"
            LocalScanPhoto(file, mimeType)
        },
        readBarcode = readBarcode,
        readAllergens = readAllergens,
        send = send,
        loadCatalogPhoto = loadCatalogPhoto,
    )
}
