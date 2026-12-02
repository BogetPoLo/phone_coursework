import json
import os
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from backend.app.analysis.product_nutrition import ProductNutrition, from_off, from_ocr
from backend.app.analysis.composition_properties import composition_properties
from backend.app.services import ocr, open_food_facts
from backend.tests.test_scan_api import ScanHTTPCase, PHOTO_PART, _text


EXPECTED = 'На 100 г: 440 ккал, белки — 8 г, жиры — 19 г, углеводы — 60 г.'
PHOTO = Path(__file__).parent / 'fixtures/result-analysis/doshirak-kimchi.png'
ARTIFACTS = PHOTO.parent


class NutritionTest(unittest.TestCase):
    def test_off_normalized_units_zero_partial_and_invalid(self):
        n = from_off({'nutriments': {'energy-kcal_100g': 440, 'proteins_100g': 8, 'fat_100g': 19, 'carbohydrates_100g': 60}})
        self.assertEqual(composition_properties([], [], n)['text'], EXPECTED)
        n = from_off({'product_quantity_unit': 'ml', 'nutriments': {'fat_100g': 0, 'proteins_100g': '1,2', 'energy-kcal_100g': float('nan'), 'carbohydrates_100g': -1}})
        self.assertEqual(n.text(), 'На 100 мл: белки — 1,2 г, жиры — 0 г')
        n = from_off({'serving_size': '30 г', 'nutriments': {'fat_serving': 2, 'proteins_100g': True}})
        self.assertEqual(n.text(), 'На порцию (30 г): жиры — 2 г')
        self.assertIsNone(from_off({'nutriments': {'fat_100g': 'неизвестно'}}))

    def test_ocr_inline_partial_units_basis_and_no_guessing(self):
        cells = [('Пищевая ценность на 100 мл', 0, 0, 300, 10),
                 ('Белки 2,5 г', 0, 20, 200, 30), ('Жиры ??? г', 0, 40, 200, 50)]
        self.assertEqual(from_ocr(cells).text(), 'На 100 мл: белки — 2,5 г')
        cells[0] = ('Пищевая ценность на порцию (30 г)', 0, 0, 300, 10)
        self.assertEqual(from_ocr(cells).text(), 'На порцию (30 г): белки — 2,5 г')
        self.assertIsNone(from_ocr(cells[1:]))
        self.assertIsNone(from_ocr([('Пищевая ценность', 0, 0, 300, 10), *cells[1:]]))
        self.assertIsNone(from_ocr([*cells, ('На 100 г', 0, 60, 300, 70)]))

    def test_horizontal_column_mapping_not_order_and_unreadable_value(self):
        cells = [('Пищевая ценность на 100 г', 0, 0, 400, 10),
                 ('Углеводы', 0, 20, 80, 30), ('Белки', 100, 20, 180, 30),
                 ('Жиры', 200, 20, 280, 30), ('Калорийность', 300, 20, 400, 30),
                 ('60 г', 10, 40, 70, 50), ('8 г', 110, 40, 170, 50),
                 ('? г', 210, 40, 270, 50), ('440 ккал', 310, 40, 390, 50)]
        self.assertEqual(from_ocr(cells).text(), 'На 100 г: 440 ккал, белки — 8 г, углеводы — 60 г')

    def test_usda_facts_stay_attributed_and_deduplicate(self):
        fact = {'name': 'клетчатка', 'ingredient': 'овёс', 'amount': 10, 'unit': 'г'}
        result = composition_properties([{'properties': [fact, fact]}], [], ProductNutrition('На 100 г', (('protein', 8, 'г'),), 'open_food_facts'))
        self.assertEqual(result['text'], 'На 100 г: белки — 8 г. По справочным данным USDA подтверждены клетчатка (ингредиенты: овёс).')

    def test_energy_units_portion_priority_and_damaged_digits(self):
        n = from_off({'nutrition_data_per': 'serving', 'serving_size': '30 г', 'nutriments': {'fat_serving': 2, 'fat_100g': 6.7, 'energy-kj_serving': 100}})
        self.assertEqual(n.text(), 'На порцию (30 г): 100 кДж, жиры — 2 г')
        cells = [('Пищевая ценность на 100 г', 0, 0, 400, 10),
                 ('Энергетическая ценность 440 ккал/1840 кДж', 0, 20, 400, 30),
                 ('Жиры -19 г', 0, 40, 200, 50), ('Белки 8? г', 0, 60, 200, 70)]
        self.assertEqual(from_ocr(cells).text(), 'На 100 г: 440 ккал')
        cells[1] = ('Энергетическая ценность 1840 кДж', 0, 20, 400, 30)
        self.assertEqual(from_ocr(cells).text(), 'На 100 г: 1840 кДж')


