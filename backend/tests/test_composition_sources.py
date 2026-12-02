import json
import unittest
from io import BytesIO
from urllib.error import HTTPError, URLError
from unittest.mock import Mock, call, patch

from backend.app.services import ocr, open_food_facts as catalog
from backend.app.services.scan_service import resolve_composition


BARCODE = "0123456789012"
UPLOADED_PHOTO = b"uploaded photo"
CATALOG_PHOTO = b"catalog photo"
PHOTO_URL = "https://images.openfoodfacts.org/images/products/ingredients_ru.jpg"
FRONT_URL = "https://images.openfoodfacts.org/images/products/front_ru.jpg"
CATALOG_TEXT = "Состав: овсяные хлопья, сахар."
OCR_TEXT = "Состав: яблочное пюре.\nВозможны следы арахиса."


class CompositionSourcesTest(unittest.TestCase):
    def setUp(self):
        self.dependencies = Mock()
        self.enterContext(patch.object(catalog, "find_product", self.dependencies.find))
        self.enterContext(patch.object(catalog, "download_ingredients_photo", self.dependencies.download))
        self.enterContext(patch.object(ocr, "recognize_composition", self.dependencies.ocr))
        self.product = catalog.CatalogProduct(BARCODE, "Хлопья", FRONT_URL, ingredients_image_url=PHOTO_URL)
        self.dependencies.find.return_value = self.product
        self.dependencies.download.return_value = CATALOG_PHOTO

    def test_catalog_text_takes_priority(self):
        product = catalog.CatalogProduct(BARCODE, "Хлопья", FRONT_URL, CATALOG_TEXT, PHOTO_URL)
        self.dependencies.find.return_value = product
        result = resolve_composition(UPLOADED_PHOTO, BARCODE)
        self.assertEqual((result.status, result.catalog_status, result.source), ("ok", "found", "catalog_text"))
        self.assertEqual((result.product, result.text), (product, CATALOG_TEXT))
        self.assertEqual(self.dependencies.mock_calls, [call.find(BARCODE)])

    def test_ocr_catalog_photo_before_upload(self):
        self.dependencies.ocr.return_value = OCR_TEXT
        result = resolve_composition(UPLOADED_PHOTO, BARCODE)
        self.assertEqual((result.status, result.catalog_status, result.source), ("ok", "found", "catalog_photo_ocr"))
        self.assertEqual((result.product, result.text), (self.product, OCR_TEXT))
        self.assertEqual(self.dependencies.mock_calls, [call.find(BARCODE), call.download(PHOTO_URL), call.ocr(CATALOG_PHOTO)])

    def test_uploaded_photo_when_catalog_photo_is_unreadable(self):
        self.dependencies.ocr.side_effect = [None, OCR_TEXT]
        result = resolve_composition(UPLOADED_PHOTO, BARCODE)
        self.assertEqual((result.status, result.catalog_status, result.source), ("ok", "found", "uploaded_photo_ocr"))
        self.assertEqual(result.product, self.product)
        self.assertEqual(self.dependencies.mock_calls, [
            call.find(BARCODE), call.download(PHOTO_URL), call.ocr(CATALOG_PHOTO), call.ocr(UPLOADED_PHOTO),
        ])

    def test_uploaded_photo_when_no_catalog_photo_or_barcode(self):
        self.dependencies.find.return_value = catalog.CatalogProduct(BARCODE)
        self.dependencies.ocr.return_value = OCR_TEXT
        result = resolve_composition(UPLOADED_PHOTO, BARCODE)
        self.assertEqual((result.status, result.catalog_status, result.source), ("ok", "found", "uploaded_photo_ocr"))
        self.assertEqual(self.dependencies.mock_calls, [call.find(BARCODE), call.ocr(UPLOADED_PHOTO)])

        self.dependencies.reset_mock()
        result = resolve_composition(UPLOADED_PHOTO)
        self.assertEqual((result.status, result.catalog_status, result.source), ("ok", "not_checked", "uploaded_photo_ocr"))
        self.assertEqual(self.dependencies.mock_calls, [call.ocr(UPLOADED_PHOTO)])

    def test_catalog_miss_continues_with_uploaded_photo(self):
        self.dependencies.find.return_value = None
        self.dependencies.ocr.return_value = OCR_TEXT
        result = resolve_composition(UPLOADED_PHOTO, BARCODE)
        self.assertEqual((result.status, result.catalog_status, result.source), ("ok", "not_found", "uploaded_photo_ocr"))
        self.assertEqual(result.message, "Товар пока не найден в каталоге")
        self.assertIsNone(result.product)
        self.assertIsNone(result.next_action)
        self.assertEqual(self.dependencies.mock_calls, [call.find(BARCODE), call.ocr(UPLOADED_PHOTO)])

    def test_unreadable_photo_messages_follow_catalog_status(self):
        self.dependencies.ocr.return_value = None
        for barcode, product, status, message in (
            (BARCODE, self.product, "found", "Состав этого продукта пока недоступен в каталоге"),
            (BARCODE, None, "not_found", "Товар пока не найден в каталоге"),
            (None, None, "not_checked", "Не удалось прочитать состав. Сфотографируйте этикетку ещё раз"),
        ):
            with self.subTest(catalog_status=status):
                self.dependencies.find.return_value = product
                result = resolve_composition(UPLOADED_PHOTO, barcode)
                self.assertEqual((result.status, result.catalog_status), ("unreadable_photo", status))
                self.assertEqual((result.product, result.message), (product, message))
                self.assertEqual(result.next_action, "retake_ingredients_photo")
                self.assertIsNone(result.error)

    def test_catalog_outage_only_fails_if_uploaded_photo_cannot_recover(self):
        self.dependencies.find.side_effect = catalog.CatalogUnavailable("timeout")
        self.dependencies.ocr.side_effect = [OCR_TEXT, None]
        result = resolve_composition(UPLOADED_PHOTO, BARCODE)
        self.assertEqual((result.status, result.catalog_status, result.source), ("ok", "unavailable", "uploaded_photo_ocr"))
        result = resolve_composition(UPLOADED_PHOTO, BARCODE)
        self.assertEqual((result.status, result.catalog_status), ("technical_error", "unavailable"))
        self.assertEqual(result.error.code, "catalog_unavailable")
        self.assertTrue(result.error.retryable)
        self.assertIsNone(result.next_action)

    def test_catalog_ocr_failure_allows_upload_and_survives_unreadable_upload(self):
        for uploaded_result, expected_status in ((OCR_TEXT, "ok"), (None, "technical_error")):
            with self.subTest(status=expected_status):
                self.dependencies.ocr.side_effect = [ocr.OCRUnavailable("predictor failed"), uploaded_result]
                result = resolve_composition(UPLOADED_PHOTO, BARCODE)
                self.assertEqual(result.status, expected_status)
                if uploaded_result:
                    self.assertEqual(result.source, "uploaded_photo_ocr")
                else:
                    self.assertEqual(result.error.code, "ocr_unavailable")
                self.assertEqual(result.product, self.product)

    def test_catalog_photo_download_failure_is_distinct_from_ocr_failure(self):
        self.dependencies.download.side_effect = catalog.CatalogUnavailable("image request failed")
        self.dependencies.ocr.return_value = None
        result = resolve_composition(UPLOADED_PHOTO, BARCODE)
        self.assertEqual(result.status, "technical_error")
        self.assertEqual(result.error.code, "catalog_photo_unavailable")
        self.dependencies.ocr.assert_called_once_with(UPLOADED_PHOTO)

    def test_uploaded_ocr_failure_is_technical_but_invalid_bytes_propagate(self):
        self.dependencies.ocr.side_effect = ocr.OCRUnavailable("engine failed")
        result = resolve_composition(UPLOADED_PHOTO)
        self.assertEqual(result.status, "technical_error")
        self.assertEqual(result.error.code, "ocr_unavailable")
        self.assertIsNone(result.next_action)

        self.dependencies.ocr.side_effect = ocr.InvalidPhoto("decode failed")
        with self.assertRaises(ocr.InvalidPhoto):
            resolve_composition(UPLOADED_PHOTO)


