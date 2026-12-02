import re
from dataclasses import dataclass
from typing import Literal

from ..db.repository import Additive, ReferenceRepository, normalize_additive_code
from .composition import Composition, additive_codes, walk_ingredients


_FUNCTION = re.compile(
    r"^(?:краситель|консервант|антиокислитель|антиоксидант|стабилизатор|эмульгатор|"
    r"загуститель|подсластитель|регулятор\s+кислотности|усилитель\s+вкуса)\b[\s:–—-]+",
    re.I,
)


@dataclass(frozen=True, slots=True)
class AdditiveSource:
    kind: Literal["open_food_facts"]
    entry_id: str
    version: str
    origin: str


@dataclass(frozen=True, slots=True)
class AdditiveMatch:
    status: Literal["known", "unknown_code"]
    code: str | None
    name: str | None
    function: str | None
    evidence: str
    name_ru: str | None
    description: str
    source: AdditiveSource | None


def _known_additive(match: Additive, evidence: str) -> AdditiveMatch:
    name = match.name_ru or match.name
    description = f"«{name}» — пищевая добавка."
    if match.function:
        description += f" Назначение по справочнику: {match.function}."
    return AdditiveMatch(
        "known", match.code, match.name, match.function, evidence, match.name_ru, description,
        AdditiveSource("open_food_facts", match.off_id, match.source_version, match.source_origin),
    )


def find_additives(composition: Composition, repository: ReferenceRepository) -> list[AdditiveMatch]:
    matches: dict[tuple[str, str], tuple[AdditiveMatch, bool]] = {}
    for ingredient in walk_ingredients(composition.ingredients):
        codes = tuple(additive_codes(ingredient.own_text))
        if not codes:
            match = repository.find_additive(ingredient.name)
            if match is None and (prefix := _FUNCTION.match(ingredient.name)):
                match = repository.find_additive(ingredient.name[prefix.end():])
            if match:
                matches.setdefault(("known", match.off_id), (
                    _known_additive(match, ingredient.evidence), False,
                ))
            continue

        for code in codes:
            original = code.group()
            normalized = normalize_additive_code(original)
            if normalized is None:
                continue
            match = repository.find_additive(normalized)
            if match is None:
                matches.setdefault(("unknown_code", normalized), (
                    AdditiveMatch("unknown_code", normalized, None, None, original, None,
                                  "Нет расшифровки в справочнике", None), False,
                ))
                continue
            key = "known", match.off_id
            has_label = len(codes) == 1 and not normalize_additive_code(ingredient.name)
            existing = matches.get(key)
            if existing is None or (has_label and not existing[1]):
                evidence = ingredient.evidence if has_label else original
                matches[key] = (_known_additive(match, evidence), has_label)
    return [match for match, _ in matches.values()]
