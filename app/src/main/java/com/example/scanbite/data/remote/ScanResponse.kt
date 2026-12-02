package com.example.scanbite.data.remote

import java.io.IOException
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class ScanResponse(
    val status: ScanStatus,
    @SerialName("catalog_status") val catalogStatus: CatalogStatus,
    val product: ScanProduct?,
    val composition: ScanComposition?,
    @SerialName("allergen_warnings") val allergenWarnings: List<AllergenWarning>,
    val additives: List<ScanAdditive>,
    @SerialName("ingredient_profiles") val ingredientProfiles: List<IngredientProfile>,
    val summary: ScanSummary?,
    val properties: ScanSummary? = null,
    val message: String?,
    @SerialName("next_action") val nextAction: ScanAction?,
    @SerialName("beneficial_components") val beneficialComponents: List<NutrientFact> = emptyList(),
    @SerialName("points_of_attention") val pointsOfAttention: List<AttentionPoint> = emptyList(),
    @SerialName("vitamins_and_minerals") val vitaminsAndMinerals: List<NutrientFact> = emptyList(),
)

@Serializable
enum class ScanStatus {
    @SerialName("ok") OK,
    @SerialName("unreadable_photo") UNREADABLE_PHOTO,
}

@Serializable
enum class CatalogStatus {
    @SerialName("found") FOUND,
    @SerialName("not_found") NOT_FOUND,
    @SerialName("not_checked") NOT_CHECKED,
    @SerialName("unavailable") UNAVAILABLE,
}

@Serializable
enum class ScanAction {
    @SerialName("retake_ingredients_photo") RETAKE_INGREDIENTS_PHOTO,
}

@Serializable
data class ScanProduct(
    val barcode: String,
    val name: String?,
    @SerialName("image_url") val imageUrl: String?,
)

@Serializable
data class ScanComposition(
    val source: CompositionSource,
    val text: String,
    val ingredients: List<ScanIngredient>,
)

@Serializable
enum class CompositionSource {
    @SerialName("catalog_text") CATALOG_TEXT,
    @SerialName("catalog_photo_ocr") CATALOG_PHOTO_OCR,
    @SerialName("uploaded_photo_ocr") UPLOADED_PHOTO_OCR,
}

@Serializable
data class ScanIngredient(val name: String, val children: List<ScanIngredient>)

@Serializable
data class AllergenWarning(
    val kind: AllergenWarningKind,
    val allergen: String,
    val evidence: String,
    val message: String,
)

@Serializable
enum class AllergenWarningKind {
    @SerialName("contains") CONTAINS,
    @SerialName("may_contain") MAY_CONTAIN,
    @SerialName("possible_match") POSSIBLE_MATCH,
}

@Serializable
data class ScanAdditive(
    val status: AdditiveStatus,
    val code: String?,
    val name: String?,
    val function: String?,
    val evidence: String,
    @SerialName("name_ru") val nameRu: String? = null,
    val description: String = if (status == AdditiveStatus.UNKNOWN_CODE) "Нет расшифровки в справочнике" else "",
    val source: CatalogReference? = null,
)

@Serializable
enum class AdditiveStatus {
    @SerialName("known") KNOWN,
    @SerialName("unknown_code") UNKNOWN_CODE,
}

@Serializable
data class CatalogReference(
    val kind: String,
    @SerialName("entry_id") val entryId: String,
    val version: String,
    val origin: String,
)

@Serializable
data class UsdaReference(
    val kind: String,
    val dataset: UsdaDataset,
    @SerialName("dataset_version") val datasetVersion: String,
    @SerialName("fdc_id") val fdcId: Long,
    val origin: String,
)

@Serializable
data class NutrientFact(
    val name: String,
    val ingredient: String,
    val amount: Double,
    val unit: String,
    val basis: NutrientBasis,
    @SerialName("basis_label") val basisLabel: String,
    val source: UsdaReference,
    val properties: List<NutrientFact> = emptyList(),
)

@Serializable
data class AttentionPoint(
    val name: String,
    val explanation: String,
    val source: CatalogReference,
    val properties: List<NutrientFact> = emptyList(),
)

@Serializable
data class IngredientProfile(val ingredient: String, val profile: UsdaProfile?)

@Serializable
data class UsdaProfile(
    @SerialName("fdc_id") val fdcId: Long,
    val dataset: UsdaDataset,
    @SerialName("dataset_version") val datasetVersion: String,
    val basis: NutrientBasis,
    val nutrients: List<IngredientNutrient>,
)

@Serializable
enum class UsdaDataset {
    @SerialName("foundation_foods") FOUNDATION_FOODS,
    @SerialName("sr_legacy") SR_LEGACY,
}

@Serializable
enum class NutrientBasis {
    @SerialName("per_100g_ingredient") PER_100G_INGREDIENT,
}

@Serializable
data class IngredientNutrient(val name: String, val amount: Double, val unit: String)

@Serializable
data class ScanSummary(val source: SummarySource, val text: String)

@Serializable
enum class SummarySource {
    @SerialName("qwen") QWEN,
    @SerialName("template") TEMPLATE,
}

@Serializable
data class ScanErrorResponse(val status: ScanErrorStatus, val error: ScanError)

@Serializable
enum class ScanErrorStatus {
    @SerialName("invalid_request") INVALID_REQUEST,
    @SerialName("technical_error") TECHNICAL_ERROR,
}

@Serializable
data class ScanError(val code: String, val message: String, val retryable: Boolean)

sealed interface ScanResult {
    data class Success(val response: ScanResponse) : ScanResult
    data class UnreadablePhoto(val response: ScanResponse) : ScanResult
    data object RequestTooLarge : ScanResult
    data class ApiError(val httpCode: Int, val response: ScanErrorResponse) : ScanResult
    data class UnexpectedResponse(val httpCode: Int) : ScanResult
    data class NetworkError(val cause: IOException) : ScanResult
}