class OpenFoodFactsTest(unittest.TestCase):
    def test_localized_fields_and_barcode(self):
        payload = {"status": 1, "product": {
            "lang": "en", "ingredients_text": "oat flakes", "ingredients_text_ru": CATALOG_TEXT,
            "product_name_ru": "Хлопья", "image_front_url": FRONT_URL,
            "selected_images": {"ingredients": {"display": {"ru": PHOTO_URL}}},
        }}
        with patch.object(catalog, "_open", return_value=BytesIO(json.dumps(payload).encode())) as request:
            self.assertEqual(catalog.find_product(BARCODE), catalog.CatalogProduct(
                BARCODE, "Хлопья", FRONT_URL, CATALOG_TEXT, PHOTO_URL,
            ))
        self.assertIn(f"/api/v2/product/{BARCODE}.json?fields=", request.call_args.args[0])

    def test_generic_ingredients_only_for_russian_card(self):
        for language, text, expected in (("en", "water, sugar", None), ("ru", "вода, сахар", "вода, сахар")):
            with self.subTest(language=language):
                payload = {"status": 1, "product": {
                    "lang": language, "ingredients_text": text, "ingredients_text_ru": "—",
                }}
                with patch.object(catalog, "_open", return_value=BytesIO(json.dumps(payload).encode())):
                    self.assertEqual(catalog.find_product(BARCODE).ingredients_text_ru, expected)

    def test_no_product_is_distinct_from_api_failure(self):
        with patch.object(catalog, "_open", return_value=BytesIO(b'{"status":0}')):
            self.assertIsNone(catalog.find_product(BARCODE))
        with patch.object(catalog, "_open", side_effect=HTTPError(catalog.API_URL, 404, "not found", {}, None)):
            self.assertIsNone(catalog.find_product(BARCODE))
        with patch.object(catalog, "_open", side_effect=URLError("DNS failed")):
            with self.assertRaises(catalog.CatalogUnavailable):
                catalog.find_product(BARCODE)
        with patch.object(catalog, "_open", return_value=BytesIO(b'{"status":1}')):
            with self.assertRaises(catalog.CatalogUnavailable):
                catalog.find_product(BARCODE)

    def test_download_uses_catalog_image_host(self):
        with patch.object(catalog, "_open", return_value=BytesIO(CATALOG_PHOTO)) as request:
            self.assertEqual(catalog.download_ingredients_photo(PHOTO_URL), CATALOG_PHOTO)
            with self.assertRaises(catalog.CatalogUnavailable):
                catalog.download_ingredients_photo("https://example.com/photo.jpg")
        request.assert_called_once_with(PHOTO_URL)


