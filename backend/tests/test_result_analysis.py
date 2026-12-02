import json
import os
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from backend.app.analysis import analyze_composition
from backend.app.db.repository import ReferenceRepository
from backend.app.services import ocr
from backend.app.services.qwen import OllamaClient
from backend.scripts.import_reference_data import import_reference_data
from backend.tests.test_scan_api import ScanHTTPCase, _text


ROOT = Path(__file__).resolve().parents[2]
SUBSET = ROOT / 'backend/data/off-label-subset/manifest.json'
FIXTURE = ROOT / 'backend/tests/fixtures/reference_data/manifest.json'
PHOTOS = ROOT / 'backend/tests/fixtures/result-analysis'


class ResultAnalysisTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.database = Path(directory) / 'reference.sqlite3'
        import_reference_data(FIXTURE, self.database)
        self.repository = ReferenceRepository(self.database)
        self.client = Mock(spec=OllamaClient)
        self.client.chat.side_effect = ConnectionRefusedError()

    def analyze(self, text, allergens=()):
        return analyze_composition(text, allergens, self.repository,
                                   source='uploaded_photo_ocr', qwen_client=self.client)

    def test_synonyms_group_properties_without_repeating_ingredients(self):
        result = self.analyze('Состав: овёс, овсяное зерно, овес, картофель.')
        self.assertEqual(len(result['beneficial_components']), 1)
        card = result['beneficial_components'][0]
        self.assertEqual(card['explanation'], 'овёс — клетчатка, магний')
        self.assertEqual(len(card['properties']), 2)
        self.assertEqual(result['points_of_attention'], [])
        self.assertNotIn('картофель', result['summary']['text'])
        self.assertEqual(result['properties'], {
            'source': 'template',
            'text': 'По справочным данным USDA подтверждены клетчатка (ингредиенты: овёс); магний (ингредиенты: овёс).',
        })

    def test_verified_profile_protein_and_saturated_fat_have_sources(self):
        with sqlite3.connect(self.database) as db:
            db.execute("INSERT INTO ingredients(off_id,name) VALUES ('en:fixture-eggs','яйца')")
            db.execute("INSERT INTO ingredient_synonyms VALUES ('en:fixture-eggs','яйца','яйца',1)")
            db.execute("INSERT INTO ingredient_usda_links VALUES ('en:fixture-eggs','foundation_foods',910001,1,'QA','Synthetic eggs profile for component regression')")
            db.execute("INSERT INTO usda_nutrients VALUES ('foundation_foods',1003,'Protein','G')")
            db.execute("INSERT INTO usda_nutrients VALUES ('foundation_foods',1258,'Fatty acids, total saturated','G')")
            db.execute("INSERT INTO usda_nutrient_values VALUES ('foundation_foods',11001,910001,1003,12,1)")
            db.execute("INSERT INTO usda_nutrient_values VALUES ('foundation_foods',11002,910001,1258,3,1)")
        result = self.analyze('Состав: яйца, яйца.')
        self.assertEqual(len(result['beneficial_components']), 1)
        self.assertEqual(result['beneficial_components'][0]['properties'][0]['name'], 'белок')
        point, = result['points_of_attention']
        self.assertEqual(point['ingredient'], 'яйца')
        self.assertIn('насыщенные жиры — 3 G на 100 г ингредиента', point['explanation'])
        self.assertEqual(point['properties'][0]['source']['fdc_id'], 910001)
        self.assertNotIn('высок', json.dumps(result, ensure_ascii=False))
        self.assertIn('белок (ингредиенты: яйца)', result['properties']['text'])
        self.assertIn('насыщенные жиры 3 G на 100 г ингредиента', result['properties']['text'])

    def test_properties_no_facts_and_allergen_warning(self):
        result = self.analyze('Состав: вода, соль.')
        self.assertEqual(result['properties']['text'], 'Подтверждённых данных для сводки состава нет.')
        result = self.analyze('Состав: овёс, арахис.', ('арахис',))
        self.assertIsNone(result['summary'])
        self.assertIn('клетчатка', result['properties']['text'])
        self.client.chat.assert_not_called()

    def test_group_and_specific_subtype_are_not_interchangeable(self):
        db = self.database.parent / 'off.sqlite3'
        import_reference_data(SUBSET, db)
        self.repository = ReferenceRepository(db)
        result = self.analyze('Состав: E452, E452i, E452(i).')
        self.assertEqual([(a['code'], a['name']) for a in result['additives']],
                         [('E452', 'Полифосфаты'), ('E452(i)', 'Sodium polyphosphate')])

    def test_name_and_code_variants_nested_multiple_codes_and_ambiguous_digits(self):
        import_reference_data(SUBSET, Path(self.database.parent) / 'off.sqlite3')
        self.repository = ReferenceRepository(Path(self.database.parent) / 'off.sqlite3')
        result = self.analyze('Состав: куркумины (Е 100), E-100, E100, стабилизаторы (Е501і, Е412, E452i), E536, глутамат натрия, E621, Е-9999, Е5з6, E4I2.')
        self.assertEqual([a['code'] for a in result['additives']],
                         ['E100', 'E501(i)', 'E412', 'E452(i)', 'E536', 'E621', 'E9999'])
        self.assertEqual(result['additives'][-1]['description'], 'Нет расшифровки в справочнике')
        self.assertEqual(result['points_of_attention'], [])

    def test_real_ocr_lines_start_at_composition_and_skip_marketing(self):
        lines = ['ПИЩЕВАЯ ЦЕННОСТЬ', '8 г белка', 'Состав Лапша: мука, соль',
                 '(агент Е536), стабилизаторы (Е501і, Е412, Е452і).',
                 'Эффективность Кимчи: витамины, кальций.']
        text = ocr.extract_composition(lines)
        self.assertTrue(text.startswith('Состав Лапша:'))
        self.assertNotIn('ЦЕННОСТЬ', text)
        self.assertNotIn('витамины', text)


@unittest.skipUnless(os.environ.get('SCANBITE_LIVE_OCR') == '1', 'Set SCANBITE_LIVE_OCR=1')
class RealAdditivesHTTPTest(ScanHTTPCase):
    @classmethod
    def setUpClass(cls):
        directory = cls.enterClassContext(TemporaryDirectory())
        db = Path(directory) / 'reference.sqlite3'
        import_reference_data(SUBSET, db)
        cls.enterClassContext(patch.dict(os.environ, {'SCANBITE_DB_PATH': str(db)}))

    async def test_real_package_and_control_with_paddle(self):
        for filename in ('doshirak-kimchi.png', 'additives-control.png'):
            status, result = await self.post(
                ('photo', (PHOTOS / filename).read_bytes(), filename, 'image/png'), _text('allergens', '[]'))
            self.assertEqual(status, 200)
            codes = {a['code'] for a in result['additives']}
            self.assertTrue({'E536', 'E501(i)', 'E412', 'E452(i)', 'E621'} <= codes)
            self.assertEqual(result['summary']['source'], 'template')
            print(filename, status, sorted(codes), flush=True)
