import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from backend.app.analysis import analyze_composition
from backend.app.analysis.composition import parse_composition
from backend.app.analysis.ingredient_profiles import find_ingredient_characteristics, result_nutrients
from backend.app.db.repository import ReferenceRepository
from backend.app.services.qwen import OllamaClient
from backend.scripts.import_reference_data import import_reference_data


FIXTURE = Path(__file__).parent / "fixtures/reference_data/manifest.json"


class IngredientAnalysisTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = cls.enterClassContext(TemporaryDirectory())
        database = Path(directory) / "reference.sqlite3"
        import_reference_data(FIXTURE, database)
        cls.repository = ReferenceRepository(database)

    def analyze(self, text, *allergens):
        client = Mock(spec=OllamaClient)
        client.chat.side_effect = ConnectionRefusedError()
        return analyze_composition(text, allergens, self.repository, source="uploaded_photo_ocr", qwen_client=client)

    def test_nested_ingredients_and_original_allergen_evidence(self):
        text = "Состав: начинка (сахар 1,5%, крем (сухое молоко, овёс)), вода."
        result = self.analyze(text, "молоко", "арахис")
        self.assertEqual(result["composition"], {
            "source": "uploaded_photo_ocr",
            "text": text,
            "ingredients": [
                {"name": "начинка", "children": [
                    {"name": "сахар", "children": []},
                    {"name": "крем", "children": [
                        {"name": "сухое молоко", "children": []},
                        {"name": "овёс", "children": []},
                    ]},
                ]},
                {"name": "вода", "children": []},
            ],
        })
        self.assertEqual(result["allergen_warnings"], [{
            "kind": "contains", "allergen": "молоко", "evidence": "сухое молоко",
            "message": "Содержит молоко",
        }])

    def test_trace_list_does_not_become_ingredients(self):
        result = self.analyze("Состав\nовёс, сахар. Может содержать следы арахиса, молока.", "арахис", "молоко")
        self.assertEqual([item["name"] for item in result["composition"]["ingredients"]], ["овёс", "сахар"])
        warnings = result["allergen_warnings"]
        self.assertEqual([(item["allergen"], item["kind"]) for item in warnings],
                         [("арахис", "may_contain"), ("молоко", "may_contain")])
        self.assertEqual(warnings[0]["evidence"], "Может содержать следы арахиса, молока.")
        self.assertEqual(warnings[0]["message"], "Возможны следы арахиса")

    def test_prefixed_trace_warning_after_negation(self):
        evidence = "Предупреждение: может содержать следы арахиса."
        result = self.analyze(f"Состав: овёс. Без арахиса. {evidence}", "арахис")
        self.assertEqual(result["composition"]["ingredients"], [{"name": "овёс", "children": []}])
        self.assertEqual(result["allergen_warnings"], [{
            "kind": "may_contain", "allergen": "арахис", "evidence": evidence,
            "message": "Возможны следы арахиса",
        }])

    def test_direct_peanut_ingredient(self):
        result = self.analyze("Состав: овёс, арахис.", "арахис")
        self.assertEqual(result["allergen_warnings"], [{
            "kind": "contains", "allergen": "арахис", "evidence": "арахис",
            "message": "Содержит арахис",
        }])

    def test_qa_android_04_01_preserves_uncertain_ocr_peanut_match(self):
        token = "арахiс"  # The recognizer returned Latin i on the QA label.
        text = f"Состав: овёс, {token}."
        result = self.analyze(text, "арахис")
        self.assertEqual(result["composition"]["text"], text)
        self.assertEqual(result["allergen_warnings"], [{
            "kind": "possible_match", "allergen": "арахис", "evidence": token,
            "message": "Возможное совпадение. Проверьте упаковку",
        }])
        self.assertIsNone(result["summary"])

    def test_peanut_in_negative_or_unrelated_text_does_not_warn(self):
        for text in ("Состав: овёс. Без арахиса.", "Состав: овёс, рис.", "Состав: овёс, aрахiс."):
            with self.subTest(text=text):
                self.assertEqual(self.analyze(text, "арахис")["allergen_warnings"], [])

    def test_negation_is_scoped_to_its_phrase(self):
        warning = {
            "kind": "may_contain", "allergen": "арахис", "evidence": "Может содержать следы арахиса.",
            "message": "Возможны следы арахиса",
        }
        result = self.analyze("Состав: сахар. Без арахиса, молока.\nМожет содержать следы арахиса.", "арахис", "молоко")
        self.assertEqual(result["allergen_warnings"], [warning])
        result = self.analyze("Состав: крем без арахиса (молоко, сахар).", "арахис", "молоко")
        self.assertEqual([(entry["kind"], entry["allergen"], entry["evidence"]) for entry in result["allergen_warnings"]],
                         [("contains", "молоко", "молоко")])
        result = self.analyze("Состав: сахар. Не содержит арахиса, но может содержать следы арахиса.", "арахис")
        self.assertEqual(result["allergen_warnings"], [warning | {"evidence": "может содержать следы арахиса."}])
        result = self.analyze("Состав: сахар. Возможны следы молока, без арахиса.", "арахис", "молоко")
        self.assertEqual(result["allergen_warnings"], [{
            "kind": "may_contain", "allergen": "молоко", "evidence": "Возможны следы молока",
            "message": "Возможны следы молока",
        }])

    def test_synonyms_and_inflections_differ_from_uncertain_matches(self):
        result = self.analyze("Состав: земляного ореха, арахисовый крем, молочный шоколад, арахиз.", "арахис", "молоко")
        self.assertEqual(
            {(item["kind"], item["allergen"], item["evidence"]) for item in result["allergen_warnings"]},
            {("contains", "арахис", "земляного ореха"), ("possible_match", "арахис", "арахисовый крем"),
             ("possible_match", "молоко", "молочный шоколад"), ("possible_match", "арахис", "арахиз")},
        )
        result = self.analyze("Состав: семена кунжута, мука с кунжутом. Возможны следы кунжута.", "кунжут")
        self.assertEqual([item["kind"] for item in result["allergen_warnings"]], ["contains", "contains", "may_contain"])

    def test_additives_by_name_codes_and_original_unknown_spelling(self):
        result = self.analyze("Состав: краситель: куркумин.")
        self.assertEqual(result["additives"], [{
            "status": "known", "code": "E100", "name": "куркумин", "function": "краситель",
            "evidence": "краситель: куркумин", "name_ru": "куркумин",
            "description": "«куркумин» — пищевая добавка. Назначение по справочнику: краситель.",
            "source": {
                "kind": "open_food_facts", "entry_id": "en:e100",
                "version": "0000000000000000000000000000000000000001",
                "origin": "fixture:synthetic Open Food Facts full taxonomy exports",
            },
        }])
        self.assertEqual(result["points_of_attention"], [])
        result = self.analyze("Состав: Е 100, E-100, E100, куркумин (Е 100), Е 160а, E160A, Е-9999, E9999.")
        self.assertEqual([(item["status"], item["code"], item["evidence"]) for item in result["additives"]], [
            ("known", "E100", "куркумин (Е 100)"),
            ("known", "E160A", "Е 160а"),
            ("unknown_code", "E9999", "Е-9999"),
        ])
        self.assertEqual(result["additives"][-1]["description"], "Нет расшифровки в справочнике")
        self.assertIsNone(result["additives"][-1]["source"])
        self.assertIn({"name": "куркумин", "children": []}, result["composition"]["ingredients"])

    def test_e_code_variants_and_ocr_line_breaks(self):
        result = self.analyze("Состав: E330, Е330, E 330, E-330, E160a, 330 г.")
        self.assertEqual([(entry["code"], entry["status"]) for entry in result["additives"]],
                         [("E330", "unknown_code"), ("E160A", "known")])
        result = self.analyze("Состав: вода, E\n330, E-\n330, Е\r\n160а, 330 г.")
        self.assertEqual([(entry["code"], entry["status"], entry["evidence"]) for entry in result["additives"]],
                         [("E330", "unknown_code", "E\n330"), ("E160A", "known", "Е\r\n160а")])
        self.assertEqual(self.analyze("Состав: вода, 330 г.")["additives"], [])

    def test_only_verified_profiles_with_original_units_and_provenance(self):
        text = "Состав: овсяное зерно, сахар, вода."
        result = self.analyze(text)
        oat, sugar, water = result["ingredient_profiles"]
        self.assertEqual((sugar, water), ({"ingredient": "сахар", "profile": None}, {"ingredient": "вода", "profile": None}))
        self.assertEqual(oat["ingredient"], "овсяное зерно")
        self.assertEqual(oat["profile"], {
            "fdc_id": 910001, "dataset": "foundation_foods", "dataset_version": "fixture-foundation-01",
            "basis": "per_100g_ingredient", "nutrients": [
                {"name": "Fiber, total dietary", "amount": 9.5, "unit": "G"},
                {"name": "Magnesium, Mg", "amount": 145.0, "unit": "MG"},
                {"name": "Thiamin", "amount": 0.0, "unit": "MG"},
            ],
        })
        details = find_ingredient_characteristics(parse_composition(text), self.repository)[0]
        self.assertEqual(details.profile.source, "fixture:synthetic USDA Foundation Foods")

        common = {
            "ingredient": "овсяное зерно",
            "basis": "per_100g_ingredient", "basis_label": "на 100 г ингредиента",
            "source": {"kind": "usda", "dataset": "foundation_foods", "dataset_version": "fixture-foundation-01",
                       "fdc_id": 910001, "origin": "fixture:synthetic USDA Foundation Foods"},
        }
        self.assertEqual(result["beneficial_components"][0]["properties"], [
            common | {"name": "клетчатка", "amount": 9.5, "unit": "G"},
            common | {"name": "магний", "amount": 145.0, "unit": "MG"},
        ])
        self.assertEqual(result["vitamins_and_minerals"], [common | {"name": "магний", "amount": 145.0, "unit": "MG"}])
        self.assertEqual(result["points_of_attention"], [])

    def test_positive_vitamin_is_shown_with_ingredient_and_basis(self):
        card = find_ingredient_characteristics(parse_composition("Состав: овёс."), self.repository)[0]
        thiamin = replace(card.profile.nutrients[2], amount=0.4)
        profile_with_b1 = replace(card.profile, nutrients=(thiamin,))
        beneficial, vitamins = result_nutrients([replace(card, profile=profile_with_b1)])
        self.assertEqual(beneficial, [])
        self.assertEqual(vitamins[0]["name"], "витамин B1")
        self.assertEqual((vitamins[0]["ingredient"], vitamins[0]["amount"], vitamins[0]["unit"]), ("овёс", 0.4, "MG"))
        self.assertEqual(vitamins[0]["basis_label"], "на 100 г ингредиента")
