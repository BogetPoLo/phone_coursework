from ..db.repository import normalize_term
from .product_nutrition import ProductNutrition


def composition_properties(beneficial: list[dict], attention: list[dict], nutrition: ProductNutrition | None = None) -> dict[str, str]:
    """Summarize confirmed ingredient facts without inferring product quantities."""
    names: dict[str, tuple[str, list[str]]] = {}
    for card in beneficial:
        for fact in card["properties"]:
            key = normalize_term(fact["name"])
            name, ingredients = names.setdefault(key, (fact["name"], []))
            if fact["ingredient"] not in ingredients:
                ingredients.append(fact["ingredient"])
    sentences = [nutrition.text() + '.'] if nutrition else []
    if names:
        facts = [f"{name} (ингредиенты: {', '.join(ingredients)})" for name, ingredients in names.values()]
        sentences.append("По справочным данным USDA подтверждены " + "; ".join(facts) + ".")
    seen = set()
    for card in attention:
        for fact in card["properties"]:
            key = (normalize_term(fact["ingredient"]), normalize_term(fact["name"]), fact["amount"], fact["unit"])
            if key in seen:
                continue
            seen.add(key)
            amount = f"{fact['amount']:g}".replace(".", ",")
            sentences.append(
                f"Обратите внимание: ингредиент «{fact['ingredient']}» — {fact['name']} "
                f"{amount} {fact['unit']} на 100 г ингредиента (USDA)."
            )
    return {
        "source": "template",
        "text": " ".join(sentences) or "Подтверждённых данных для сводки состава нет.",
    }