class NutritionHTTPTest(ScanHTTPCase):
    async def test_off_json_through_http_preserves_barcode_additives_and_allergens(self):
        payload = {'status': 1, 'product': {'ingredients_text_ru': 'Состав: арахис, куркумин (E100).', 'nutriments': {'energy-kcal_100g': 440, 'proteins_100g': 8, 'fat_100g': 19, 'carbohydrates_100g': 60}}}
        with (patch.object(open_food_facts, '_open', return_value=BytesIO(json.dumps(payload).encode())) as request,
              patch.object(ocr, 'recognize_composition') as composition,
              patch.object(ocr, 'recognize_nutrition') as nutrition,
              patch('backend.app.services.qwen.OllamaClient.chat') as qwen):
            status, result = await self.post(PHOTO_PART, _text('barcode', '0012345'), _text('allergens', '["арахис"]'))
        self.assertEqual(status, 200)
        self.assertIn('/0012345.json?', request.call_args.args[0])
        self.assertIn('nutriments', request.call_args.args[0])
        self.assertEqual(result['properties'], {'source': 'template', 'text': EXPECTED})
        self.assertEqual(result['allergen_warnings'][0]['kind'], 'contains')
        self.assertEqual(result['additives'][0]['code'], 'E100')
        composition.assert_not_called(); nutrition.assert_not_called(); qwen.assert_not_called()
        self.assertIsNone(result['summary'])


@unittest.skipUnless(os.environ.get('SCANBITE_LIVE_OCR') == '1', 'Set SCANBITE_LIVE_OCR=1')
class NutritionRealOCRTest(ScanHTTPCase):
    async def test_kimchi_real_paddle_http(self):
        # Actual production reference, read-only; never import synthetic records into it.
        database = Path(__file__).parents[1] / 'data/scanbite.sqlite3'
        with (patch.dict(os.environ, {'SCANBITE_DB_PATH': str(database.resolve())}),
              patch('backend.app.analysis.product_nutrition.from_ocr', wraps=from_ocr) as parse):
            status, result = await self.post(('photo', PHOTO.read_bytes(), PHOTO.name, 'image/png'), _text('allergens', '[]'))
        (ARTIFACTS / 'kimchi-nutrition-ocr.json').write_text(json.dumps([call.args[0] for call in parse.call_args_list], ensure_ascii=False, indent=2)+'\n')
        (ARTIFACTS / 'after-kimchi-nutrition.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
        self.assertEqual(status, 200)
        self.assertEqual(result['properties']['text'], EXPECTED)
        self.assertEqual(result['properties']['source'], 'template')
        self.assertTrue({'E536','E501(i)','E412','E452(i)','E621'} <= {a['code'] for a in result['additives']})
        self.assertNotIn('ЦЕННОСТЬ', result['composition']['text'])
        print('REAL PADDLE POST', status, result['properties'], flush=True)


@unittest.skipUnless(os.environ.get('SCANBITE_LIVE_OFF') == '1', 'Set SCANBITE_LIVE_OFF=1')
class NutritionLiveOFFTest(ScanHTTPCase):
    async def test_real_off_product(self):
        import cv2
        import numpy as np
        ok, photo = cv2.imencode('.png', np.full((280, 1120, 3), 255, dtype=np.uint8))
        self.assertTrue(ok)
        status, result = await self.post(('photo', photo.tobytes(), 'blank.png', 'image/png'), _text('barcode', '3017620422003'), _text('allergens', '[]'))
        (ARTIFACTS / 'off-nutrition-live.json').write_text(json.dumps({'http_status': status, 'barcode': '3017620422003', 'response': result}, ensure_ascii=False, indent=2)+'\n')
        if status == 503 and result['error']['code'] == 'catalog_unavailable':
            self.skipTest('Real OFF unavailable from environment; see off-nutrition-live.json')
        self.assertEqual(status, 200)
        self.assertEqual(result['catalog_status'], 'found')
        self.assertTrue(result['properties']['text'].startswith('На 100 г:'))
        self.assertIn('ккал', result['properties']['text'])
        self.assertIsInstance(result['additives'], list)
        print('REAL OFF POST', status, result['properties'], flush=True)
