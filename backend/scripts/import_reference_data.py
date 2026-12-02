"""Import one reference-data snapshot. Run as python -m backend.scripts.import_reference_data."""

import argparse
import csv
import hashlib
import io
import json
import math
import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile

from backend.app.db.repository import DEFAULT_DATABASE, normalize_additive_code, normalize_term


SCHEMA = Path(__file__).resolve().parents[1] / "app" / "db" / "schema.sql"
TAXONOMIES = ("ingredients", "additives", "allergens")
USDA_RELEASES = {"foundation_foods": "2026-10 v2", "sr_legacy": "2018-04"}
USDA_TYPES = {"foundation_foods": "foundation_food", "sr_legacy": "sr_legacy_food"}
USDA_FILES = ("food.csv", "nutrient.csv", "food_nutrient.csv")


class ImportErrorDetail(ValueError):
    pass


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _directory_digest(path: Path, files: tuple[str, ...]) -> str:
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(f"{name}:{_digest(path / name)}\n".encode())
    return digest.hexdigest()


@contextmanager
def _csv_rows(path: Path, filename: str, required: tuple[str, ...]) -> Iterator[csv.DictReader]:
    with _csv_stream(path, filename) as stream:
        rows = csv.DictReader(stream)
        if not set(required).issubset(rows.fieldnames or ()):
            raise ImportErrorDetail(f"{path}: {filename} requires columns {', '.join(required)}")
        yield rows


@contextmanager
def _csv_stream(path: Path, filename: str) -> Iterator[io.TextIOBase]:
    if path.is_dir():
        with (path / filename).open(encoding="utf-8-sig", newline="") as stream:
            yield stream
    else:
        with ZipFile(path) as archive:
            members = [item for item in archive.infolist() if PurePosixPath(item.filename).name == filename]
            if len(members) != 1:
                raise ImportErrorDetail(f"{path}: expected one copy of {filename}")
            with archive.open(members[0]) as raw, io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as stream:
                yield stream


def _taxonomy(path: Path, kind: str) -> dict:
    with (path / f"{kind}.full.json").open(encoding="utf-8-sig") as stream:
        records = json.load(stream)
    if not isinstance(records, dict):
        raise ImportErrorDetail(f"{kind}.full.json: expected an Open Food Facts taxonomy object")
    return records


def _display_name(off_id: str, entry: dict) -> str:
    names = entry["name"]
    return names.get("ru") or names.get("en") or next(iter(names.values()), off_id)


def _insert_taxonomy(db: sqlite3.Connection, path: Path) -> None:
    classes = {}
    if (path / "additives_classes.full.json").is_file():
        classes = _taxonomy(path, "additives_classes")

    for table in TAXONOMIES:
        aliases = f"{table[:-1]}_synonyms"
        for off_id, entry in _taxonomy(path, table).items():
            if ":" not in off_id or not isinstance(entry.get("name"), dict):
                raise ImportErrorDetail(f"{table}.full.json: invalid entry {off_id!r}")
            name = _display_name(off_id, entry)
            names = entry["name"]
            synonyms = entry.get("synonyms", {})
            terms = [term for lang in ("ru", "en", "xx") for term in synonyms.get(lang, ())]
            if table == "additives":
                code = normalize_additive_code(off_id.partition(":")[2])
                if code is None:
                    code = next((code for term in terms if (code := normalize_additive_code(term))), None)
                prefix, separator, label = name.partition(" - ")
                if separator and normalize_additive_code(prefix):
                    name = label
                functions = entry.get("additives_classes", {}).get("en", "")
                class_ids = (tag.strip() for tag in functions.split(",") if tag.strip())
                function = ", ".join(
                    _display_name(tag, classes[tag]) if tag in classes else tag.partition(":")[2].replace("-", " ")
                    for tag in class_ids
                ) or None
                db.execute("INSERT INTO additives (off_id, code, name, function) VALUES (?, ?, ?, ?)",
                           (off_id, code, name, function))
                russian = [names.get("ru", ""), *synonyms.get("ru", ())]
                for label in russian:
                    prefix, separator, suffix = label.partition(" - ")
                    localized = suffix if separator and normalize_additive_code(prefix) else label
                    if localized.strip() and not normalize_additive_code(localized):
                        db.execute(
                            "INSERT INTO additive_localizations (off_id, name_ru) VALUES (?, ?)",
                            (off_id, localized.strip()),
                        )
                        break
                terms += [normalized for term in terms if (normalized := normalize_additive_code(term))]
            else:
                db.execute(f"INSERT INTO {table} (off_id, name) VALUES (?, ?)", (off_id, name))

            terms.extend(names[lang] for lang in ("ru", "en", "xx") if lang in names)
            preferred = normalize_term(name)
            indexed = {normalize_term(term): term for term in terms if normalize_term(term)}
            if preferred:
                indexed[preferred] = name
            db.executemany(
                f"INSERT INTO {aliases} (off_id, term_key, term, is_preferred) VALUES (?, ?, ?, ?)",
                ((off_id, key, term, int(key == preferred)) for key, term in indexed.items()),
            )


