from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict
from typing import TYPE_CHECKING

from ..db.repository import ReferenceRepository
from ..services.qwen import OllamaClient, prepare_summary
from .additives import find_additives
from .allergens import find_allergen_warnings
from .composition import parse_composition
from .composition_properties import composition_properties
from .ingredient_profiles import find_ingredient_characteristics, component_blocks

if TYPE_CHECKING:
    from ..services.scan_service import CompositionSource


def analyze_composition(
    text: str,
    personal_allergens: Iterable[str],
    repository: ReferenceRepository,
    *,
    source: CompositionSource,
    qwen_client: OllamaClient | None = None,
    template_only: bool = False,
) -> dict:
    """Build the analysis fields of a successful scan response."""
    composition = parse_composition(text)
    warnings = find_allergen_warnings(composition, personal_allergens, repository)
    profiles = find_ingredient_characteristics(composition, repository)
    beneficial, attention, vitamins = component_blocks(profiles)
    facts = [fact for card in [*beneficial, *attention] for fact in card["properties"]]
    additives = find_additives(composition, repository)
    return {
        "composition": {
            "source": source,
            "text": text,
            "ingredients": [ingredient.as_response() for ingredient in composition.ingredients],
        },
        "allergen_warnings": [asdict(warning) for warning in warnings],
        "additives": [asdict(match) for match in additives],
        "ingredient_profiles": [profile.as_response() for profile in profiles],
        "beneficial_components": beneficial,
        "points_of_attention": attention,
        "vitamins_and_minerals": vitamins,
        "properties": composition_properties(beneficial, attention),
        "summary": prepare_summary(facts, has_allergen_warning=bool(warnings), client=qwen_client, template_only=template_only),
    }
