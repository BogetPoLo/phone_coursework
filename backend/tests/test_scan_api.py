import asyncio
import json
from io import BytesIO
import os
import socket
import unittest
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from uvicorn import Config
from uvicorn.protocols.http.h11_impl import H11Protocol
from uvicorn.server import ServerState

from backend.app.main import app
from backend.app.services import ocr
from backend.app.services.open_food_facts import CatalogProduct, CatalogUnavailable
from backend.scripts.import_reference_data import import_reference_data


ROOT = Path(__file__).resolve().parents[2]
PHOTO = (ROOT / "docs/qa/fixtures/ocr-ru-synthetic.png").read_bytes()
FIXTURE = ROOT / "backend/tests/fixtures/reference_data/manifest.json"
BARCODE = "0123456789012"
PHOTO_PART = ("photo", PHOTO, "label.png", "image/png")
SUCCESS_KEYS = {
    "status", "catalog_status", "product", "composition", "allergen_warnings",
    "additives", "ingredient_profiles", "summary", "message", "next_action",
    "beneficial_components", "points_of_attention", "vitamins_and_minerals",
    "properties",
}


def _form(parts):
    boundary = "scanbite-test-boundary"
    chunks = []
    for name, data, filename, content_type in parts:
        disposition = f'Content-Disposition: form-data; name="{name}"'
        if filename is not None:
            disposition += f'; filename="{filename}"'
        headers = f"--{boundary}\r\n{disposition}\r\n"
        if content_type:
            headers += f"Content-Type: {content_type}\r\n"
        chunks.extend((headers.encode("ascii"), b"\r\n", data, b"\r\n"))
    chunks.append(f"--{boundary}--\r\n".encode("ascii"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def _text(name, value):
    return name, value.encode("utf-8"), None, None


def _request(client, method, path, body, content_type):
    with client:
        client.settimeout(40)
        connection = HTTPConnection("127.0.0.1")
        connection.sock = client
        headers = {"Connection": "close"}
        if content_type is not None:
            headers["Content-Type"] = content_type
        connection.request(method, path, body=body, headers=headers)
        with connection.getresponse() as response:
            return response.status, response.headers.get_content_type(), json.loads(response.read())


class ScanHTTPCase(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        directory = cls.enterClassContext(TemporaryDirectory())
        database = Path(directory) / "reference.sqlite3"
        import_reference_data(FIXTURE, database)
        cls.enterClassContext(patch.dict(os.environ, {"SCANBITE_DB_PATH": str(database)}))

    async def request(self, method, path, body=None, content_type=None):
        # Exercise Uvicorn's real HTTP/1.1 protocol without a listening port.
        client, server = socket.socketpair()
        config = Config(app, http="h11", lifespan="off", log_config=None, access_log=False)
        state = ServerState()
        with client:
            try:
                transport, _ = await asyncio.get_running_loop().connect_accepted_socket(
                    lambda: H11Protocol(config, state, {}), server,
                )
            except Exception:
                server.close()
                raise
            try:
                status, media_type, payload = await asyncio.to_thread(
                    _request, client, method, path, body, content_type,
                )
            finally:
                transport.close()
        self.assertEqual(media_type, "application/json")
        return status, payload

    async def post(self, *parts):
        body, content_type = _form(parts)
        return await self.request("POST", "/api/v1/scan", body, content_type)

    def assert_scan_error(self, response, status, kind, code, *, retryable=False):
        actual_status, result = response
        self.assertEqual(actual_status, status)
        self.assertEqual(set(result), {"status", "error"})
        self.assertEqual(result["status"], kind)
        self.assertEqual(set(result["error"]), {"code", "message", "retryable"})
        self.assertEqual(result["error"]["code"], code)
        self.assertIsInstance(result["error"]["message"], str)
        self.assertIs(result["error"]["retryable"], retryable)


class ScanAPITest(ScanHTTPCase):
    async def test_empty_additive_reference_returns_503(self):
        from backend.app.db.repository import ReferenceUnavailable
        with (
            patch.object(ocr, 'recognize_composition', return_value='Состав: E536, вода.'),
            patch('backend.app.db.repository.ReferenceRepository.find_additive', side_effect=ReferenceUnavailable),
        ):
            status, result = await self.post(PHOTO_PART, _text('allergens', '[]'))
        self.assertEqual(status, 503)
        self.assertEqual(result['error']['code'], 'reference_unavailable')
        self.assertTrue(result['error']['retryable'])

    async def test_barcode_to_off_json_and_additive_variants(self):
        text = "Состав: E330, Е330, E 330, E-330, E160a, 330 г."
        payload = {"status": 1, "product": {"ingredients_text_ru": text, "product_name_ru": "Контроль"}}
        with (
            patch("backend.app.services.open_food_facts._open", return_value=BytesIO(json.dumps(payload).encode())) as off,
            patch.object(ocr, "recognize_composition") as recognize,
            patch("backend.app.services.qwen.OllamaClient.chat", side_effect=ConnectionRefusedError()),
        ):
            status, result = await self.post(PHOTO_PART, _text("barcode", BARCODE), _text("allergens", "[]"))
        self.assertEqual((status, result["catalog_status"], result["composition"]["source"]),
                         (200, "found", "catalog_text"))
        self.assertEqual(result["product"]["barcode"], BARCODE)
        self.assertIn(f"/api/v2/product/{BARCODE}.json?fields=", off.call_args.args[0])
        recognize.assert_not_called()
        self.assertEqual([(a["code"], a["status"]) for a in result["additives"]],
                         [("E330", "unknown_code"), ("E160A", "known")])

    async def test_ocr_e_code_line_breaks_survive_to_response(self):
        text = "Состав: вода, E\n330, Е\r\n160а, 330 г."
        with (
            patch.object(ocr, "recognize_composition", return_value=text),
            patch("backend.app.services.qwen.OllamaClient.chat", side_effect=ConnectionRefusedError()),
        ):
            status, result = await self.post(PHOTO_PART, _text("allergens", "[]"))
        self.assertEqual(status, 200)
        self.assertEqual(result["composition"]["text"], text)
        self.assertEqual([(a["code"], a["evidence"]) for a in result["additives"]],
                         [("E330", "E\n330"), ("E160A", "Е\r\n160а")])

    async def test_openapi_and_health(self):
        self.assertEqual(await self.request("GET", "/health"), (200, {"status": "ok"}))
        status, schema = await self.request("GET", "/openapi.json")
        self.assertEqual(status, 200)
        operation = schema["paths"]["/api/v1/scan"]["post"]
        request_fields = operation["requestBody"]["content"]["multipart/form-data"]["schema"]
        self.assertEqual(set(request_fields["required"]), {"photo", "allergens"})
        self.assertEqual(set(request_fields["properties"]), {"photo", "barcode_photo", "barcode", "allergens"})
        self.assertEqual(set(operation["responses"]), {"200", "400", "415", "422", "500", "503"})
        self.assertEqual(set(schema["components"]["schemas"]["ScanResponse"]["required"]), SUCCESS_KEYS)

    async def test_catalog_text_and_two_photos(self):
        product = CatalogProduct(BARCODE, "Овсяный продукт", "https://images.openfoodfacts.org/product.jpg",
                                 "Состав: овёс, куркумин (Е 100), E100, Е-9999, сахар.")
        with (
            patch("backend.app.services.open_food_facts.find_product", return_value=product) as find,
            patch.object(ocr, "recognize_composition") as recognize,
            patch("backend.app.services.qwen.OllamaClient.chat", side_effect=ConnectionRefusedError()),
        ):
            status, result = await self.post(
                PHOTO_PART, ("barcode_photo", PHOTO, "barcode.png", "image/png"),
                _text("barcode", BARCODE), _text("allergens", "[]"),
            )
        find.assert_called_once_with(BARCODE)
        recognize.assert_not_called()
        self.assertEqual(status, 200)
        self.assertEqual(set(result), SUCCESS_KEYS)
        self.assertEqual((result["status"], result["catalog_status"], result["composition"]["source"]),
                         ("ok", "found", "catalog_text"))
        self.assertEqual(result["product"], {
            "barcode": BARCODE, "name": "Овсяный продукт", "image_url": "https://images.openfoodfacts.org/product.jpg",
        })
        self.assertEqual([item["code"] for item in result["additives"]], ["E100", "E9999"])
        self.assertEqual(result["additives"][0]["name_ru"], "куркумин")
        self.assertEqual(result["additives"][0]["source"]["entry_id"], "en:e100")
        self.assertEqual(result["additives"][1]["evidence"], "Е-9999")
        self.assertEqual(result["additives"][1]["description"], "Нет расшифровки в справочнике")
        self.assertIsNone(result["additives"][1]["source"])
        self.assertEqual(result["points_of_attention"], [])
        self.assertEqual(result["beneficial_components"][0]["name"], "клетчатка")
        self.assertEqual(result["vitamins_and_minerals"][0]["source"]["fdc_id"], 910001)
        profile = result["ingredient_profiles"][0]["profile"]
        self.assertEqual((profile["fdc_id"], profile["basis"]), (910001, "per_100g_ingredient"))
        self.assertEqual(profile["nutrients"][0], {"name": "Fiber, total dietary", "amount": 9.5, "unit": "G"})
        self.assertEqual(result["summary"]["source"], "template")

    async def test_not_found_with_traces_and_no_model_call(self):
        with (
            patch("backend.app.services.open_food_facts.find_product", return_value=None),
            patch.object(ocr, "recognize_composition", return_value="Состав: овёс. Возможны следы арахиса.") as recognize,
            patch("backend.app.services.qwen.OllamaClient.chat") as chat,
        ):
            status, result = await self.post(PHOTO_PART, _text("barcode", BARCODE), _text("allergens", '["арахис"]'))
        recognize.assert_called_once_with(PHOTO)
        chat.assert_not_called()
        self.assertEqual(status, 200)
        self.assertEqual((result["status"], result["catalog_status"], result["composition"]["source"]),
                         ("ok", "not_found", "uploaded_photo_ocr"))
        self.assertEqual(result["message"], "Товар пока не найден в каталоге")
        self.assertIsNone(result["product"])
        self.assertIsNone(result["summary"])
        self.assertEqual(result["beneficial_components"][0]["name"], "клетчатка")
        self.assertEqual(result["allergen_warnings"], [{
            "kind": "may_contain", "allergen": "арахис", "evidence": "Возможны следы арахиса.",
            "message": "Возможны следы арахиса",
        }])

    async def test_catalog_photo_and_confirmed_template_summary(self):
        photo_url = "https://images.openfoodfacts.org/ingredients.jpg"
        product = CatalogProduct(BARCODE, "Овсяный продукт", ingredients_image_url=photo_url)
        with (
            patch("backend.app.services.open_food_facts.find_product", return_value=product),
            patch("backend.app.services.open_food_facts.download_ingredients_photo", return_value=PHOTO) as download,
            patch.object(ocr, "recognize_composition", return_value="Состав: овёс.") as recognize,
            patch("backend.app.services.qwen.OllamaClient.chat",
                  side_effect=lambda facts, allowed: {"sentences": [allowed[-1]]}) as chat,
        ):
            status, result = await self.post(PHOTO_PART, _text("barcode", BARCODE), _text("allergens", "[]"))
        download.assert_called_once_with(photo_url)
        recognize.assert_called_once_with(PHOTO)
        chat.assert_not_called()
        self.assertEqual(status, 200)
        self.assertEqual(result["composition"]["source"], "catalog_photo_ocr")
        self.assertEqual(result["summary"], {
            "source": "template", "text": "По данным USDA, ингредиент «овёс» содержит клетчатку и магний.",
        })

    async def test_unreadable_and_technical_error_have_distinct_envelopes(self):
        with patch.object(ocr, "recognize_composition", return_value=None):
            status, result = await self.post(PHOTO_PART, _text("allergens", "[]"))
        self.assertEqual(status, 200)
        self.assertEqual(set(result), SUCCESS_KEYS)
        self.assertEqual((result["status"], result["catalog_status"], result["next_action"]),
                         ("unreadable_photo", "not_checked", "retake_ingredients_photo"))
        for key in ("product", "composition", "summary"):
            self.assertIsNone(result[key])
        for key in ("allergen_warnings", "additives", "ingredient_profiles",
                    "beneficial_components", "points_of_attention", "vitamins_and_minerals"):
            self.assertEqual(result[key], [])

        with patch.object(ocr, "recognize_composition", side_effect=ocr.OCRUnavailable):
            self.assert_scan_error(await self.post(PHOTO_PART, _text("allergens", "[]")),
                                   503, "technical_error", "ocr_unavailable", retryable=True)
        with (
            patch("backend.app.services.open_food_facts.find_product", side_effect=CatalogUnavailable),
            patch.object(ocr, "recognize_composition", return_value=None),
        ):
            self.assert_scan_error(await self.post(PHOTO_PART, _text("barcode", BARCODE), _text("allergens", "[]")),
                                   503, "technical_error", "catalog_unavailable", retryable=True)

    async def test_invalid_request_and_undecodable_photos(self):
        self.assert_scan_error(await self.request("POST", "/api/v1/scan", b"{}", "application/json"),
                               415, "invalid_request", "unsupported_media_type")
        self.assert_scan_error(await self.request("POST", "/api/v1/scan", b"broken", "multipart/form-data"),
                               400, "invalid_request", "invalid_multipart")
        self.assert_scan_error(await self.request(
            "POST", "/api/v1/scan", b"--broken\r\nContent-Disposition: form-data; name=\"allergens\"\r\n\r\n[]",
            "multipart/form-data; boundary=broken",
        ), 400, "invalid_request", "invalid_multipart")
        self.assert_scan_error(await self.post(PHOTO_PART), 422, "invalid_request", "missing_part")
        self.assert_scan_error(await self.post(PHOTO_PART, _text("allergens", '["арахис", 3]')),
                               422, "invalid_request", "invalid_allergens")
        self.assert_scan_error(await self.post(PHOTO_PART, _text("allergens", "[]"), _text("allergens", "[]")),
                               422, "invalid_request", "invalid_part")
        self.assert_scan_error(await self.post(PHOTO_PART, _text("allergens", "[]"), _text("barcode", "")),
                               422, "invalid_request", "invalid_barcode")
        with patch("backend.app.api.scan_routes._MAX_BODY_BYTES", 100):
            self.assert_scan_error(await self.post(PHOTO_PART, _text("allergens", "[]")),
                                   422, "invalid_request", "request_too_large")
        with patch("backend.app.services.open_food_facts.find_product") as find:
            self.assert_scan_error(await self.post(
                PHOTO_PART, ("barcode_photo", PHOTO[:9], "barcode.png", "image/png"),
                _text("barcode", BARCODE), _text("allergens", "[]"),
            ), 422, "invalid_request", "invalid_photo")
        find.assert_not_called()

    async def test_internal_failure_uses_contract_error(self):
        with (
            patch("backend.app.api.scan_routes.process_scan", side_effect=RuntimeError("private detail")),
            self.assertLogs("backend.app.api.scan_routes", level="ERROR"),
        ):
            response = await self.post(PHOTO_PART, _text("allergens", "[]"))
        self.assert_scan_error(response, 500, "technical_error", "internal_error")
        self.assertNotIn("private detail", str(response[1]))


@unittest.skipUnless(os.environ.get("SCANBITE_LIVE_OCR") == "1", "requires installed PaddleOCR models")
class ScanOCRHTTPTest(ScanHTTPCase):
    async def test_trace_on_russian_png(self):
        status, result = await self.post(PHOTO_PART, _text("allergens", '["арахис"]'))
        self.assertEqual(status, 200)
        self.assertEqual((result["status"], result["catalog_status"], result["composition"]["source"]),
                         ("ok", "not_checked", "uploaded_photo_ocr"))
        self.assertEqual(result["allergen_warnings"], [{
            "kind": "may_contain", "allergen": "арахис", "evidence": "Возможны следы арахиса.",
            "message": "Возможны следы арахиса",
        }])
        self.assertIsNone(result["summary"])

    async def test_trace_on_russian_png_with_catalog_miss(self):
        with patch("backend.app.services.open_food_facts.find_product", return_value=None):
            status, result = await self.post(PHOTO_PART, _text("barcode", BARCODE), _text("allergens", '["арахис"]'))
        self.assertEqual(status, 200)
        self.assertEqual((result["status"], result["catalog_status"], result["composition"]["source"]),
                         ("ok", "not_found", "uploaded_photo_ocr"))
        self.assertEqual(result["allergen_warnings"][0]["kind"], "may_contain")
        self.assertEqual(result["allergen_warnings"][0]["evidence"], "Возможны следы арахиса.")
        self.assertIsNone(result["summary"])

    async def test_russian_png_with_ollama_off_and_known_barcode(self):
        status, result = await self.post(PHOTO_PART, _text("barcode", "3017620422003"), _text("allergens", "[]"))
        self.assertEqual(status, 200)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["summary"]["source"], "template")
        print(f"3017620422003: {status} {result['catalog_status']} {result['composition']['source']} "
              f"{result['summary']['source']}", flush=True)

    async def test_blank_png(self):
        import cv2
        import numpy as np

        encoded, image = cv2.imencode(".png", np.full((280, 1120, 3), 255, dtype=np.uint8))
        self.assertTrue(encoded)
        status, result = await self.post(("photo", image.tobytes(), "blank.png", "image/png"), _text("allergens", "[]"))
        self.assertEqual(status, 200)
        self.assertEqual((result["status"], result["catalog_status"], result["next_action"]),
                         ("unreadable_photo", "not_checked", "retake_ingredients_photo"))
