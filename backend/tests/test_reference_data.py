import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

from backend.app.analysis import analyze_composition
from backend.app.db.repository import ReferenceRepository
from backend.scripts.import_reference_data import ImportErrorDetail, import_reference_data


FIXTURE = Path(__file__).parent / "fixtures/reference_data"


class ReferenceDataTest(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.database = self.work / "reference.sqlite3"

    def manifest(self):
        manifest = json.loads((FIXTURE / "manifest.json").read_text())
        sources = [manifest["open_food_facts"], *manifest["usda"].values()]
        for source in sources:
            source["path"] = str((FIXTURE / source["path"]).resolve())
        manifest["verified_links"] = str((FIXTURE / manifest["verified_links"]).resolve())
        return manifest

    def write_manifest(self, manifest):
        path = self.work / "manifest.json"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        return path

    def snapshot(self):
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            return tuple(db.iterdump())

    def test_repeat_import_and_lookup(self):
        import_reference_data(FIXTURE / "manifest.json", self.database)
        before = self.snapshot()
        import_reference_data(FIXTURE / "manifest.json", self.database)
        self.assertEqual(self.snapshot(), before)

        repository = ReferenceRepository(self.database)
        oat = repository.find_ingredient("  ОВСЯНОЕ   ЗЕРНО ")
        self.assertEqual(oat, repository.find_ingredient("овес"))
        self.assertEqual(oat.off_id, "en:oat")
        profile = repository.find_ingredient_profile(oat.off_id)
        self.assertEqual((profile.fdc_id, profile.dataset, profile.dataset_version, profile.basis),
                         (910001, "foundation_foods", "fixture-foundation-01", "per_100g_ingredient"))
        self.assertEqual(profile.source, "fixture:synthetic USDA Foundation Foods")
        self.assertEqual([(n.amount, n.unit) for n in profile.nutrients], [(9.5, "G"), (145.0, "MG"), (0.0, "MG")])
        self.assertEqual((profile.nutrients[0].record_id, profile.nutrients[0].derivation_id), (10001, 1))
        self.assertIsNone(repository.find_ingredient_profile("en:sugar"))
        self.assertIsNone(repository.find_ingredient("отсутствует"))

        curcumin = repository.find_additive("куркумин")
        self.assertEqual((curcumin.code, curcumin.function), ("E100", "краситель"))
        self.assertEqual(curcumin.name_ru, "куркумин")
        for term in ("Е 100", "E-100", "E100"):
            self.assertEqual(repository.find_additive(term), curcumin)
        self.assertEqual(repository.find_additive("Е-160а").code, "E160A")
        self.assertIsNone(repository.find_additive("E9999"))
        self.assertEqual(repository.find_allergens("арахиса")[0].off_id, "en:peanuts")
        self.assertIn("земляной орех", repository.allergen_terms("en:peanuts"))

    def test_additive_without_e_code_has_localized_card(self):
        manifest = self.manifest()
        off = self.work / "off"
        shutil.copytree(manifest["open_food_facts"]["path"], off)
        manifest["open_food_facts"]["path"] = str(off)
        additions = {
            "additives.full.json": ("en:fixture-stabiliser", {
                "name": {"en": "fixture stabiliser", "ru": "тестовый стабилизатор"},
                "additives_classes": {"en": "en:stabiliser"},
            }),
            "additives_classes.full.json": ("en:stabiliser", {"name": {"ru": "стабилизатор"}}),
        }
        for filename, (entry, value) in additions.items():
            path = off / filename
            content = json.loads(path.read_text(encoding="utf-8"))
            content[entry] = value
            path.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
        import_reference_data(self.write_manifest(manifest), self.database)
        result = analyze_composition("Состав: тестовый стабилизатор.", [],
                                     ReferenceRepository(self.database), source="uploaded_photo_ocr")
        self.assertEqual(len(result["additives"]), 1)
        card = result["additives"][0]
        self.assertIsNone(card["code"])
        self.assertEqual(card["name_ru"], "тестовый стабилизатор")
        self.assertEqual(card["function"], "стабилизатор")
        self.assertIn("Назначение по справочнику: стабилизатор.", card["description"])
        self.assertEqual(card["source"]["entry_id"], "en:fixture-stabiliser")
        self.assertEqual(result["points_of_attention"], [])

    def test_previous_snapshot_without_localizations_remains_readable(self):
        import_reference_data(FIXTURE / "manifest.json", self.database)
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("DROP TABLE additive_localizations")
        result = ReferenceRepository(self.database).find_additive("E100")
        self.assertEqual((result.code, result.name, result.name_ru), ("E100", "куркумин", None))
        self.assertEqual(result.source_version, "0000000000000000000000000000000000000001")

    def test_usda_archive_with_nested_files(self):
        manifest = self.manifest()
        archive = self.work / "foundation.zip"
        with ZipFile(archive, "w") as zip_file:
            for csv_file in (FIXTURE / "foundation").glob("*.csv"):
                zip_file.write(csv_file, arcname=f"foundation/{csv_file.name}")
        manifest["usda"]["foundation_foods"]["path"] = str(archive)
        import_reference_data(self.write_manifest(manifest), self.database)
        self.assertEqual(ReferenceRepository(self.database).find_ingredient_profile("en:oat").fdc_id, 910001)

    def test_invalid_link_rolls_back_previous_snapshot(self):
        import_reference_data(FIXTURE / "manifest.json", self.database)
        before = self.snapshot()
        manifest = self.manifest()
        links = self.work / "links.csv"
        source = (FIXTURE / "verified_links.csv").read_text(encoding="utf-8")
        links.write_text(source.replace('"Fixture oats, whole"', '"Incorrect description"'), encoding="utf-8")
        manifest["verified_links"] = str(links)
        with self.assertRaisesRegex(ImportErrorDetail, "FDC description does not match"):
            import_reference_data(self.write_manifest(manifest), self.database)
        self.assertEqual(self.snapshot(), before)

    def test_production_rejects_unpinned_usda_release(self):
        manifest = self.manifest()
        manifest["scope"] = "production"
        manifest["usda"]["foundation_foods"]["version"] = "2026-10"
        manifest["usda"]["sr_legacy"]["version"] = "2018-04"
        with self.assertRaisesRegex(ImportErrorDetail, "expected '2026-10 v2', found '2026-10'"):
            import_reference_data(self.write_manifest(manifest), self.database)
        self.assertFalse(self.database.exists())
