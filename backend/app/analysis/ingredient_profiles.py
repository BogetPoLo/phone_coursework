from dataclasses import dataclass

from ..db.repository import IngredientProfile, ReferenceRepository, normalize_additive_code, normalize_term
from .composition import Composition, walk_ingredients


_MACRONUTRIENTS = {"protein": "белок", "fatty acids, total monounsaturated": "мононенасыщенные жиры"}
_ATTENTION_NUTRIENTS = {"fatty acids, total saturated": "насыщенные жиры"}

_DIETARY_FIBER = {"fiber, total dietary", "total dietary fiber", "dietary fiber"}
_NUTRIENT_NAMES_RU = {
    "calcium": "кальций", "iron": "железо", "magnesium": "магний", "phosphorus": "фосфор",
    "potassium": "калий", "sodium": "натрий", "zinc": "цинк", "copper": "медь",
    "manganese": "марганец", "selenium": "селен", "fluoride": "фториды", "iodine": "йод",
    "chromium": "хром", "molybdenum": "молибден", "chloride": "хлориды", "boron": "бор",
    "thiamin": "витамин B1", "thiamine": "витамин B1", "riboflavin": "витамин B2", "niacin": "ниацин",
    "pantothenic acid": "пантотеновая кислота", "folate": "фолат", "folic acid": "фолиевая кислота",
    "biotin": "биотин", "retinol": "ретинол",
}


def _displayed_nutrient(name: str) -> bool:
    normalized = name.casefold()
    base = normalized.partition(",")[0]
    return (
        normalized in _MACRONUTRIENTS
        or normalized in _ATTENTION_NUTRIENTS
        or normalized.startswith("vitamin ")
        or base in _NUTRIENT_NAMES_RU
        or base in {"fiber", "dietary fiber", "total dietary fiber"}
    )


@dataclass(frozen=True, slots=True)
class IngredientCharacteristics:
    ingredient: str
    profile: IngredientProfile | None

    def as_response(self) -> dict:
        profile = self.profile
        details = None
        if profile:
            details = {
                "fdc_id": profile.fdc_id,
                "dataset": profile.dataset,
                "dataset_version": profile.dataset_version,
                "basis": profile.basis,
                "nutrients": [
                    {"name": nutrient.name, "amount": nutrient.amount, "unit": nutrient.unit}
                    for nutrient in profile.nutrients if _displayed_nutrient(nutrient.name)
                ],
            }
        return {"ingredient": self.ingredient, "profile": details}


def find_ingredient_characteristics(
    composition: Composition, repository: ReferenceRepository,
) -> list[IngredientCharacteristics]:
    results = []
    seen = set()
    for ingredient in walk_ingredients(composition.ingredients):
        if normalize_additive_code(ingredient.name):
            continue
        record = repository.find_ingredient(ingredient.name)
        key = record.off_id if record else normalize_term(ingredient.name)
        if key not in seen:
            seen.add(key)
            profile = repository.find_ingredient_profile(record.off_id) if record else None
            results.append(IngredientCharacteristics(ingredient.name, profile))
    return results


def result_nutrients(characteristics: list[IngredientCharacteristics]) -> tuple[list[dict], list[dict]]:
    beneficial = []
    vitamins_and_minerals = []
    for card in characteristics:
        profile = card.profile
        if profile is None:
            continue
        source = {
            "kind": "usda", "dataset": profile.dataset, "dataset_version": profile.dataset_version,
            "fdc_id": profile.fdc_id, "origin": profile.source,
        }
        for nutrient in profile.nutrients:
            if nutrient.amount <= 0:
                continue
            raw_name = nutrient.name.strip()
            normalized = raw_name.casefold()
            if normalized in _MACRONUTRIENTS:
                name, target = _MACRONUTRIENTS[normalized], beneficial
            elif normalized in _DIETARY_FIBER:
                name, target = "клетчатка", beneficial
            else:
                name = _NUTRIENT_NAMES_RU.get(normalized.partition(",")[0])
                if name is None and normalized.startswith("vitamin "):
                    name = "витамин " + raw_name.split(maxsplit=1)[1]
                if name is None:
                    continue
                target = vitamins_and_minerals
            target.append({
                "name": name, "ingredient": card.ingredient, "amount": nutrient.amount, "unit": nutrient.unit,
                "basis": profile.basis, "basis_label": "на 100 г ингредиента", "source": source,
            })
    return beneficial, vitamins_and_minerals


def component_blocks(characteristics: list[IngredientCharacteristics]) -> tuple[list[dict], list[dict], list[dict]]:
    beneficial, vitamins = result_nutrients(characteristics)
    grouped: dict[str, dict] = {}
    for fact in [*beneficial, *vitamins]:
        key = fact["ingredient"]
        if key not in grouped:
            # Keep the previous measurement fields for existing Android decoders.
            grouped[key] = dict(fact, properties=[])
        grouped[key]["properties"].append(fact)
    for card in grouped.values():
        names = list(dict.fromkeys(fact["name"] for fact in card["properties"]))
        card["explanation"] = f"{card['ingredient']} — {', '.join(names)}"

    attention = []
    for card in characteristics:
        if card.profile is None:
            continue
        profile = card.profile
        properties = []
        for nutrient in profile.nutrients:
            name = _ATTENTION_NUTRIENTS.get(nutrient.name.strip().casefold())
            if name and nutrient.amount > 0:
                properties.append({
                    "name": name, "ingredient": card.ingredient, "amount": nutrient.amount,
                    "unit": nutrient.unit, "basis": profile.basis, "basis_label": "на 100 г ингредиента",
                    "source": {"kind": "usda", "dataset": profile.dataset,
                               "dataset_version": profile.dataset_version, "fdc_id": profile.fdc_id,
                               "origin": profile.source},
                })
        if properties:
            explanation = "; ".join(
                f"{p['name']} — {p['amount']:g} {p['unit']} на 100 г ингредиента" for p in properties
            )
            attention.append({
                "name": card.ingredient, "ingredient": card.ingredient,
                "explanation": f"{card.ingredient} — {explanation}.", "properties": properties,
                "source": {"kind": "usda", "entry_id": f"{profile.dataset}/{profile.fdc_id}",
                           "version": profile.dataset_version, "origin": profile.source},
            })
    return list(grouped.values()), attention, vitamins
