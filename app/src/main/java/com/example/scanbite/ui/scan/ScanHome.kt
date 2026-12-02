package com.example.scanbite.ui.scan

import androidx.compose.animation.Crossfade
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.example.scanbite.R
import com.example.scanbite.data.preferences.AllergenStore
import com.example.scanbite.ui.components.TomatoDeleteDialog
import java.io.IOException
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.launch
import kotlin.math.sin

internal val ScanBackground = Color(0xFF131313)
private val CheeseInk = Color(0xFF3D2504)

@Composable
internal fun ScanHome(
    store: AllergenStore,
    onScan: () -> Unit,
    modifier: Modifier = Modifier,
) {
    var leftHand by rememberSaveable { mutableStateOf(false) }
    var editing by rememberSaveable { mutableStateOf(false) }
    var draft by rememberSaveable { mutableStateOf("") }
    var pendingDelete by rememberSaveable { mutableStateOf<String?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var saving by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val keyboard = LocalSoftwareKeyboardController.current
    val focus = LocalFocusManager.current
    val inputFocus = remember { FocusRequester() }
    val bringInputIntoView = remember { BringIntoViewRequester() }
    val imeBottom = WindowInsets.ime.getBottom(LocalDensity.current)
    val flow = remember(store) {
        store.allergens.catch { cause ->
            if (cause !is IOException) throw cause
            error = "Не удалось прочитать список аллергенов"
        }
    }
    val allergens by flow.collectAsStateWithLifecycle(initialValue = emptyList())
    val hand by animateFloatAsState(if (leftHand) 1f else 0f,
        tween(550, easing = FastOutSlowInEasing), label = "hand-position")

    fun startEditing() { editing = true }
    fun addAllergen() {
        val value = draft.trim()
        if (value.isEmpty() || saving) return
        saving = true
        scope.launch {
            try {
                store.add(value)
                if (draft.trim() == value) draft = ""
                error = null
            } catch (_: IOException) { error = "Не удалось сохранить аллерген" }
            finally { saving = false }
        }
    }
    LaunchedEffect(editing) {
        if (editing) {
            inputFocus.requestFocus()
            keyboard?.show()
        }
    }
    LaunchedEffect(imeBottom, editing) {
        if (editing && imeBottom > 0) bringInputIntoView.bringIntoView()
    }

    BoxWithConstraints(modifier.background(ScanBackground).imePadding()) {
        // Keep controls readable with the IME open; scroll the whole canvas when needed.
        val widthScale = maxWidth.value / 360f
        val scale = minOf(widthScale, maxHeight.value / 780f).coerceAtLeast(minOf(widthScale, 1f))
        fun region(x: Float, y: Float, w: Float, h: Float) = Modifier
            .offset((x * scale).dp, (y * scale).dp).size((w * scale).dp, (h * scale).dp)
        Box(Modifier.fillMaxSize().verticalScroll(rememberScrollState()), contentAlignment = Alignment.TopCenter) {
            Box(Modifier.size((360 * scale).dp, (780 * scale).dp)) {
                Box(region(15f, 11f, 327f, 205f).testTag("allergen-cheese")
                    .clip(RoundedCornerShape((29 * scale).dp))
                    .combinedClickable(role = Role.Button, onClick = {}, onDoubleClick = ::startEditing)
                    .semantics {
                        contentDescription = "Личные аллергены. Два тапа по сыру — добавить аллерген"
                        customActions = listOf(CustomAccessibilityAction("Добавить аллерген") { startEditing(); true })
                    }) {
                    Crossfade(leftHand, animationSpec = tween(550), label = "cheese-decoration") { left ->
                        Image(painterResource(if (left) R.drawable.scan_cheese_left else R.drawable.scan_cheese),
                            null, Modifier.fillMaxSize(), contentScale = ContentScale.FillBounds)
                    }
                    Column(Modifier.fillMaxSize().padding(horizontal = (23 * scale).dp, vertical = (16 * scale).dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        if (editing) Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                            Text("Личные аллергены", Modifier.weight(1f), color = CheeseInk,
                                style = MaterialTheme.typography.labelLarge)
                            TextButton(onClick = {
                                editing = false
                                focus.clearFocus()
                                keyboard?.hide()
                            }) { Text("Готово", color = CheeseInk) }
                        }
                        LazyColumn(Modifier.fillMaxWidth().weight(1f).testTag("allergen-list"),
                            verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            itemsIndexed(allergens, key = { _, name -> name }) { index, allergen ->
                                Text("${index + 1}. ${allergen.replaceFirstChar { it.titlecase() }}",
                                    color = Color(0xFFFFF8E9),
                                    style = MaterialTheme.typography.bodyLarge,
                                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
                                        .clip(RoundedCornerShape(10.dp)).background(Color(0xFF895600))
                                        .combinedClickable(onClick = {}, onDoubleClick = ::startEditing,
                                            onLongClickLabel = "Удалить аллерген", onLongClick = {
                                                error = null
                                                pendingDelete = allergen
                                                keyboard?.hide()
                                            }).padding(horizontal = 12.dp, vertical = 12.dp))
                            }
                        }
                        if (editing) Row(Modifier.fillMaxWidth().bringIntoViewRequester(bringInputIntoView),
                            verticalAlignment = Alignment.CenterVertically) {
                            OutlinedTextField(draft, onValueChange = { draft = it },
                                modifier = Modifier.weight(1f).focusRequester(inputFocus).testTag("allergen-input"),
                                label = { Text("Аллерген") }, singleLine = true,
                                textStyle = MaterialTheme.typography.bodyLarge,
                                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                                keyboardActions = KeyboardActions(onDone = { addAllergen() }),
                                colors = OutlinedTextFieldDefaults.colors(
                                    focusedTextColor = CheeseInk, unfocusedTextColor = CheeseInk,
                                    focusedContainerColor = Color(0xFFFFE4A1), unfocusedContainerColor = Color(0xFFFFE4A1),
                                    focusedBorderColor = CheeseInk, unfocusedBorderColor = CheeseInk,
                                    focusedLabelColor = CheeseInk, unfocusedLabelColor = CheeseInk, cursorColor = CheeseInk))
                            TextButton(onClick = ::addAllergen, enabled = draft.isNotBlank() && !saving,
                                modifier = Modifier.semantics { contentDescription = "Добавить аллерген" }) {
                                Text("+", fontSize = 28.sp, color = CheeseInk)
                            }
                        }
                    }
                }
                Image(painterResource(R.drawable.scan_hints),
                    "Два тапа по сыру — добавить аллерген. Зажать аллерген — удалить его",
                    region(15f, 230f, 327f, 40f), contentScale = ContentScale.FillBounds)
                Image(painterResource(R.drawable.scan_orbit), "Распознать состав или штрихкод",
                    region(111f - 96f * hand, 309f, 234f, 234f).testTag("scan-orbit")
                        .clip(CircleShape).clickable(role = Role.Button, onClick = onScan),
                    contentScale = ContentScale.FillBounds)
                Box(region(16f, 689f, 328f, 75f).testTag("hand-toggle")
                    .clickable(role = Role.Button) { leftHand = !leftHand }
                    .semantics {
                        contentDescription = if (leftHand) "Включить режим правой руки" else "Включить режим левой руки"
                    }) {
                    Crossfade(leftHand, Modifier.offset((198f * hand * scale).dp, (-80f * sin(Math.PI * hand).toFloat() * scale).dp)
                        .size((127 * scale).dp, (75 * scale).dp), tween(550), label = "carrot-direction") { left ->
                        Image(painterResource(if (left) R.drawable.scan_carrot_left else R.drawable.scan_carrot_right),
                            null, Modifier.fillMaxSize(), contentScale = ContentScale.FillBounds)
                    }
                    Box(Modifier.offset(((139f - 139f * hand) * scale).dp, 0.dp)
                        .size((189 * scale).dp, (75 * scale).dp), contentAlignment = Alignment.Center) {
                        Text(if (leftHand) "Режим правой руки" else "Режим левой руки",
                            color = Color(0xFFF4F0E9), fontSize = 14.sp, fontWeight = FontWeight.Bold,
                            fontStyle = FontStyle.Italic)
                    }
                }
                error?.let { Text(it, color = Color(0xFFF6C958), modifier = region(16f, 565f, 328f, 100f)) }
            }
        }
    }
    pendingDelete?.let { allergen ->
        TomatoDeleteDialog(allergen, saving, error,
            onCancel = { pendingDelete = null; error = null },
            onDelete = {
                if (!saving) {
                    saving = true
                    scope.launch {
                        try { store.remove(allergen); pendingDelete = null; error = null }
                        catch (_: IOException) { error = "Не удалось удалить аллерген" }
                        finally { saving = false }
                    }
                }
            })
    }
}
