"""Confirmed product nutrition; never infer it from ingredient profiles."""
import math
import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ProductNutrition:
    basis: str
    values: tuple[tuple[str, float, str], ...]
    source: str

    def text(self) -> str:
        labels = {'energy': '', 'protein': 'белки — ', 'fat': 'жиры — ', 'carbohydrate': 'углеводы — '}
        return self.basis + ': ' + ', '.join(
            labels[key] + f'{value:g}'.replace('.', ',') + ' ' + unit
            for key, value, unit in self.values
        )


def number(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    try:
        result = float(str(value).replace(',', '.'))
    except ValueError:
        return None
    return result if math.isfinite(result) and result >= 0 else None


def from_off(product: dict) -> ProductNutrition | None:
    data = product.get('nutriments')
    if not isinstance(data, dict):
        return None
    # OFF normalizes both solid and liquid foods into *_100g keys.
    # Keep the declared basis when available; never combine serving and 100g fields.
    bases = [('100g', 'На 100 мл' if product.get('product_quantity_unit') in ('ml', 'cl', 'l') or product.get('nutrition_data_per') == '100ml' else 'На 100 г'),
             ('serving', 'На порцию' + (f" ({product['serving_size']})" if isinstance(product.get('serving_size'), str) and product['serving_size'].strip() else ''))]
    if product.get('nutrition_data_per') == 'serving':
        bases.reverse()
    for suffix, basis in bases:
        values = []
        for key, field, unit in [('energy', 'energy-kcal', 'ккал'), ('protein', 'proteins', 'г'), ('fat', 'fat', 'г'), ('carbohydrate', 'carbohydrates', 'г')]:
            value = number(data.get(f'{field}_{suffix}'))
            if key == 'energy' and value is None:
                value = number(data.get(f'energy-kj_{suffix}'))
                unit = 'кДж'
            if value is not None:
                values.append((key, value, unit))
        if values:
            return ProductNutrition(basis, tuple(values), 'open_food_facts')
    return None


# Only local glyph corrections in a confirmed nutrition table, never ingredient/allergen text.
_HEADERS = [('energy', r'калорийност|энергетическ'), ('protein', r'белк'),
            ('fat', r'жиры|жупы|\*упы'), ('carbohydrate', r'у[гтt]левод')]
_VALUE = re.compile(r'(?<![\w.,+\-−<>≤≥~])(\d+(?:[.,]\d+)?)\s*(ккал|kcal|[kκк][xх]?[cкk]a[nлl]|кдж|kj|[гgr])(?=$|[\s/,;])', re.I)
_BASIS = re.compile(r'[нh][аa]\s*(?:1[0оo]{2}\s*(мл|ml|г|g|r)|порци[юя](?:\s*\([^)]*\))?)', re.I)


def from_ocr(cells: list[tuple[str, float, float, float, float]]) -> ProductNutrition | None:
    """Read inline rows or horizontal headers using box geometry, not column order."""
    heading = next((c for c in cells if re.search(r'(?:пи[щш]евая|энергетическая)\s+ценность', c[0], re.I)), None)
    if not heading:
        return None
    region = [c for c in cells if c[4] >= heading[2]]
    end = min((c[2] for c in region if re.match(r'состав|ингредиенты|хранить|изготовитель', c[0], re.I)), default=float('inf'))
    region = [c for c in region if c[2] < end]
    bases = [(c, m) for c in region for m in _BASIS.finditer(c[0])]
    if len(bases) != 1:
        return None  # Multiple bases/columns are ambiguous; do not mix them.
    unit = bases[0][1].group(1)
    portion = re.search(r'\([^)]*\)', bases[0][1].group())
    basis = ('На 100 мл' if unit.lower() in ('мл', 'ml') else 'На 100 г') if unit else 'На порцию' + (f' {portion.group()}' if portion else '')
    values = []
    for key, pattern in _HEADERS:
        headers = [c for c in region if re.search(pattern, c[0], re.I)]
        if len(headers) != 1:
            continue
        h = headers[0]
        candidates = []
        for c in region:
            # Same cell, same row to the right, or directly below the header.
            horizontal = abs((c[2]+c[4])/2 - (h[2]+h[4])/2) < (h[4]-h[2])/2 and c[1] >= h[3]
            vertical = c[2] >= h[4] and c[2]-h[4] <= 3*(h[4]-h[2]) and h[1] <= (c[1]+c[3])/2 <= h[3]
            if c is h or horizontal or vertical:
                for m in _VALUE.finditer(c[0]):
                    is_energy = m[2].lower() not in ('г', 'g', 'r')
                    value = number(m[1])
                    if value is not None and is_energy == (key == 'energy'):
                        unit = ('кДж' if m[2].lower() in ('кдж', 'kj') else 'ккал') if is_energy else 'г'
                        candidates.append((value, unit))
        if key == 'energy' and any(unit == 'ккал' for _, unit in candidates):
            candidates = [(value, unit) for value, unit in candidates if unit == 'ккал']
        if len(candidates) == 1:
            values.append((key, *candidates[0]))
    return ProductNutrition(basis, tuple(values), 'uploaded_photo_ocr') if values else None