def _insert_usda(db: sqlite3.Connection, path: Path, dataset: str) -> None:
    with _csv_rows(path, "food.csv", ("fdc_id", "data_type", "description")) as rows:
        foods = {
            int(row["fdc_id"]): row["description"]
            for row in rows if row["data_type"] == USDA_TYPES[dataset]
        }
    if not foods:
        raise ImportErrorDetail(f"{path}: no rows of type {USDA_TYPES[dataset]}")
    db.executemany("INSERT INTO usda_profiles VALUES (?, ?, ?)",
                   ((dataset, fdc_id, description) for fdc_id, description in foods.items()))

    with _csv_rows(path, "nutrient.csv", ("id", "name", "unit_name")) as rows:
        db.executemany("INSERT INTO usda_nutrients VALUES (?, ?, ?, ?)",
                       ((dataset, int(row["id"]), row["name"], row["unit_name"]) for row in rows))

    with _csv_rows(path, "food_nutrient.csv", ("id", "fdc_id", "nutrient_id", "amount")) as rows:
        db.executemany("INSERT INTO usda_nutrient_values VALUES (?, ?, ?, ?, ?, ?)",
                       _nutrient_values(dataset, rows, foods))


def _nutrient_values(dataset: str, rows: csv.DictReader, foods: dict[int, str]) -> Iterator[tuple]:
    for row in rows:
        fdc_id = int(row["fdc_id"])
        if fdc_id not in foods or not row["amount"].strip():
            continue
        amount = float(row["amount"])
        if not math.isfinite(amount):
            raise ImportErrorDetail(f"{dataset}: invalid amount for food_nutrient.id={row['id']}")
        derivation = (row.get("derivation_id") or "").strip()
        yield dataset, int(row["id"]), fdc_id, int(row["nutrient_id"]), amount, int(derivation) if derivation else None


def _insert_links(db: sqlite3.Connection, path: Path, off_sha: str, releases: dict[str, str]) -> None:
    columns = ("ingredient_id", "dataset", "fdc_id", "priority", "verified", "verified_by",
               "evidence", "off_sha", "dataset_version", "expected_description")
    with _csv_rows(path.parent, path.name, columns) as rows:
        for row in rows:
            verified = row["verified"].strip().casefold()
            if verified == "false":
                continue
            dataset, fdc_id = row["dataset"], int(row["fdc_id"])
            if (verified != "true" or row["off_sha"].lower() != off_sha
                    or row["dataset_version"] != releases.get(dataset)):
                raise ImportErrorDetail(f"{path}:{rows.line_num}: link must be verified for the imported versions")
            profile = db.execute("SELECT description FROM usda_profiles WHERE dataset = ? AND fdc_id = ?",
                                 (dataset, fdc_id)).fetchone()
            if not profile or profile[0] != row["expected_description"]:
                raise ImportErrorDetail(f"{path}:{rows.line_num}: FDC description does not match {dataset}/{fdc_id}")
            db.execute("INSERT INTO ingredient_usda_links VALUES (?, ?, ?, ?, ?, ?)",
                       (row["ingredient_id"], dataset, fdc_id, int(row["priority"]),
                        row["verified_by"], row["evidence"]))


