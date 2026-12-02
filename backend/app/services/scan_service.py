from dataclasses import dataclass
from typing import Literal

from ..analysis import analyze_composition
from ..analysis.composition_properties import composition_properties
from ..db.repository import ReferenceRepository
from . import ocr, open_food_facts as catalog


CatalogStatus = Literal["found", "not_found", "not_checked", "unavailable"]
CompositionSource = Literal["catalog_text", "catalog_photo_ocr", "uploaded_photo_ocr"]
FailureCode = Literal["catalog_unavailable", "catalog_photo_unavailable", "ocr_unavailable"]

_NOT_FOUND = "Товар пока не найден в каталоге"
_UNREADABLE_MESSAGES = {
    "found": "Состав этого продукта пока недоступен в каталоге",
    "not_found": _NOT_FOUND,
    "not_checked": "Не удалось прочитать состав. Сфотографируйте этикетку ещё раз",
}
_ERROR_MESSAGES = {
    "catalog_unavailable": "Каталог временно недоступен. Повторите отправку фото.",
    "catalog_photo_unavailable": "Фото состава из каталога временно недоступно. Повторите отправку фото.",
    "ocr_unavailable": "Сервис распознавания временно недоступен. Повторите отправку фото.",
}


@dataclass(frozen=True, slots=True)
class CompositionError:
    code: FailureCode
    message: str
    retryable: bool = True


@dataclass(frozen=True, slots=True)
class CompositionResult:
    status: Literal["ok", "unreadable_photo", "technical_error"]
    catalog_status: CatalogStatus
    product: catalog.CatalogProduct | None = None
    source: CompositionSource | None = None
    text: str | None = None
    message: str | None = None
    next_action: Literal["retake_ingredients_photo"] | None = None
    error: CompositionError | None = None


def resolve_composition(photo: bytes, barcode: str | None = None) -> CompositionResult:
    """Select the first usable composition. OCR of invalid uploaded bytes raises InvalidPhoto."""
    catalog_status: CatalogStatus = "not_checked"
    product = None
    failure: FailureCode | None = None

    if barcode:
        try:
            product = catalog.find_product(barcode)
            catalog_status = "found" if product else "not_found"
        except catalog.CatalogUnavailable:
            catalog_status = "unavailable"
            failure = "catalog_unavailable"

    if product and product.ingredients_text_ru:
        return CompositionResult("ok", catalog_status, product, "catalog_text", product.ingredients_text_ru)

    if product and product.ingredients_image_url:
        try:
            catalog_photo = catalog.download_ingredients_photo(product.ingredients_image_url)
            text = ocr.recognize_composition(catalog_photo)
        except (catalog.CatalogUnavailable, ocr.InvalidPhoto):
            failure = "catalog_photo_unavailable"
        except ocr.OCRUnavailable:
            failure = "ocr_unavailable"
        else:
            if text:
                return CompositionResult("ok", catalog_status, product, "catalog_photo_ocr", text)

    try:
        text = ocr.recognize_composition(photo)
    except ocr.OCRUnavailable:
        failure = "ocr_unavailable"
    else:
        if text:
            return CompositionResult(
                "ok", catalog_status, product, "uploaded_photo_ocr", text,
                message=_NOT_FOUND if catalog_status == "not_found" else None,
            )

    if failure:
        return CompositionResult(
            "technical_error", catalog_status, product,
            error=CompositionError(failure, _ERROR_MESSAGES[failure]),
        )
    return CompositionResult(
        "unreadable_photo", catalog_status, product,
        message=_UNREADABLE_MESSAGES[catalog_status],
        next_action="retake_ingredients_photo",
    )


def process_scan(
    photo: bytes, barcode: str | None, allergens: list[str], repository: ReferenceRepository,
    *, barcode_photo: bytes | None = None,
) -> tuple[CompositionResult, dict]:
    # Check uploads even when the catalog can supply the composition without OCR.
    try:
        ocr.decode_photo(photo)
        if barcode_photo is not None:
            ocr.decode_photo(barcode_photo)
    except ocr.OCRUnavailable:
        return CompositionResult(
            "technical_error", "not_checked",
            error=CompositionError("ocr_unavailable", _ERROR_MESSAGES["ocr_unavailable"]),
        ), {}

    result = resolve_composition(photo, barcode)
    nutrition = result.product.nutrition if result.product else None
    if nutrition is None and result.status != "technical_error":
        try:
            nutrition = ocr.recognize_nutrition(photo)
        except (ocr.OCRUnavailable, ocr.InvalidPhoto):
            pass  # Optional nutrition cannot turn a readable composition into a failure.
    if result.status != "ok":
        return result, {"properties": composition_properties([], [], nutrition)} if nutrition else {}
    if result.source is None or result.text is None:
        raise ValueError("Successful composition resolution must include a source and text")
    analysis = analyze_composition(result.text, allergens, repository, source=result.source, template_only=True)
    analysis["properties"] = composition_properties(analysis["beneficial_components"], analysis["points_of_attention"], nutrition)
    return result, analysis
