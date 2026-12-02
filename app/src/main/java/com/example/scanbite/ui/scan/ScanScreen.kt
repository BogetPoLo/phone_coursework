package com.example.scanbite.ui.scan

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.InetAddresses
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Surface
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.graphics.Color
import com.example.scanbite.data.preferences.AllergenStore
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.example.scanbite.BuildConfig
import com.example.scanbite.ui.result.ResultScreen

private enum class NetworkAction { SUBMIT, RETRY }

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ScanScreen(
    viewModel: ScanViewModel,
    allergenStore: AllergenStore,
    onAllergens: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val context = LocalContext.current
    var showActions by rememberSaveable { mutableStateOf(false) }
    var cameraSlot by rememberSaveable { mutableStateOf<PhotoSlot?>(null) }
    var permissionSlot by rememberSaveable { mutableStateOf<PhotoSlot?>(null) }
    var permissionError by rememberSaveable { mutableStateOf(false) }
    var localNetworkError by rememberSaveable { mutableStateOf(false) }
    var pendingNetworkAction by rememberSaveable { mutableStateOf<NetworkAction?>(null) }
    val needsLocalNetwork = remember { Build.VERSION.SDK_INT >= 37 && isLocalScanServer() }

    fun runNetworkAction(action: NetworkAction) {
        when (action) {
            NetworkAction.SUBMIT -> viewModel.submit()
            NetworkAction.RETRY -> viewModel.retry()
        }
    }

    val cameraPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) { cameraSlot = permissionSlot; showActions = false }
        permissionError = !granted
        permissionSlot = null
    }
    val primaryPicker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        uri?.let { viewModel.selectPhoto(PhotoSlot.PRIMARY, it) }
    }
    val barcodePicker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        uri?.let { viewModel.selectPhoto(PhotoSlot.BARCODE, it) }
    }
    val localNetworkPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        val action = pendingNetworkAction
        localNetworkError = !granted
        pendingNetworkAction = null
        if (granted && action != null) runNetworkAction(action)
    }

    fun withLocalNetworkPermission(action: NetworkAction) {
        if (pendingNetworkAction != null) return
        val permission = Manifest.permission.ACCESS_LOCAL_NETWORK
        if (needsLocalNetwork && ContextCompat.checkSelfPermission(context, permission) != PackageManager.PERMISSION_GRANTED) {
            pendingNetworkAction = action
            localNetworkPermission.launch(permission)
        } else {
            localNetworkError = false
            runNetworkAction(action)
        }
    }

    fun openCamera(slot: PhotoSlot) {
        permissionError = false
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            showActions = false
            cameraSlot = slot
        } else {
            permissionSlot = slot
            cameraPermission.launch(Manifest.permission.CAMERA)
        }
    }

    fun openGallery(slot: PhotoSlot) {
        val picker = if (slot == PhotoSlot.PRIMARY) primaryPicker else barcodePicker
        picker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
    }

    val stage = state.stage
    BackHandler(enabled = cameraSlot != null || stage is ScanStage.Result) {
        if (cameraSlot != null) cameraSlot = null else viewModel.editPhotos()
    }
    if (stage is ScanStage.Result && cameraSlot == null) {
        Surface(modifier, color = MaterialTheme.colorScheme.background) {
            ResultScreen(stage, state.photos, onNewScan = viewModel::reset,
                modifier = Modifier.fillMaxSize().padding(16.dp))
        }
        return
    }

    val slot = cameraSlot
    if (slot != null) {
        Column(modifier.background(MaterialTheme.colorScheme.background).padding(16.dp).verticalScroll(rememberScrollState())) {
            CameraCapture(onCapture = { file ->
                cameraSlot = null
                showActions = true
                viewModel.acceptCapture(slot, file)
            }, onBack = { cameraSlot = null; showActions = true })
        }
        return
    }
    LaunchedEffect(stage) {
        if (stage != ScanStage.Selecting && stage !is ScanStage.Result) showActions = true
    }
    MaterialTheme(colorScheme = darkColorScheme(
        primary = Color(0xFFF6C958), onPrimary = Color(0xFF131313),
        surface = ScanBackground, onSurface = Color(0xFFF4F0E9),
    )) {
        ScanHome(allergenStore, onScan = { showActions = true }, modifier = modifier)
        if (showActions || permissionError || localNetworkError) ModalBottomSheet(
            onDismissRequest = { showActions = false; permissionError = false; localNetworkError = false },
            sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
            containerColor = ScanBackground,
        ) {
            Column(Modifier.padding(horizontal = 20.dp).padding(bottom = 24.dp)
                .verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Сканирование", style = MaterialTheme.typography.headlineSmall)
                if (stage == ScanStage.Selecting) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(selected = state.mode == ScanMode.INGREDIENTS,
                        onClick = { viewModel.setMode(ScanMode.INGREDIENTS) }, label = { Text("Состав") })
                    FilterChip(selected = state.mode == ScanMode.BARCODE,
                        onClick = { viewModel.setMode(ScanMode.BARCODE) }, label = { Text("Штрихкод") })
                }
                state.scannedBarcode?.let { Text("Считан штрихкод: $it") }
                if (permissionError) Text("Разрешите доступ к камере или выберите фото из галереи")
                if (localNetworkError) {
                    Text("Разрешите доступ к локальной сети, чтобы связаться с сервером")
                    TextButton(onClick = {
                        context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null)))
                    }) { Text("Открыть настройки") }
                }
                when (stage) {
                    ScanStage.Selecting -> {
                        if (state.mode == ScanMode.BARCODE) {
                            PhotoSelection("Фото штрихкода", state.photos.barcode, PhotoSlot.BARCODE,
                                ::openCamera, ::openGallery, viewModel::removePhoto)
                            if (state.photos.primary != null) PhotoSelection("Фото состава", state.photos.primary, PhotoSlot.PRIMARY,
                                ::openCamera, ::openGallery, viewModel::removePhoto)
                        } else {
                            PhotoSelection("Фото состава или упаковки", state.photos.primary, PhotoSlot.PRIMARY,
                                ::openCamera, ::openGallery, viewModel::removePhoto)
                            PhotoSelection("Фото штрихкода (необязательно)", state.photos.barcode, PhotoSlot.BARCODE,
                                ::openCamera, ::openGallery, viewModel::removePhoto)
                        }
                        Button(onClick = { withLocalNetworkPermission(NetworkAction.SUBMIT) }, enabled = state.canSubmit) {
                            Text("Отправить")
                        }
                    }
                    is ScanStage.PreparingPhoto, ScanStage.Loading -> {
                        CircularProgressIndicator()
                        Text(if (stage == ScanStage.Loading) "Анализируем состав" else "Подготавливаем фото")
                    }
                    is ScanStage.Result -> Unit
                    is ScanStage.Retake -> {
                        Text(stage.response.message ?: "Сфотографируйте состав ещё раз")
                        Button(onClick = { openCamera(PhotoSlot.PRIMARY) }) { Text("Сфотографировать состав") }
                        TextButton(onClick = { openGallery(PhotoSlot.PRIMARY) }) { Text("Выбрать из галереи") }
                        TextButton(onClick = viewModel::reset) { Text("Новое сканирование") }
                    }
                    is ScanStage.Error -> {
                        Text(stage.message, color = MaterialTheme.colorScheme.error)
                        if (stage.canRetry) Button(onClick = { withLocalNetworkPermission(NetworkAction.RETRY) }) {
                            Text("Повторить отправку")
                        }
                        TextButton(onClick = viewModel::editPhotos) { Text("Изменить фото") }
                    }
                }
            }
        }
    }
}

