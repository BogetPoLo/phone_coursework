import re
import sqlite3
import unicodedata
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path


DEFAULT_DATABASE = Path(__file__).resolve().parents[2] / "data" / "scanbite.sqlite3"


class ReferenceUnavailable(Exception):
    """The configured reference snapshot cannot resolve additives."""

_CODE = re.compile(r"[EЕ]\s*-?\s*([0-9]{3,4})\s*([A-ZАВСЕІ]{0,3})(?:\s*\(\s*([IVX]+)\s*\))?")
_CODE_SUFFIXES = str.maketrans("АВСЕ", "ABCE")


def normalize_term(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")
    return " ".join(normalized.split())


def normalize_additive_code(value: str) -> str | None:
    match = _CODE.fullmatch(unicodedata.normalize("NFKC", value).strip().upper())
    if match is None:
        return None
    suffix = match[2].translate(_CODE_SUFFIXES).replace("І", "I")
    if suffix and set(suffix) <= set("IVX"):
        return f"E{match[1]}({suffix.lower()})"
    if len(suffix) > 1:
        return None
    code = f"E{match[1]}{suffix}"
    return f"{code}({match[3].lower()})" if match[3] else code


@dataclass(frozen=True, slots=True)
class Ingredient:
    off_id: str
    name: str


@dataclass(frozen=True, slots=True)
class Additive:
    off_id: str
    code: str | None
    name: str
    function: str | None
    source_version: str
    source_origin: str
    name_ru: str | None = None


@dataclass(frozen=True, slots=True)
class Allergen:
    off_id: str
    name: str


@dataclass(frozen=True, slots=True)
class Nutrient:
    nutrient_id: int
    name: str
    amount: float
    unit: str
    record_id: int
    derivation_id: int | None


@dataclass(frozen=True, slots=True)
class IngredientProfile:
    fdc_id: int
    description: str
    dataset: str
    dataset_version: str
    source: str
    nutrients: tuple[Nutrient, ...]
    basis: str = "per_100g_ingredient"


class ReferenceRepository:
    def __init__(self, database: Path = DEFAULT_DATABASE):
        self._uri = Path(database).resolve().as_uri() + "?mode=ro"

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self._uri, uri=True)) as connection:
            yield connection

    def find_ingredient(self, name: str) -> Ingredient | None:
        with self._connect() as db:
            rows = db.execute("""
                SELECT i.off_id, i.name, s.is_preferred
                FROM ingredient_synonyms AS s JOIN ingredients AS i USING (off_id)
                WHERE s.term_key = ?
                ORDER BY s.is_preferred DESC, i.off_id
                LIMIT 2
            """, (normalize_term(name),)).fetchall()
        if not rows or (len(rows) == 2 and rows[0][2] == rows[1][2]):
            return None
        return Ingredient(*rows[0][:2])

    def find_additive(self, term: str) -> Additive | None:
        code = normalize_additive_code(term)
        with self._connect() as db:
            if not db.execute("SELECT 1 FROM additives LIMIT 1").fetchone():
                raise ReferenceUnavailable("Additive reference is empty")
            row = db.execute("""
                SELECT a.off_id, a.code, a.name, a.function, r.version, r.origin
                FROM additives AS a JOIN reference_sources AS r ON r.name = a.source
                WHERE a.code = ?
                ORDER BY a.off_id LIMIT 1
            """, (code,)).fetchone()
            if row is None:
                row = db.execute("""
                    SELECT a.off_id, a.code, a.name, a.function, r.version, r.origin
                    FROM additive_synonyms AS s JOIN additives AS a USING (off_id)
                    JOIN reference_sources AS r ON r.name = a.source
                    WHERE s.term_key = ?
                    ORDER BY s.is_preferred DESC, a.off_id
                    LIMIT 1
                """, (normalize_term(code or term),)).fetchone()
            if row is None:
                return None
            localized = None
            # Existing snapshots predate explicit language metadata.
            if db.execute("SELECT 1 FROM sqlite_schema WHERE name = 'additive_localizations'").fetchone():
                localized = db.execute(
                    "SELECT name_ru FROM additive_localizations WHERE off_id = ?", (row[0],),
                ).fetchone()
        return Additive(*row, name_ru=localized[0] if localized else None)

    def find_allergens(self, name: str) -> tuple[Allergen, ...]:
        with self._connect() as db:
            rows = db.execute("""
                SELECT a.off_id, a.name
                FROM allergen_synonyms AS s JOIN allergens AS a USING (off_id)
                WHERE s.term_key = ?
                ORDER BY s.is_preferred DESC, a.off_id
            """, (normalize_term(name),)).fetchall()
        return tuple(Allergen(*row) for row in rows)

    def allergen_terms(self, off_id: str) -> tuple[str, ...]:
        with self._connect() as db:
            rows = db.execute("""
                SELECT term FROM allergen_synonyms WHERE off_id = ?
                ORDER BY is_preferred DESC, term_key
            """, (off_id,)).fetchall()
        return tuple(row[0] for row in rows)

    def find_ingredient_profile(self, off_id: str) -> IngredientProfile | None:
        with self._connect() as db:
            rows = db.execute("""
                WITH preferred AS (
                    SELECT p.fdc_id, p.description, p.dataset, s.version, s.origin
                    FROM ingredient_usda_links AS l
                    JOIN usda_profiles AS p USING (dataset, fdc_id)
                    JOIN reference_sources AS s ON s.name = p.dataset
                    WHERE l.ingredient_id = ?
                    ORDER BY l.priority, l.dataset, l.fdc_id
                    LIMIT 1
                )
                SELECT p.*, n.nutrient_id, n.name, v.amount, n.unit, v.record_id, v.derivation_id
                FROM preferred AS p
                LEFT JOIN usda_nutrient_values AS v USING (dataset, fdc_id)
                LEFT JOIN usda_nutrients AS n USING (dataset, nutrient_id)
                ORDER BY n.nutrient_id, v.record_id
            """, (off_id,)).fetchall()
        if not rows:
            return None
        nutrients = {}
        for row in rows:
            if row[5] is not None and row[5] not in nutrients:
                nutrients[row[5]] = Nutrient(*row[5:])
        return IngredientProfile(*rows[0][:5], tuple(nutrients.values()))
