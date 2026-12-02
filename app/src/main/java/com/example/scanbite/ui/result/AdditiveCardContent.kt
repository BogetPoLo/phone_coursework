package com.example.scanbite.ui.result

import com.example.scanbite.data.remote.AdditiveStatus
import com.example.scanbite.data.remote.ScanAdditive

internal data class AdditiveCardContent(
    val title: String,
    val unknownCode: Boolean,
    val function: String?,
    val description: String,
)

internal fun ScanAdditive.cardContent() = AdditiveCardContent(
    title = if (status == AdditiveStatus.UNKNOWN_CODE) evidence else listOfNotNull(
        code?.takeIf { it.isNotBlank() },
        nameRu?.takeIf { it.isNotBlank() } ?: name?.takeIf { it.isNotBlank() },
    ).joinToString(" · ").ifBlank { evidence },
    unknownCode = status == AdditiveStatus.UNKNOWN_CODE,
    function = function?.takeIf { it.isNotBlank() },
    description = description,
)
