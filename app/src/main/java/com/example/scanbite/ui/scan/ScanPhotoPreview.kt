package com.example.scanbite.ui.scan

import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

@Composable
internal fun ScanPhotoPreview(photo: LocalScanPhoto, label: String) {
    val image by produceState<ImageBitmap?>(null, photo) {
        value = null
        value = withContext(Dispatchers.IO) { loadPhotoBitmap(photo, maxSide = 640)?.asImageBitmap() }
    }
    image?.let { Image(it, label, modifier = Modifier.fillMaxWidth().heightIn(max = 160.dp)) }
}
