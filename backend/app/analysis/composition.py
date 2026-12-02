import re
from collections.abc import Iterator
from dataclasses import dataclass, field


_HEADING = re.compile(
    r"^(?:состав(?:[ \t]+(?:продукта|изделия))?|ингредиенты)[ \t]*(?:[:：–—-]\s*|\r?\n)", re.I,
)
_QUANTITY = re.compile(r"\s*\d+(?:[,.]\d+)?\s*%\s*$")
_TRACE = re.compile(
    r"(?:предупреждение[ \t]*[:：][ \t]*)?"
    r"\b(?:возможны\s+следы|следы|может\s+содержать|"
    r"может\s+(?:содержаться|присутствовать)|"
    r"могут\s+(?:содержаться|присутствовать))\b", re.I,
)
_NEGATION = re.compile(r"\b(?:без|не\s+содерж(?:ит|ат)|отсутству(?:ет|ют))\b", re.I)
_PRESENCE = re.compile(r"^содерж(?:ит|ат)\s+", re.I)
_CONTRAST = re.compile(r"^(?:но|однако)\s+", re.I)
_E_CODE = re.compile(
    r"(?<!\w)[eеEЕ]\s*-?\s*[0-9]{3,4}"
    r"(?:[ \t\u00a0]*(?:[iіvхx]{1,3}|[a-hj-uwyzавсе]))?(?:[ \t]*\([ \t]*[ivx]+[ \t]*\))?(?!\w)",
    re.I,
)


@dataclass(frozen=True, slots=True)
class Ingredient:
    name: str
    evidence: str
    own_text: str
    children: tuple["Ingredient", ...] = ()

    def as_response(self) -> dict:
        return {"name": self.name, "children": [child.as_response() for child in self.children]}


@dataclass(slots=True)
class Composition:
    ingredients: list[Ingredient] = field(default_factory=list)
    traces: list[str] = field(default_factory=list)


def walk_ingredients(ingredients: list[Ingredient] | tuple[Ingredient, ...]) -> Iterator[Ingredient]:
    for ingredient in ingredients:
        yield ingredient
        yield from walk_ingredients(ingredient.children)


def additive_codes(text: str) -> Iterator[re.Match[str]]:
    return _E_CODE.finditer(text)


def _split_at(text: str, delimiters: str) -> Iterator[tuple[int, int]]:
    depth = start = 0
    code_spans = tuple((code.start(), code.end()) for code in additive_codes(text))
    for index, character in enumerate(text):
        if character == "(":
            depth += 1
        elif character == ")":
            depth = max(0, depth - 1)
        elif depth == 0 and character in delimiters:
            if character in "\r\n" and any(start <= index < end for start, end in code_spans):
                continue
            if character in ",." and 0 < index < len(text) - 1 and text[index - 1].isdigit() and text[index + 1].isdigit():
                continue
            yield start, index
            start = index + 1
    yield start, len(text)


def _outer_groups(text: str) -> Iterator[tuple[int, int]]:
    start = 0
    depth = 0
    for index, character in enumerate(text):
        if character == "(":
            if depth == 0:
                start = index
            depth += 1
        elif character == ")" and depth:
            depth -= 1
            if depth == 0:
                yield start, index + 1
    if depth:
        yield start, len(text)


def _parse_ingredient(text: str, traces: list[str]) -> list[Ingredient]:
    own_parts = []
    children = []
    start = 0
    codes = tuple(additive_codes(text))
    for opening, end in _outer_groups(text):
        content = text[opening + 1:end - int(text[end - 1] == ")")].strip()
        # Keep code annotations and Roman numeral suffixes attached to their own ingredient.
        if _E_CODE.fullmatch(content) or any(code.start() < opening < code.end() for code in codes):
            continue
        own_parts.append(text[start:opening])
        children.extend(_parse_phrases(content, traces, nested=True))
        start = end
    own_parts.append(text[start:])
    own_text = " ".join(part.strip() for part in own_parts if part.strip())
    if negation := _NEGATION.search(own_text):
        own_text = own_text[:negation.start()].rstrip()
    name = re.sub(r"\(\s*\)", "", _E_CODE.sub("", own_text)).strip(" \t:-–—")
    name = _QUANTITY.sub("", name).strip()
    name = _PRESENCE.sub("", name).strip()
    if not name:
        if not own_text or not tuple(additive_codes(own_text)):
            return children
        name = own_text.strip("() ")
    return [Ingredient(name, text, own_text, tuple(children))]


def _parse_phrases(text: str, traces: list[str], *, nested: bool = False) -> list[Ingredient]:
    ingredients = []
    for sentence_start, sentence_end in _split_at(text, ";.!?\n\r"):
        sentence = text[sentence_start:sentence_end]
        punctuation = text[sentence_end:sentence_end + 1]
        trace_start = None
        negative_list = False
        for start, end in _split_at(sentence, ","):
            fragment = sentence[start:end].strip()
            if not fragment:
                continue
            contrast = _CONTRAST.match(fragment)
            if contrast:
                fragment = fragment[contrast.end():]
            trace = _TRACE.match(fragment)
            negation = _NEGATION.match(fragment)
            if contrast or trace or negation or _PRESENCE.match(fragment):
                if trace_start is not None:
                    traces.append(sentence[trace_start:start].strip(" ,"))
                    trace_start = None
                negative_list = False
            if trace:
                trace_start = sentence.index(fragment, start, end)
                continue
            if trace_start is not None or negative_list:
                continue

            if negation:
                # A standalone absence statement may enumerate allergens with commas.
                negative_list = start == 0 and not nested
                continue
            ingredients.extend(_parse_ingredient(fragment, traces))
        if trace_start is not None:
            evidence = sentence[trace_start:].strip()
            traces.append(evidence + (punctuation if punctuation and punctuation in ".!?" else ""))
    return ingredients


def parse_composition(text: str) -> Composition:
    composition = Composition()
    body = _HEADING.sub("", text.strip(), count=1)
    composition.ingredients = _parse_phrases(body, composition.traces)
    return composition