def import_reference_data(manifest_path: Path, database: Path) -> tuple[str, dict[str, str]]:
    manifest_path = manifest_path.resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    scope = manifest["scope"]
    if scope not in ("production", "fixture"):
        raise ImportErrorDetail("Manifest scope must be production or fixture")
    if scope == "fixture" and database.resolve() == DEFAULT_DATABASE:
        raise ImportErrorDetail("Use a separate database for fixture data")

    off = manifest["open_food_facts"]
    off_sha = off["sha"].lower()
    if not re.fullmatch(r"[0-9a-f]{40}", off_sha):
        raise ImportErrorDetail("Open Food Facts requires the full 40-character commit SHA of the exported taxonomies")
    usda = manifest.get("usda", {})
    if set(usda) - USDA_RELEASES.keys():
        raise ImportErrorDetail("Unknown USDA dataset")
    releases = {name: data["version"] for name, data in usda.items()}
    if scope == "production":
        for dataset in usda:
            expected = USDA_RELEASES[dataset]
            if releases[dataset] != expected:
                raise ImportErrorDetail(f"{dataset}: expected {expected!r}, found {releases[dataset]!r}")

    base = manifest_path.parent
    off_path = base / off["path"]
    usda_paths = {name: base / usda[name]["path"] for name in usda}
    off_files = tuple(f"{kind}.full.json" for kind in TAXONOMIES)
    if (off_path / "additives_classes.full.json").is_file():
        off_files += ("additives_classes.full.json",)
    sources = [("open_food_facts", off_sha, off, _directory_digest(off_path, off_files))]
    for name, path in usda_paths.items():
        digest = _directory_digest(path, USDA_FILES) if path.is_dir() else _digest(path)
        sources.append((name, releases[name], usda[name], digest))

    for name, version, source, digest in sources:
        if not source["origin"].strip():
            raise ImportErrorDetail(f"{name} {version}: missing source origin")
        if "sha256" in source and source["sha256"].lower() != digest:
            raise ImportErrorDetail(f"{name} {version}: SHA-256 mismatch")

    with closing(sqlite3.connect(database)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA.read_text(encoding="utf-8"))
        if db.execute("SELECT 1 FROM reference_sources WHERE scope != ?", (scope,)).fetchone():
            raise ImportErrorDetail("Fixture and production data require separate databases")
        db.execute("DELETE FROM reference_sources")
        db.executemany("INSERT INTO reference_sources VALUES (?, ?, ?, ?, ?)",
                       ((name, version, source["origin"], digest, scope)
                        for name, version, source, digest in sources))
        _insert_taxonomy(db, off_path)
        for dataset, path in usda_paths.items():
            _insert_usda(db, path, dataset)
        if manifest.get("verified_links"):
            _insert_links(db, base / manifest["verified_links"], off_sha, releases)
    return off_sha, releases


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--db", type=Path, default=DEFAULT_DATABASE)
    args = parser.parse_args()
    try:
        off_sha, releases = import_reference_data(args.manifest, args.db)
    except (OSError, ValueError, KeyError, AttributeError, TypeError, BadZipFile, csv.Error, sqlite3.Error) as error:
        parser.exit(1, f"Import failed: {error}\n")
    print(f"Imported {args.db}: Open Food Facts {off_sha}, "
          f"Foundation Foods {releases.get('foundation_foods', 'not imported')}, SR Legacy {releases.get('sr_legacy', 'not imported')}")


if __name__ == "__main__":
    main()
