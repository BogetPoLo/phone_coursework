import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from ..db.repository import ReferenceRepository, normalize_term
from .composition import Composition, walk_ingredients


WarningKind = Literal["contains", "may_contain", "possible_match"]
_WORD = re.compile(r"[^\W\d_]+")
_RUSSIAN = re.compile(r"[а-я]+")
_ADJECTIVE = re.compile(r"(.{3,})(?:ый|ий|ой|ая|яя|ое|ее)$")
_RELATED = re.compile(r"(?:[ое]в|[иы]н|оч?н|н)(?:ый|ая|ое|ые|ого|ой|ых|ым|ую)$")
_IRREGULAR = {"яйцо": {"яйцо", "яйца", "яиц", "яйцу", "яйцом", "яйцах", "яйцами", "яйцам"}}
_GENITIVE_FORMS = {"яйца": "яиц", "дрожжи": "дрожжей"}
_INFLECTIONS = {
    "а": ("а", "ы", "и", "е", "у", "ой", "ою", "ам", "ами", "ах"),
    "я": ("я", "и", "е", "ю", "ей", "ям", "ями", "ях"),
    "о": ("о", "а", "у", "ом", "е", "ам", "ами", "ах"),
    "е": ("е", "я", "ю", "ем", "и", "ям", "ями", "ях"),
    "ь": ("ь", "я", "и", "ю", "ем", "ью", "ей", "ям", "ями", "ях"),
    "й": ("й", "я", "ю", "ем", "е", "и", "ев", "ям", "ями", "ях"),
    "и": ("", "и", "ов", "ам", "ами", "ах"),
    "ы": ("", "ы", "ов", "ам", "ами", "ах"),
}


@dataclass(frozen=True, slots=True)
class AllergenWarning:
    kind: WarningKind
    allergen: str
    evidence: str
    message: str


def _forms(word: str) -> set[str]:
    if word in _IRREGULAR:
        return _IRREGULAR[word]
    if len(word) < 3 or not _RUSSIAN.fullmatch(word):
        return {word}
    if adjective := _ADJECTIVE.fullmatch(word):
        return {word, *(adjective[1] + suffix for suffix in (
            "ый", "ий", "ая", "яя", "ое", "ее", "ого", "его", "ую", "юю",
            "ой", "ей", "ые", "ие", "ых", "их", "ыми", "ими", "ым", "им", "ому", "ему",
        ))}
    if word[-1] in _INFLECTIONS:
        return {word[:-1] + suffix for suffix in _INFLECTIONS[word[-1]]}
    if word[-1] not in "уеёиыэю":
        return {word + suffix for suffix in ("", "а", "у", "ом", "е", "ы", "и", "ов", "ам", "ами", "ах")}
    return {word}


def _one_edit(left: str, right: str) -> bool:
    if len(left) == len(right):
        return sum(a != b for a, b in zip(left, right)) == 1
    if len(left) > len(right):
        left, right = right, left
    if len(right) - len(left) != 1:
        return False
    for index, (first, second) in enumerate(zip(left, right)):
        if first != second:
            return left[index:] == right[index + 1:]
    return True


def _possible_word(expected: str, actual: str) -> bool:
    if len(expected) >= 6 and _one_edit(expected, actual):
        return True
    stem = expected.rstrip("оеая")
    stems = (stem, stem[:-1] + "ч") if stem.endswith("к") else (stem,)
    return len(stem) >= 4 and any(
        actual.startswith(base) and _RELATED.fullmatch(actual[len(base):]) for base in stems
    )


def _matcher(terms: Iterable[str]) -> list[tuple[tuple[str, set[str]], ...]]:
    normalized = dict.fromkeys(normalize_term(term) for term in terms)
    return [tuple((word, _forms(word)) for word in words)
            for term in normalized if (words := _WORD.findall(term))]


def _match_phrase(evidence: str, aliases: list[tuple[tuple[str, set[str]], ...]]) -> str | None:
    actual = _WORD.findall(normalize_term(evidence))
    possible = False
    for alias in aliases:
        for offset in range(len(actual) - len(alias) + 1):
            window = actual[offset:offset + len(alias)]
            mismatches = [(word, token) for (word, forms), token in zip(alias, window) if token not in forms]
            if not mismatches:
                return "exact"
            if len(mismatches) == 1 and _possible_word(*mismatches[0]):
                possible = True
    return "possible" if possible else None


def _genitive(name: str) -> str:
    endings = {"о": "а", "е": "я", "а": "ы", "я": "и", "й": "я", "ь": "и", "ы": "ов", "и": "ов"}

    def inflect(match: re.Match[str]) -> str:
        word = match.group()
        normalized = normalize_term(word)
        if normalized in _GENITIVE_FORMS:
            return _GENITIVE_FORMS[normalized]
        if not _RUSSIAN.fullmatch(normalized):
            return word
        if adjective := _ADJECTIVE.fullmatch(word):
            return adjective[1] + ("его" if word.endswith(("ее", "яя")) else "ого")
        if word.endswith("а") and word[-2:-1] in "гкхжчшщ":
            return word[:-1] + "и"
        if word[-1] in endings:
            return word[:-1] + endings[word[-1]]
        return word + "а"

    return _WORD.sub(inflect, name)


def find_allergen_warnings(
    composition: Composition, personal_allergens: Iterable[str], repository: ReferenceRepository,
) -> list[AllergenWarning]:
    warnings: dict[tuple[str, WarningKind, str], AllergenWarning] = {}
    direct = [(item.name, item.evidence) for item in walk_ingredients(composition.ingredients)]
    traces = [(trace, trace) for trace in composition.traces]
    for personal in personal_allergens:
        if not personal.strip():
            continue
        records = repository.find_allergens(personal)
        label = records[0].name if len(records) == 1 else personal.strip()
        terms = repository.allergen_terms(records[0].off_id) if len(records) == 1 else ()
        aliases = _matcher((personal, label, *terms))
        for kind, phrases in (("contains", direct), ("may_contain", traces)):
            for candidate, evidence in phrases:
                result = _match_phrase(candidate, aliases)
                if result is None:
                    continue
                if result == "possible":
                    warning = AllergenWarning("possible_match", label, evidence,
                                              "Возможное совпадение. Проверьте упаковку")
                elif kind == "contains":
                    warning = AllergenWarning("contains", label, evidence, f"Содержит {label}")
                else:
                    warning = AllergenWarning("may_contain", label, evidence, f"Возможны следы {_genitive(label)}")
                warnings.setdefault((normalize_term(label), warning.kind, evidence), warning)
    return list(warnings.values())
