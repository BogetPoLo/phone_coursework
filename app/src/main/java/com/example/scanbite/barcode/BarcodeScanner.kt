package com.example.scanbite.barcode

import com.example.scanbite.ui.scan.LocalScanPhoto
import com.example.scanbite.ui.scan.loadPhotoBitmap
import com.google.mlkit.vision.barcode.BarcodeScannerOptions
import com.google.mlkit.vision.barcode.BarcodeScanning
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.common.InputImage
import kotlin.coroutines.resume
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext

internal class BarcodeScanner {
    suspend fun read(photo: LocalScanPhoto): String? {
        val bitmap = withContext(Dispatchers.IO) { loadPhotoBitmap(photo, maxSide = 2560) } ?: return null
        val options = BarcodeScannerOptions.Builder()
            .setBarcodeFormats(
                Barcode.FORMAT_EAN_13,
                Barcode.FORMAT_EAN_8,
                Barcode.FORMAT_UPC_A,
                Barcode.FORMAT_UPC_E,
                Barcode.FORMAT_ITF,
            )
            .build()
        val scanner = try {
            BarcodeScanning.getClient(options)
        } catch (_: RuntimeException) {
            bitmap.recycle()
            return null
        }
        val task = try {
            scanner.process(InputImage.fromBitmap(bitmap, 0))
        } catch (_: RuntimeException) {
            scanner.close()
            bitmap.recycle()
            return null
        }
        return suspendCancellableCoroutine { continuation ->
            task.addOnCompleteListener { completed ->
                try {
                    val code = if (completed.isSuccessful) {
                        completed.result.firstNotNullOfOrNull { barcode ->
                            retailBarcodeValue(barcode.rawValue, barcode.format)
                        }
                    } else {
                        null
                    }
                    if (continuation.isActive) continuation.resume(code)
                } finally {
                    scanner.close()
                    bitmap.recycle()
                }
            }
        }
    }
}


internal fun retailBarcodeValue(rawValue: String?, format: Int): String? {
    val value = rawValue?.takeIf { it.isNotEmpty() && it.all { digit -> digit in '0'..'9' } } ?: return null
    if (format == Barcode.FORMAT_ITF && value.length != 14) return null
    // ML Kit can identify a zero-prefixed EAN-13 as UPC-A. Use its GTIN-13 form.
    return if (format == Barcode.FORMAT_UPC_A && value.length == 12) "0$value" else value
}
