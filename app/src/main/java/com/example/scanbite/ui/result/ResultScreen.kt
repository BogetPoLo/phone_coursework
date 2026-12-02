package com.example.scanbite.ui.result

import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.unit.dp
import com.example.scanbite.data.remote.AllergenWarning
import com.example.scanbite.data.remote.AllergenWarningKind
import com.example.scanbite.data.remote.ScanAdditive
import com.example.scanbite.ui.components.BreadPanel
import com.example.scanbite.ui.components.SausagePanel
import com.example.scanbite.ui.scan.ScanPhotoPreview
import com.example.scanbite.ui.scan.ScanPhotos
import com.example.scanbite.ui.scan.ScanStage

@Composable
internal fun ResultScreen(
    result: ScanStage.Result,
    photos: ScanPhotos,
    onNewScan: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val response = result.response
    val catalogPhoto = result.catalogPhoto
    LazyColumn(modifier, verticalArrangement = Arrangement.spacedBy(12.dp)) {
        items(response.allergenWarnings) { warning -> AllergenBanner(warning) }
        if (catalogPhoto != null) {
            item {
                val image = remember(catalogPhoto) { catalogPhoto.asImageBitmap() }
                Image(image, "Фото товара из каталога", Modifier.fillMaxWidth().heightIn(max = 240.dp))
            }
        } else {
            photos.primary?.let { photo -> item { ScanPhotoPreview(photo, "Основное фото") } }
            photos.barcode?.let { photo -> item { ScanPhotoPreview(photo, "Фото штрихкода") } }
        }
        response.product?.name?.let { name -> item { Text(name, style = MaterialTheme.typography.headlineSmall) } }
        response.message?.let { message -> item { Text(message) } }
        item {
            BreadPanel {
                Text(result.properties.text)
            }
        }
        if (response.additives.isNotEmpty()) {
            item { SectionTitle("Пищевые добавки") }
            items(response.additives) { additive -> AdditiveCard(additive) }
        }
        item { Button(onClick = onNewScan) { Text("Новое сканирование") } }
    }
}

@Composable
private fun AllergenBanner(warning: AllergenWarning) {
    val possibleMatch = warning.kind == AllergenWarningKind.POSSIBLE_MATCH
    SausagePanel {
        Text(warning.allergen.replaceFirstChar { it.titlecase() }, style = MaterialTheme.typography.titleLarge)
        Text(warning.message, style = MaterialTheme.typography.titleMedium)
        if (possibleMatch && !warning.message.contains("Проверьте упаковку", ignoreCase = true)) {
            Text("Проверьте упаковку")
        }
        if (warning.evidence.isNotBlank()) Text(warning.evidence, style = MaterialTheme.typography.bodyMedium)
    }
}

@Composable
private fun AdditiveCard(additive: ScanAdditive) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            val content = additive.cardContent()
            Text(content.title, style = MaterialTheme.typography.titleSmall)
            if (content.unknownCode) Text("Неизвестный код")
            content.function?.let { Text(it) }
            if (content.description.isNotBlank()) Text(content.description)
        }
    }
}

@Composable
private fun SectionTitle(text: String) {
    Text(text, style = MaterialTheme.typography.titleMedium)
}
