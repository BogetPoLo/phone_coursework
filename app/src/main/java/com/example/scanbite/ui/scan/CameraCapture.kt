package com.example.scanbite.ui.scan

import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.view.CameraController
import androidx.camera.view.LifecycleCameraController
import androidx.camera.view.PreviewView
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.material3.Button
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import java.io.File
import java.io.IOException

@Composable
internal fun CameraCapture(onCapture: (File) -> Unit, onBack: () -> Unit) {
    val context = LocalContext.current
    val lifecycle = LocalLifecycleOwner.current
    val executor = remember(context) { ContextCompat.getMainExecutor(context) }
    val controller = remember(context) {
        LifecycleCameraController(context).apply { setEnabledUseCases(CameraController.IMAGE_CAPTURE) }
    }
    val preview = remember(context) {
        PreviewView(context).apply { implementationMode = PreviewView.ImplementationMode.COMPATIBLE }
    }
    var active by remember { mutableStateOf(false) }
    var ready by remember { mutableStateOf(false) }
    var capturing by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }

    DisposableEffect(controller, lifecycle) {
        active = true
        val initialization = controller.initializationFuture
        initialization.addListener({
            if (active) {
                try {
                    initialization.get()
                    if (!controller.hasCamera(CameraSelector.DEFAULT_BACK_CAMERA)) {
                        controller.cameraSelector = CameraSelector.DEFAULT_FRONT_CAMERA
                    }
                    controller.bindToLifecycle(lifecycle)
                    preview.controller = controller
                    ready = true
                } catch (_: Exception) {
                    error = "Камера недоступна"
                }
            }
        }, executor)
        onDispose {
            active = false
            ready = false
            preview.controller = null
            controller.unbind()
        }
    }

    Column {
        AndroidView(factory = { preview }, modifier = Modifier.fillMaxWidth().height(360.dp))
        error?.let { Text(it) }
        Button(onClick = {
            capturing = true
            error = null
            var destination: File? = null
            try {
                val file = File.createTempFile("scanbite-camera-", ".jpg", context.cacheDir)
                destination = file
                controller.takePicture(
                    ImageCapture.OutputFileOptions.Builder(file).build(), executor,
                    object : ImageCapture.OnImageSavedCallback {
                        override fun onImageSaved(output: ImageCapture.OutputFileResults) {
                            if (active) {
                                capturing = false
                                onCapture(file)
                            } else {
                                file.delete()
                            }
                        }

                        override fun onError(exception: ImageCaptureException) {
                            file.delete()
                            if (active) {
                                capturing = false
                                error = "Не удалось сделать снимок"
                            }
                        }
                    },
                )
            } catch (_: IOException) {
                destination?.delete()
                capturing = false
                error = "Не удалось сохранить снимок"
            } catch (_: RuntimeException) {
                destination?.delete()
                capturing = false
                error = "Не удалось сделать снимок"
            }
        }, enabled = ready && !capturing) { Text("Снять фото") }
        Button(onClick = onBack) { Text("Назад") }
    }
}
