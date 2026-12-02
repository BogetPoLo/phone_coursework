from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from ..services.scan_service import CatalogStatus, CompositionSource


class ProductResponse(BaseModel):
    barcode: str
    name: str | None
    image_url: HttpUrl | None


class IngredientResponse(BaseModel):
    name: str
    children: list["IngredientResponse"]


class CompositionResponse(BaseModel):
    source: CompositionSource
    text: str
    ingredients: list[IngredientResponse]


class AllergenWarningResponse(BaseModel):
    kind: Literal["contains", "may_contain", "possible_match"]
    allergen: str
    evidence: str
    message: str


class CatalogReference(BaseModel):
    kind: Literal["open_food_facts", "usda"]
    entry_id: str
    version: str
    origin: str


class AdditiveResponse(BaseModel):
    status: Literal["known", "unknown_code"]
    code: str | None
    name: str | None
    function: str | None
    evidence: str
    name_ru: str | None
    description: str
    source: CatalogReference | None


class UsdaReference(BaseModel):
    kind: Literal["usda"]
    dataset: Literal["foundation_foods", "sr_legacy"]
    dataset_version: str
    fdc_id: int
    origin: str


class NutrientFactResponse(BaseModel):
    name: str
    ingredient: str
    amount: float
    unit: str
    basis: Literal["per_100g_ingredient"]
    basis_label: Literal["на 100 г ингредиента"]
    source: UsdaReference


class ComponentResponse(NutrientFactResponse):
    explanation: str
    properties: list[NutrientFactResponse]


class AttentionPointResponse(BaseModel):
    ingredient: str
    properties: list[NutrientFactResponse]
    name: str
    explanation: str
    source: CatalogReference


class NutrientResponse(BaseModel):
    name: str
    amount: float
    unit: str


class ProfileResponse(BaseModel):
    fdc_id: int
    dataset: Literal["foundation_foods", "sr_legacy"]
    dataset_version: str
    basis: Literal["per_100g_ingredient"]
    nutrients: list[NutrientResponse]


class IngredientProfileResponse(BaseModel):
    ingredient: str
    profile: ProfileResponse | None


class SummaryResponse(BaseModel):
    source: Literal["qwen", "template"]
    text: str


class ScanResponse(BaseModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    status: Literal["ok", "unreadable_photo"]
    catalog_status: CatalogStatus
    product: ProductResponse | None
    composition: CompositionResponse | None = None
    allergen_warnings: list[AllergenWarningResponse] = Field(default_factory=list)
    additives: list[AdditiveResponse] = Field(default_factory=list)
    ingredient_profiles: list[IngredientProfileResponse] = Field(default_factory=list)
    beneficial_components: list[ComponentResponse] = Field(default_factory=list)
    points_of_attention: list[AttentionPointResponse] = Field(default_factory=list)
    vitamins_and_minerals: list[NutrientFactResponse] = Field(default_factory=list)
    summary: SummaryResponse | None = None
    properties: SummaryResponse = Field(default_factory=lambda: SummaryResponse(
        source="template", text="Подтверждённых данных для сводки состава нет.",
    ))
    message: str | None
    next_action: Literal["retake_ingredients_photo"] | None


class ErrorDetails(BaseModel):
    code: str
    message: str
    retryable: bool


class ScanErrorResponse(BaseModel):
    status: Literal["invalid_request", "technical_error"]
    error: ErrorDetails
