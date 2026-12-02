package com.example.scanbite.ui.scan

import android.content.Context
import android.graphics.Bitmap
import android.net.Uri
import androidx.annotation.MainThread
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.example.scanbite.ui.result.CompositionProperties
import com.example.scanbite.ui.result.compositionProperties
import com.example.scanbite.BuildConfig
import com.example.scanbite.barcode.BarcodeScanner
import com.example.scanbite.data.preferences.AllergenStore
import com.example.scanbite.data.remote.CatalogPhotoLoader
import com.example.scanbite.data.remote.ScanClient
import com.example.scanbite.data.remote.ScanPhoto
import com.example.scanbite.data.remote.ScanResponse
import com.example.scanbite.data.remote.ScanResult
import java.io.File
import java.io.IOException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.asRequestBody

enum class PhotoSlot { PRIMARY, BARCODE }
enum class ScanMode { INGREDIENTS, BARCODE }

data class ScanPhotos(val primary: LocalScanPhoto? = null, val barcode: LocalScanPhoto? = null) {
    operator fun get(slot: PhotoSlot): LocalScanPhoto? = when (slot) {
        PhotoSlot.PRIMARY -> primary
        PhotoSlot.BARCODE -> barcode
    }

    internal fun replace(slot: PhotoSlot, photo: LocalScanPhoto?): ScanPhotos = when (slot) {
        PhotoSlot.PRIMARY -> copy(primary = photo)
        PhotoSlot.BARCODE -> copy(barcode = photo)
    }
}

sealed interface ScanStage {
    data object Selecting : ScanStage
    data class PreparingPhoto(val slot: PhotoSlot) : ScanStage
    data object Loading : ScanStage
    data class Result(val response: ScanResponse, val catalogPhoto: Bitmap? = null) : ScanStage {
        val properties: CompositionProperties = response.compositionProperties()
    }
    data class Retake(val response: ScanResponse) : ScanStage
    data class Error(
        val message: String,
        val canRetry: Boolean = false,
        val apiError: ScanResult.ApiError? = null,
    ) : ScanStage
}

data class ScanUiState(
    val photos: ScanPhotos = ScanPhotos(),
    val stage: ScanStage = ScanStage.Selecting,
    val mode: ScanMode = ScanMode.INGREDIENTS,
    val scannedBarcode: String? = null,
) {
    val isBusy: Boolean get() = stage == ScanStage.Loading || stage is ScanStage.PreparingPhoto
    val canSubmit: Boolean get() = stage == ScanStage.Selecting && (photos.primary != null || photos.barcode != null)
}

internal data class ScanSubmission(val photos: ScanPhotos, val barcode: String?, val allergens: List<String>)

