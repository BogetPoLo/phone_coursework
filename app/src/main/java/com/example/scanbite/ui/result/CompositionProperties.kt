package com.example.scanbite.ui.result

import com.example.scanbite.data.remote.ScanResponse

data class CompositionProperties(val text: String)

internal fun ScanResponse.compositionProperties() = CompositionProperties(
    text = properties?.text?.takeIf { it.isNotBlank() }
        ?: "Подтверждённых данных для сводки состава нет.",
)
