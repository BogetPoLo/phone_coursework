import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from backend.app.analysis import analyze_composition
from backend.app.db.repository import ReferenceRepository
from backend.app.services.qwen import MODEL, OllamaClient
from backend.scripts.import_reference_data import import_reference_data


FIXTURE = Path(__file__).parent / "fixtures/reference_data/manifest.json"
COMPOSITION = "Состав: овёс, сахар."
OVERVIEW = "В составе указаны следующие ингредиенты: «овёс» и «сахар»."
USDA_FACT = "По данным USDA, ингредиент «овёс» содержит клетчатку и магний."


class QwenSummaryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = cls.enterClassContext(TemporaryDirectory())
        database = Path(directory) / "reference.sqlite3"
        import_reference_data(FIXTURE, database)
        cls.repository = ReferenceRepository(database)

    def analyze(self, text=COMPOSITION, allergens=(), *, client):
        return analyze_composition(text, allergens, self.repository, source="uploaded_photo_ocr", qwen_client=client)

    def test_chat_request_and_confirmed_response(self):
        body = json.dumps({
            "done": True, "done_reason": "stop",
            "message": {"role": "assistant", "content": json.dumps({"sentences": [USDA_FACT]})},
        }).encode("utf-8")

        with patch("backend.app.services.qwen.HTTPConnection") as connect:
            connection = connect.return_value
            response = connection.getresponse.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = body
            result = self.analyze(client=OllamaClient(timeout=0.5))

        self.assertEqual(result["summary"], {"source": "qwen", "text": USDA_FACT})
        connect.assert_called_once_with("127.0.0.1", 11434, timeout=0.5)
        connection.close.assert_called_once()
        request = connection.request.call_args
        self.assertEqual(request.args, ("POST", "/api/chat"))
        payload = json.loads(request.kwargs["body"])
        self.assertEqual(payload["model"], MODEL)
        self.assertIs(payload["stream"], False)
        supplied = json.loads(payload["messages"][1]["content"])
        self.assertEqual(supplied["facts"], [fact for card in result["beneficial_components"] for fact in card["properties"]])
        self.assertEqual(supplied["allowed_sentences"], [USDA_FACT])
        profile = result["ingredient_profiles"][0]["profile"]
        self.assertEqual(profile["fdc_id"], 910001)
        self.assertEqual([(n["amount"], n["unit"]) for n in profile["nutrients"]],
                         [(9.5, "G"), (145.0, "MG"), (0.0, "MG")])

    def test_template_when_unavailable_or_timed_out(self):
        for error in (ConnectionRefusedError(), TimeoutError()):
            with self.subTest(error=type(error).__name__):
                client = Mock(spec=OllamaClient)
                client.chat.side_effect = error
                result = self.analyze(client=client)
                self.assertEqual(result["summary"], {"source": "template", "text": USDA_FACT})
                client.chat.assert_called_once()

    def test_no_usda_profile_returns_empty_blocks_without_contacting_ollama(self):
        client = Mock(spec=OllamaClient)
        result = self.analyze("Состав: сахар.", client=client)
        self.assertEqual(result["summary"], {
            "source": "template", "text": "Подтверждённых характеристик для пояснения недостаточно.",
        })
        self.assertEqual(result["ingredient_profiles"], [{"ingredient": "сахар", "profile": None}])
        for key in ("beneficial_components", "points_of_attention", "vitamins_and_minerals"):
            self.assertEqual(result[key], [])
        client.chat.assert_not_called()

    def test_template_when_response_contains_unapproved_content(self):
        for response in (
            None, {"text": USDA_FACT}, {"sentences": []}, {"sentences": [OVERVIEW]},
            {"sentences": [USDA_FACT, USDA_FACT, USDA_FACT]},
            {"sentences": ["По данным USDA, в ингредиенте «овёс» есть клетчатку и магний."]},
            {"sentences": ["Продукт безопасен для детей."]},
            {"sentences": ["Овёс содержит витамин B12 и 900 мг магния."]},
            {"sentences": [USDA_FACT], "recommendation": "Можно употреблять при аллергии."},
        ):
            with self.subTest(response=response):
                client = Mock(spec=OllamaClient)
                client.chat.return_value = response
                self.assertEqual(self.analyze(client=client)["summary"]["source"], "template")

    def test_template_when_chat_does_not_return_a_complete_json_response(self):
        for body in (b"not json", b'{"done":false}', b'{"done":true,"done_reason":"length"}'):
            with self.subTest(body=body):
                with patch("backend.app.services.qwen.HTTPConnection") as connect:
                    response = connect.return_value.getresponse.return_value.__enter__.return_value
                    response.status = 200
                    response.read.return_value = body
                    result = self.analyze(client=OllamaClient())
                    self.assertEqual(result["summary"]["source"], "template")

    def test_no_model_call_for_any_allergen_warning(self):
        for text, kind in (
            ("Состав: овёс, арахис.", "contains"),
            ("Состав: овёс. Предупреждение: может содержать следы арахиса.", "may_contain"),
            ("Состав: овёс, арахисовый крем.", "possible_match"),
        ):
            with self.subTest(kind=kind):
                client = Mock(spec=OllamaClient)
                result = self.analyze(text, ["арахис"], client=client)
                self.assertEqual([warning["kind"] for warning in result["allergen_warnings"]], [kind])
                self.assertIsNone(result["summary"])
                self.assertTrue(result["beneficial_components"])
                client.chat.assert_not_called()