@androidx.annotation.RequiresApi(29)
private fun isLocalScanServer(): Boolean {
    val host = Uri.parse(BuildConfig.SCAN_API_BASE_URL).host?.trim('[', ']', '.') ?: return false
    if (host.endsWith(".local", ignoreCase = true)) return true
    if (!InetAddresses.isNumericAddress(host)) return false
    val address = InetAddresses.parseNumericAddress(host)
    val isUniqueLocalIpv6 = address.address.size == 16 && (address.address[0].toInt() and 0xfe) == 0xfc
    return address.isSiteLocalAddress || address.isLinkLocalAddress || isUniqueLocalIpv6
}

@Composable
private fun PhotoSelection(
    label: String,
    photo: LocalScanPhoto?,
    slot: PhotoSlot,
    onCamera: (PhotoSlot) -> Unit,
    onGallery: (PhotoSlot) -> Unit,
    onRemove: (PhotoSlot) -> Unit,
) {
    Text(label, style = MaterialTheme.typography.titleMedium)
    if (photo != null) ScanPhotoPreview(photo, label)
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        TextButton(onClick = { onCamera(slot) }) { Text("Камера") }
        TextButton(onClick = { onGallery(slot) }) { Text("Галерея") }
        if (photo != null) TextButton(onClick = { onRemove(slot) }) { Text("Удалить") }
    }
}