class ExtractCompositionTest(unittest.TestCase):
    def test_product_description_without_ingredients_requires_retake(self):
        lines = ["Описание: нежный вкус, мягкая текстура."]
        text = ocr.extract_composition(lines)
        with patch.object(ocr, "recognize_composition", return_value=text):
            result = resolve_composition(UPLOADED_PHOTO)

        with self.subTest(component="extractor"):
            self.assertIsNone(text)
        with self.subTest(component="scan service"):
            self.assertEqual((result.status, result.catalog_status), ("unreadable_photo", "not_checked"))
            self.assertEqual(result.next_action, "retake_ingredients_photo")

    def test_extracts_composition_and_traces_around_other_label_sections(self):
        self.assertEqual(ocr.extract_composition([
            "Описание: нежный вкус, мягкая текстура.",
            CATALOG_TEXT,
            "Пищевая ценность: 300 ккал",
            "Возможны следы арахиса.",
        ]), f"{CATALOG_TEXT}\nВозможны следы арахиса.")

    def test_accepts_cropped_list_and_single_labeled_ingredient(self):
        self.assertEqual(ocr.extract_composition(["вода, сахар"]), "вода, сахар")
        self.assertEqual(ocr.extract_composition([
            "вода, сахар", "Описание: нежный вкус, мягкая текстура.", "Возможны следы арахиса.",
        ]), "вода, сахар\nВозможны следы арахиса.")
        self.assertEqual(ocr.extract_composition(["Состав:", "сахар"]), "Состав:\nсахар")

    def test_empty_or_undecipherable_text_has_no_composition(self):
        for lines in ([], ["Состав: х 11"], ["Возможны следы арахиса."], ["Пищевая ценность: 300 ккал"]):
            with self.subTest(lines=lines):
                self.assertIsNone(ocr.extract_composition(lines))