@MainThread
class ScanViewModel internal constructor(
    private val preparePhoto: suspend (PhotoSource) -> LocalScanPhoto,
    private val readBarcode: suspend (LocalScanPhoto) -> String?,
    private val readAllergens: suspend () -> List<String>,
    private val send: suspend (ScanSubmission) -> ScanResult,
    private val loadCatalogPhoto: suspend (String) -> Bitmap? = CatalogPhotoLoader::load,
) : ViewModel() {
    private val mutableState = MutableStateFlow(ScanUiState())
    val state = mutableState.asStateFlow()
    private var pending: ScanSubmission? = null
    private var catalogPhotoJob: Job? = null

    fun setMode(mode: ScanMode) {
        if (state.value.isBusy) return
        pending = null
        mutableState.value = state.value.copy(mode = mode, stage = ScanStage.Selecting, scannedBarcode = null)
    }

    fun selectPhoto(slot: PhotoSlot, uri: Uri) = select(slot, PhotoSource.Gallery(uri))

    /** Takes ownership of a temporary file created by the app's CameraX screen. */
    fun acceptCapture(slot: PhotoSlot, file: File) = select(slot, PhotoSource.Camera(file))

    private fun select(slot: PhotoSlot, source: PhotoSource) {
        val current = state.value
        if (current.isBusy) {
            (source as? PhotoSource.Camera)?.file?.delete()
            return
        }
        catalogPhotoJob?.cancel()
        mutableState.value = current.copy(stage = ScanStage.PreparingPhoto(slot))
        viewModelScope.launch {
            try {
                val photo = preparePhoto(source)
                val otherPhoto = current.photos[slot.other()]
                if (photo.file.length() + (otherPhoto?.file?.length() ?: 0L) >= MAX_TOTAL_PHOTO_BYTES) {
                    photo.file.delete()
                    throw PhotoInputException("Общий размер фото должен быть меньше 40 МиБ")
                }
                current.photos[slot]?.file?.delete()
                pending = null
                mutableState.value = ScanUiState(current.photos.replace(slot, photo), mode = current.mode)
            } catch (error: IOException) {
                pending = null
                val message = (error as? PhotoInputException)?.message ?: "Не удалось открыть фото"
                mutableState.value = current.copy(stage = ScanStage.Error(message))
            } catch (_: SecurityException) {
                pending = null
                mutableState.value = current.copy(stage = ScanStage.Error("Нет доступа к фото"))
            }
        }
    }

    fun removePhoto(slot: PhotoSlot) {
        val current = state.value
        if (current.isBusy) return
        catalogPhotoJob?.cancel()
        current.photos[slot]?.file?.delete()
        pending = null
        mutableState.value = ScanUiState(current.photos.replace(slot, null), mode = current.mode)
    }

    fun editPhotos() {
        if (state.value.isBusy) return
        catalogPhotoJob?.cancel()
        pending = null
        mutableState.value = state.value.copy(stage = ScanStage.Selecting)
    }

    fun reset() {
        if (state.value.isBusy) return
        catalogPhotoJob?.cancel()
        clearPhotos()
        pending = null
        mutableState.value = ScanUiState()
    }

    fun submit() {
        if (state.value.canSubmit) launchScan()
    }

    fun retry() {
        if ((state.value.stage as? ScanStage.Error)?.canRetry == true) launchScan()
    }

    private fun launchScan() {
        val current = state.value
        val photos = current.photos
        val primary = photos.primary ?: photos.barcode ?: return
        // The API accepts a single barcode photo as its required photo part.
        val uploadPhotos = if (photos.primary == null) ScanPhotos(primary = primary) else photos
        // Publish synchronously on the main thread before launching any work.
        mutableState.value = current.copy(stage = ScanStage.Loading, scannedBarcode = pending?.barcode)
        viewModelScope.launch {
            try {
                val submission = pending ?: ScanSubmission(
                    photos = uploadPhotos,
                    barcode = readBarcode(primary) ?: photos.barcode?.takeIf { it !== primary }?.let { readBarcode(it) },
                    allergens = readAllergens().toList(),
                ).also { pending = it }
                if (current.mode == ScanMode.BARCODE && submission.barcode == null) {
                    pending = null
                    mutableState.value = current.copy(stage = ScanStage.Error(
                        "Не удалось считать штрихкод. Снимите его крупнее и без бликов или выберите другое фото.",
                    ), scannedBarcode = null)
                    return@launch
                }
                mutableState.value = state.value.copy(scannedBarcode = submission.barcode)
                val stage = when (val result = send(submission)) {
                    is ScanResult.Success -> ScanStage.Result(result.response)
                    is ScanResult.UnreadablePhoto -> ScanStage.Retake(result.response)
                    ScanResult.RequestTooLarge -> ScanStage.Error(
                        "Размер запроса превышает 40 МиБ. Замените одно из фото на снимок меньшего размера.",
                    )
                    is ScanResult.ApiError -> ScanStage.Error(
                        result.response.error.message, result.response.error.retryable, result,
                    )
                    is ScanResult.NetworkError -> ScanStage.Error("Не удалось связаться с сервером", canRetry = true)
                    is ScanResult.UnexpectedResponse -> ScanStage.Error(
                        "Не удалось обработать ответ сервера (HTTP ${result.httpCode})",
                        canRetry = result.httpCode >= 500,
                    )
                }
                if (stage !is ScanStage.Error || !stage.canRetry) pending = null
                mutableState.value = current.copy(stage = stage, scannedBarcode = submission.barcode)
                if (stage is ScanStage.Result) fetchCatalogPhoto(stage)
            } catch (error: CancellationException) {
                throw error
            } catch (error: PhotoInputException) {
                pending = null
                mutableState.value = current.copy(stage = ScanStage.Error(error.message.orEmpty()))
            } catch (_: IOException) {
                mutableState.value = current.copy(
                    stage = ScanStage.Error("Не удалось прочитать данные для отправки", canRetry = true),
                )
            } catch (_: MissingScanAddressException) {
                pending = null
                mutableState.value = current.copy(stage = ScanStage.Error("Адрес сервера ScanBite не настроен"))
            }
        }
    }

    private fun fetchCatalogPhoto(result: ScanStage.Result) {
        val url = result.response.product?.imageUrl ?: return
        catalogPhotoJob = viewModelScope.launch {
            val bitmap = loadCatalogPhoto(url) ?: return@launch
            val current = state.value
            if (current.stage === result) {
                mutableState.value = current.copy(stage = result.copy(catalogPhoto = bitmap))
            }
        }
    }

    override fun onCleared() {
        clearPhotos()
    }

    private fun clearPhotos() {
        state.value.photos.primary?.file?.delete()
        state.value.photos.barcode?.file?.delete()
    }

    private fun PhotoSlot.other() = when (this) {
        PhotoSlot.PRIMARY -> PhotoSlot.BARCODE
        PhotoSlot.BARCODE -> PhotoSlot.PRIMARY
    }

    companion object {
        private const val MAX_TOTAL_PHOTO_BYTES = 40L * 1024 * 1024

        fun factory(context: Context, allergens: AllergenStore) = viewModelFactory {
            initializer {
                val photoFiles = ScanPhotoFiles(context.applicationContext)
                val scanner = BarcodeScanner()
                val client by lazy {
                    if (BuildConfig.SCAN_API_BASE_URL.isBlank()) throw MissingScanAddressException()
                    ScanClient.create()
                }
                ScanViewModel(
                    preparePhoto = photoFiles::prepare,
                    readBarcode = scanner::read,
                    readAllergens = { allergens.allergens.first() },
                    send = { submission ->
                        client.scan(
                            photo = requireNotNull(submission.photos.primary).asUpload(),
                            allergens = submission.allergens,
                            barcodePhoto = submission.photos.barcode?.asUpload(),
                            barcode = submission.barcode,
                        )
                    },
                )
            }
        }
    }
}

private fun LocalScanPhoto.asUpload(): ScanPhoto {
    if (!file.isFile) throw PhotoInputException("Локальное фото недоступно")
    val extension = if (mimeType == "image/png") "png" else "jpg"
    return ScanPhoto("photo.$extension", file.asRequestBody(mimeType.toMediaType()))
}

private class MissingScanAddressException : IllegalStateException()
