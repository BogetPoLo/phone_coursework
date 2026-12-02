package com.example.scanbite.ui.scan

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.net.Uri
import androidx.exifinterface.media.ExifInterface
import java.io.File
import java.io.IOException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext

class LocalScanPhoto internal constructor(internal val file: File, internal val mimeType: String) {
    val uri: Uri get() = Uri.fromFile(file)
}

internal sealed interface PhotoSource {
    data class Gallery(val uri: Uri) : PhotoSource
    data class Camera(val file: File) : PhotoSource
}

internal class ScanPhotoFiles(private val context: Context) {
    suspend fun prepare(source: PhotoSource): LocalScanPhoto {
        // Keep ownership here until the IO result has been delivered to the caller.
        var staged: File? = (source as? PhotoSource.Camera)?.file
        try {
            return withContext(Dispatchers.IO) {
                val file = staged ?: File.createTempFile("scanbite-", ".photo", context.cacheDir)
                    .also { staged = it }
                if (source is PhotoSource.Gallery) {
                    val input = context.contentResolver.openInputStream(source.uri)
                        ?: throw IOException("Cannot open selected photo")
                    input.use {
                        file.outputStream().use { output ->
                            val buffer = ByteArray(DEFAULT_BUFFER_SIZE)
                            var total = 0L
                            while (true) {
                                currentCoroutineContext().ensureActive()
                                val count = input.read(buffer)
                                if (count == -1) break
                                total += count
                                if (total >= MAX_PHOTO_BYTES) throw PhotoInputException("Фото слишком большое")
                                output.write(buffer, 0, count)
                            }
                        }
                    }
                }
                if (file.length() >= MAX_PHOTO_BYTES) throw PhotoInputException("Фото слишком большое")
                val bounds = photoBounds(file)
                if (bounds.outWidth <= 0 || bounds.outHeight <= 0) {
                    throw PhotoInputException("Не удалось прочитать фото")
                }
                val original = LocalScanPhoto(file, bounds.outMimeType.orEmpty())
                if (original.mimeType == "image/jpeg" || original.mimeType == "image/png") {
                    original
                } else {
                    convertPhoto(original)
                }
            }
        } catch (error: Exception) {
            staged?.delete()
            throw error
        }
    }

    private fun convertPhoto(photo: LocalScanPhoto): LocalScanPhoto {
        val bitmap = loadPhotoBitmap(photo, maxSide = 3072)
            ?: throw PhotoInputException("Не удалось преобразовать фото в JPEG или PNG")
        try {
            val usePng = bitmap.hasAlpha()
            val format = if (usePng) Bitmap.CompressFormat.PNG else Bitmap.CompressFormat.JPEG
            val saved = photo.file.outputStream().use { bitmap.compress(format, 95, it) }
            if (!saved) throw PhotoInputException("Не удалось преобразовать фото в JPEG или PNG")
            return LocalScanPhoto(photo.file, if (usePng) "image/png" else "image/jpeg")
        } finally {
            bitmap.recycle()
        }
    }

    private companion object {
        const val MAX_PHOTO_BYTES = 40L * 1024 * 1024
    }
}

internal class PhotoInputException(message: String) : IOException(message)

private fun photoBounds(file: File): BitmapFactory.Options =
    BitmapFactory.Options().apply {
        inJustDecodeBounds = true
        BitmapFactory.decodeFile(file.path, this)
    }

internal fun loadPhotoBitmap(photo: LocalScanPhoto, maxSide: Int): Bitmap? {
    val bounds = photoBounds(photo.file)
    if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null
    var sample = 1
    while (maxOf(bounds.outWidth, bounds.outHeight) / sample > maxSide) sample *= 2
    val bitmap = BitmapFactory.decodeFile(photo.file.path, BitmapFactory.Options().apply {
        inSampleSize = sample
    }) ?: return null
    val exif = try {
        ExifInterface(photo.file)
    } catch (_: IOException) {
        return bitmap
    }
    if (exif.rotationDegrees == 0 && !exif.isFlipped) return bitmap

    val transform = Matrix()
    if (exif.isFlipped) transform.setScale(-1f, 1f)
    transform.postRotate(exif.rotationDegrees.toFloat())
    return Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, transform, true)
        .also { if (it !== bitmap) bitmap.recycle() }
}
