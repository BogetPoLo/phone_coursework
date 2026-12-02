package com.example.scanbite.ui.components

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import kotlin.math.cos
import kotlin.math.sin

private val BreadInk = Color(0xFF4A280F)

/** A cap and a rounded heel, with fixed-width crust even for a very long composition. */
@Composable
internal fun BreadPanel(content: @Composable ColumnScope.() -> Unit) {
    Column(
        Modifier.fillMaxWidth().testTag("composition-bread").drawBehind {
            fun loaf(inset: Float): Path {
                val l = inset
                val r = size.width - inset
                val bottom = size.height - inset
                val cap = 55.dp.toPx().coerceAtMost((bottom - l) / 3)
                return Path().apply {
                    moveTo(l + 26.dp.toPx(), bottom)
                    quadraticTo(l, bottom, l, bottom - 26.dp.toPx())
                    lineTo(l, l + cap)
                    cubicTo(l - 6.dp.toPx(), l + cap / 2, l, l, size.width / 2, l)
                    cubicTo(r, l, r + 6.dp.toPx(), l + cap / 2, r, l + cap)
                    lineTo(r, bottom - 26.dp.toPx())
                    quadraticTo(r, bottom, r - 26.dp.toPx(), bottom)
                    close()
                }
            }
            drawPath(loaf(2.dp.toPx()), Color(0xFFAD632D))
            drawPath(loaf(12.dp.toPx()), Color(0xFFF3C682))
            drawCircle(Color(0xFFD99A54), 3.dp.toPx(), Offset(size.width * .19f, 29.dp.toPx()))
            drawCircle(Color(0xFFD99A54), 2.dp.toPx(), Offset(size.width * .79f, 34.dp.toPx()))
        }.padding(horizontal = 30.dp, vertical = 44.dp).heightIn(min = 100.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        androidx.compose.runtime.CompositionLocalProvider(
            androidx.compose.material3.LocalContentColor provides BreadInk,
        ) { content() }
    }
}

@Composable
internal fun SausagePanel(content: @Composable ColumnScope.() -> Unit) {
    Column(
        Modifier.fillMaxWidth().testTag("allergen-sausage").drawBehind {
            val tie = 20.dp.toPx()
            val mid = size.height / 2
            val tail = 15.dp.toPx()
            val ends = Path().apply {
                moveTo(tie, mid); lineTo(2.dp.toPx(), mid - tail)
                lineTo(2.dp.toPx(), mid + tail); close()
                moveTo(size.width - tie, mid); lineTo(size.width - 2.dp.toPx(), mid - tail)
                lineTo(size.width - 2.dp.toPx(), mid + tail); close()
            }
            drawPath(ends, Color(0xFFB95745))
            drawRoundRect(Color(0xFF8A332C), Offset(tie, 2.dp.toPx()),
                Size(size.width - tie * 2, size.height - 4.dp.toPx()), CornerRadius(36.dp.toPx()))
            drawRoundRect(Color(0xFFB5604A), Offset(tie + 8.dp.toPx(), 8.dp.toPx()),
                Size(size.width - tie * 2 - 16.dp.toPx(), 7.dp.toPx()), CornerRadius(4.dp.toPx()))
        }.padding(horizontal = 38.dp, vertical = 26.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        androidx.compose.runtime.CompositionLocalProvider(
            androidx.compose.material3.LocalContentColor provides Color(0xFFFFF3DF),
        ) { content() }
    }
}

@Composable
internal fun TomatoDeleteDialog(
    allergen: String,
    busy: Boolean,
    error: String?,
    onCancel: () -> Unit,
    onDelete: () -> Unit,
) {
    Dialog(onDismissRequest = { if (!busy) onCancel() }) {
        Box(Modifier.fillMaxWidth().testTag("delete-tomato")) {
            Canvas(Modifier.matchParentSize()) {
                val center = Offset(size.width / 2, size.height / 2)
                val radius = minOf(size.width, size.height) / 2
                drawOval(Color(0xFFA12B23))
                drawOval(Color(0xFFEE6854), Offset(9.dp.toPx(), 9.dp.toPx()),
                    Size(size.width - 18.dp.toPx(), size.height - 18.dp.toPx()))
                drawOval(Color(0xFFFFA087), Offset(17.dp.toPx(), 17.dp.toPx()),
                    Size(size.width - 34.dp.toPx(), size.height - 34.dp.toPx()), style = Stroke(3.dp.toPx()))
                // Seeds around the cut face; all text sits on an opaque cream panel.
                for (i in 0 until 16) {
                    val angle = i * Math.PI / 8
                    val x = center.x + cos(angle).toFloat() * (size.width / 2 - 25.dp.toPx())
                    val y = center.y + sin(angle).toFloat() * (size.height / 2 - 25.dp.toPx())
                    drawOval(Color(0xFFFFD18A), Offset(x - 2.dp.toPx(), y - 4.dp.toPx()),
                        Size(4.dp.toPx(), 8.dp.toPx()))
                }
                val stem = Path().apply {
                    moveTo(center.x, 0f)
                    lineTo(center.x - radius * .22f, 12.dp.toPx())
                    lineTo(center.x - radius * .04f, 10.dp.toPx())
                    lineTo(center.x + radius * .12f, 24.dp.toPx())
                    lineTo(center.x + radius * .09f, 8.dp.toPx())
                    lineTo(center.x + radius * .25f, 8.dp.toPx())
                    close()
                }
                drawPath(stem, Color(0xFF456D32))
            }
            Column(
                Modifier.verticalScroll(rememberScrollState()).padding(32.dp).background(Color(0xFFFFF3DF), RoundedCornerShape(22.dp)).padding(20.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Text("Удалить аллерген?", color = BreadInk, style = MaterialTheme.typography.titleLarge)
                Text(allergen, color = BreadInk, style = MaterialTheme.typography.titleMedium)
                error?.let { Text(it, color = Color(0xFF942D23)) }
                TextButton(onClick = onCancel, enabled = !busy, modifier = Modifier.fillMaxWidth()) {
                    Text("Отмена", color = BreadInk)
                }
                Button(onClick = onDelete, enabled = !busy, modifier = Modifier.fillMaxWidth(),
                    colors = ButtonDefaults.buttonColors(containerColor = Color(0xFF942D23), contentColor = Color.White)) {
                    Text(if (busy) "Удаляем…" else "Удалить")
                }
            }
        }
    }
}
